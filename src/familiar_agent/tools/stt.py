"""Speech-to-Text tool using faster-whisper or whisper.cpp CLI (local model).

Records audio from:
1. Local PC microphone (via sounddevice) — primary
2. Camera RTSP stream (via PyAV) — fallback when no mic is available

Transcription backend is selected by STT_TYPE env var:
  faster-whisper (default) — Python faster_whisper library
  whisper-cpp              — whisper.cpp CLI (WHISPER_CPP_PATH + WHISPER_CPP_MODEL)
"""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import io
import logging
import os
import subprocess
import tempfile
import time
from typing import TYPE_CHECKING

from .mic import describe_sounddevice_input_failure

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

_CHANNELS = 1  # mono
_SILENCE_THRESHOLD = 0.035  # RMS below this = silence
_SILENCE_TIMEOUT = 1.5     # seconds of silence before auto-stop
_MIN_RECORD_SECS = 0.5     # minimum recording time before silence detection kicks in

# Singleton model instance — loaded once, reused across calls
_whisper_model = None
_whisper_model_name: str | None = None

# Whisper hallucinates these phrases on noise/silence input (especially in Japanese).
# Any transcription that reduces to one of these after stripping punctuation is discarded.
_WHISPER_HALLUCINATIONS: frozenset[str] = frozenset({
    "ご視聴ありがとうございました",
    "ありがとうございました",
    "チャンネル登録よろしくお願いします",
    "チャンネル登録お願いします",
    "字幕は自動生成されています",
    "次の動画もよろしくお願いします",
    "よろしくお願いします",
    "お願いします",
    "Thank you for watching",
    "Thanks for watching",
    "Please subscribe",
    "Like and subscribe",
})


def _resolve_model_name() -> str:
    # WHISPER_MODEL takes precedence, then STT_MODEL, then fallback to "small"
    return os.environ.get("WHISPER_MODEL") or os.environ.get("STT_MODEL") or "small"


def _get_whisper_model():
    """Lazy-load the faster-whisper model (singleton).

    Model name is read from WHISPER_MODEL or STT_MODEL env var (default: small).
    """
    global _whisper_model, _whisper_model_name
    model_name = _resolve_model_name()
    if _whisper_model is None or _whisper_model_name != model_name:
        try:
            import faster_whisper
            logger.info("STT: loading faster-whisper '%s' model (int8, cpu)...", model_name)
            _whisper_model = faster_whisper.WhisperModel(
                model_name,
                device="cpu",
                compute_type="int8",
            )
            _whisper_model_name = model_name
            logger.info("STT: model loaded successfully")
        except ImportError:
            logger.error("STT: faster_whisper not installed (pip install faster-whisper)")
            raise
        except Exception as e:
            logger.error("STT: failed to load whisper model: %s", e)
            raise
    return _whisper_model


@contextlib.contextmanager
def _suppress_alsa_errors():
    """Suppress ALSA/PortAudio error messages that pollute the terminal.

    On WSL2 and some Linux setups, ALSA writes error messages directly to
    /dev/tty (not stderr). When Textual holds the TTY in raw mode, these
    non-UTF-8 bytes cause a UnicodeDecodeError crash. This context manager
    silences them via the ALSA error handler API and by briefly redirecting
    file descriptors 1 and 2.
    """
    # --- ctypes: replace ALSA's error handler with a no-op ---
    try:
        _ErrorHandlerFunc = ctypes.CFUNCTYPE(
            None,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
        )
        _noop_handler = _ErrorHandlerFunc(lambda *_: None)
        _asound = ctypes.cdll.LoadLibrary("libasound.so.2")
        _asound.snd_lib_error_set_handler(_noop_handler)
        _alsa_silenced = True
    except Exception:
        _alsa_silenced = False

    # --- fd-level redirect: send fd2 (stderr) to /dev/null ---
    devnull_fd = os.open(os.devnull, os.O_WRONLY)
    old_stderr_fd = os.dup(2)
    os.dup2(devnull_fd, 2)
    try:
        yield
    finally:
        os.dup2(old_stderr_fd, 2)
        os.close(old_stderr_fd)
        os.close(devnull_fd)
        # Restore default ALSA error handler
        if _alsa_silenced:
            try:
                _asound.snd_lib_error_set_handler(None)
            except Exception:
                pass


def _mask_rtsp_url(url: str) -> str:
    """Return RTSP URL with credentials replaced by *** for safe logging."""
    import re
    return re.sub(r"(rtsp://)([^:@/]+):([^@/]+)@", r"\1***:***@", url)


class STTTool:
    """Record audio and transcribe via faster-whisper (local model)."""

    def __init__(self, api_key: str = "", language: str = "ja", rtsp_url: str = "") -> None:
        # api_key is now unused (kept for backward compatibility)
        self._language = language
        self._rtsp_url = rtsp_url

    # ── public API ────────────────────────────────────────────────────────

    async def record_and_transcribe(self, stop_event: asyncio.Event) -> str:
        """Record until stop_event is set, then transcribe and return text."""
        # Try PC mic first
        audio_bytes = await asyncio.to_thread(self._record_mic, stop_event)

        # Fallback to RTSP camera mic
        if audio_bytes is None and self._rtsp_url:
            logger.info("STT: no local mic, falling back to RTSP camera mic")
            audio_bytes = await self._record_rtsp(stop_event)

        if not audio_bytes:
            return ""

        stt_type = os.environ.get("STT_TYPE", "faster-whisper").strip()
        if stt_type == "whisper-cpp":
            return await self._transcribe_whisper_cpp(audio_bytes)
        return await self._transcribe_faster_whisper(audio_bytes)

    # ── recording helpers ─────────────────────────────────────────────────

    def _record_mic(self, stop_event: asyncio.Event) -> bytes | None:
        """Block and record from the default microphone until stop_event is set.

        Returns WAV bytes, or None if no microphone is available.
        """
        try:
            import numpy as np
            import sounddevice as sd
            import soundfile as sf
        except ImportError:
            logger.warning("STT: sounddevice/soundfile not installed")
            return None

        chunks: list = []

        try:
            with _suppress_alsa_errors():
                # Use the device's native sample rate to avoid paInvalidSampleRate errors
                device_info = sd.query_devices(kind="input")
                sample_rate = int(device_info["default_samplerate"])

                with sd.InputStream(
                    samplerate=sample_rate,
                    channels=_CHANNELS,
                    dtype="float32",
                ) as stream:
                    logger.info("STT: recording from local mic at %dHz...", sample_rate)
                    import numpy as np
                    start = time.time()
                    last_speech = time.time()
                    while not stop_event.is_set() and time.time() - start < 60:
                        chunk, _ = stream.read(1024)
                        chunks.append(chunk)
                        rms = float(np.sqrt(np.mean(chunk ** 2)))
                        if rms >= _SILENCE_THRESHOLD:
                            last_speech = time.time()
                        elapsed = time.time() - start
                        if (elapsed > _MIN_RECORD_SECS
                                and time.time() - last_speech > _SILENCE_TIMEOUT):
                            logger.info("STT: silence detected, auto-stopping")
                            stop_event.set()
                        time.sleep(0.01)
        except sd.PortAudioError as e:
            logger.warning("STT: %s", describe_sounddevice_input_failure(e))
            return None

        if not chunks:
            return None

        audio = np.concatenate(chunks, axis=0)
        buf = io.BytesIO()
        sf.write(buf, audio, sample_rate, format="WAV", subtype="PCM_16")
        return buf.getvalue()

    async def _record_rtsp(self, stop_event: asyncio.Event) -> bytes:
        """Record audio from the RTSP stream using PyAV until stop_event is set.

        PyAV (pip install av) ships pre-built wheels with bundled ffmpeg libs —
        no system ffmpeg installation required.
        """

        def _record_sync() -> bytes:
            try:
                import av
            except ImportError:
                logger.warning("STT: PyAV (av) not installed — RTSP audio unavailable")
                return b""

            try:
                import numpy as np
                import soundfile as sf
            except ImportError:
                logger.warning("STT: numpy/soundfile not installed")
                return b""

            try:
                container = av.open(
                    self._rtsp_url,
                    options={"rtsp_transport": "tcp"},
                )
            except Exception as e:
                # Log masked URL so credentials don't appear in log files
                logger.warning(
                    "STT: RTSP connection failed (%s): %s",
                    _mask_rtsp_url(self._rtsp_url),
                    type(e).__name__,
                )
                return b""

            try:
                audio_stream = next((s for s in container.streams if s.type == "audio"), None)
                if audio_stream is None:
                    logger.warning("STT: RTSP stream has no audio track")
                    return b""

                resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
                chunks: list = []
                start = time.time()

                for frame in container.decode(audio_stream):
                    if stop_event.is_set():
                        break
                    if time.time() - start > 60:
                        break
                    if not hasattr(frame, "to_ndarray"):
                        continue
                    for resampled in resampler.resample(frame):  # type: ignore[arg-type]
                        chunks.append(resampled.to_ndarray())
            except Exception as e:
                logger.warning("STT: RTSP decode error: %s", e)
                return b""
            finally:
                container.close()

            if not chunks:
                return b""

            audio = np.concatenate(chunks, axis=0)
            buf = io.BytesIO()
            sf.write(buf, audio.flatten(), 16000, format="WAV", subtype="PCM_16")
            duration = len(audio.flatten()) / 16000
            logger.info("STT: RTSP recording captured %.1fs of audio", duration)
            return buf.getvalue()

        return await asyncio.to_thread(_record_sync)

    # ── transcription ─────────────────────────────────────────────────────

    async def _transcribe_whisper_cpp(self, audio_bytes: bytes) -> str:
        """Transcribe audio using the whisper.cpp CLI binary."""
        if not audio_bytes:
            return ""

        cli = os.environ.get("WHISPER_CPP_PATH", "")
        model = os.environ.get("WHISPER_CPP_MODEL", "")
        if not cli:
            logger.error("STT: WHISPER_CPP_PATH not set")
            return ""
        if not model:
            logger.error("STT: WHISPER_CPP_MODEL not set")
            return ""
        if not os.path.isfile(cli):
            logger.error("STT: whisper-cli not found at %s", cli)
            return ""
        if not os.path.isfile(model):
            logger.error("STT: whisper.cpp model not found at %s", model)
            return ""

        def _run() -> str:
            with tempfile.TemporaryDirectory() as tmpdir:
                wav_path = os.path.join(tmpdir, "audio.wav")
                out_base = os.path.join(tmpdir, "out")
                with open(wav_path, "wb") as f:
                    f.write(audio_bytes)

                cmd = [
                    cli,
                    "-m", model,
                    "-f", wav_path,
                    "-l", self._language or "ja",
                    "-otxt",
                    "-of", out_base,
                    "--no-speech-thold", "0.7",
                    "--entropy-thold", "2.4",
                    "--logprob-thold", "-0.5",
                ]
                try:
                    result = subprocess.run(
                        cmd,
                        capture_output=True,
                        timeout=60,
                    )
                    if result.returncode != 0:
                        logger.warning("STT: whisper-cli exited %d", result.returncode)
                        return ""
                    txt_path = out_base + ".txt"
                    if not os.path.isfile(txt_path):
                        logger.warning("STT: whisper-cli produced no output file")
                        return ""
                    text = open(txt_path, encoding="utf-8").read().strip()
                    import re as _re
                    normalized = _re.sub(r"[。、！？!?.,\s]", "", text)
                    if normalized in _WHISPER_HALLUCINATIONS:
                        logger.info("STT: discarding hallucination %r", text)
                        return ""
                    logger.info("STT: whisper-cpp transcribed %d chars", len(text))
                    return text
                except subprocess.TimeoutExpired:
                    logger.warning("STT: whisper-cli timed out")
                    return ""
                except Exception as e:
                    logger.warning("STT: whisper-cli failed: %s", e)
                    return ""

        return await asyncio.to_thread(_run)

    async def _transcribe_faster_whisper(self, audio_bytes: bytes) -> str:
        """Transcribe audio using the local faster-whisper model."""
        if not audio_bytes:
            return ""

        def _transcribe_sync() -> str:
            try:
                model = _get_whisper_model()
                
                # Write audio bytes to temp file for faster-whisper to load
                import tempfile
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                    tmp.write(audio_bytes)
                    tmp_path = tmp.name
                
                try:
                    segments, info = model.transcribe(
                        tmp_path,
                        language=self._language if self._language else None,
                        condition_on_previous_text=False,
                        beam_size=5,
                        no_speech_threshold=0.7,
                        compression_ratio_threshold=1.8,
                        log_prob_threshold=-0.5,
                    )
                    # Collect segments; skip any segment with high no-speech probability
                    parts: list[str] = []
                    for seg in segments:
                        if getattr(seg, "no_speech_prob", 0.0) >= 0.7:
                            logger.debug(
                                "STT: discarding segment (no_speech_prob=%.2f): %r",
                                seg.no_speech_prob,
                                seg.text,
                            )
                            continue
                        parts.append(seg.text)
                    text = "".join(parts).strip()

                    # Discard known Whisper hallucinations on noise/silence
                    import re as _re
                    normalized = _re.sub(r"[。、！？!?.,\s]", "", text)
                    if normalized in _WHISPER_HALLUCINATIONS:
                        logger.info("STT: discarding hallucination %r", text)
                        return ""

                    logger.info(
                        "STT: transcribed %d chars (%.1fs audio, model=%s)",
                        len(text),
                        info.duration,
                        _whisper_model_name,
                    )
                    return text
                finally:
                    import os
                    try:
                        os.unlink(tmp_path)
                    except Exception:
                        pass
            except Exception as e:
                logger.warning("STT: faster-whisper transcription failed: %s", e)
                return ""

        return await asyncio.to_thread(_transcribe_sync)
