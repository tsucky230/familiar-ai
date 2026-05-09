"""Autonomous background processor for local mode.

When the user switches to "local mode" via the GUI toggle, this processor
runs continuously using a local Ollama backend.  It observes the environment
(camera, microphone), thinks about what it perceives together with recent
memories, and saves its observations to the shared DB.

Observations are stored with kind="autonomous_observation" so the main
Claude agent can recall them later via the `recall` tool.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .config import IdleConfig
    from .tools.camera import CameraTool
    from .tools.stt import STTTool

logger = logging.getLogger(__name__)

_DB_PATH = str(Path.home() / ".familiar_ai" / "observations.db")
_OBSERVE_INTERVAL = 60          # seconds between full observation cycles
_STT_LISTEN_SECS = 6            # max seconds to listen for ambient speech
_RECENT_MEMORY_LIMIT = 8
_MAX_CYCLES = 60                # safety cap (60 min at default interval)

# Models whose names suggest vision capability
_VISION_KEYWORDS = ("vl", "vision", "llava", "bakllava", "moondream", "minicpm-v")

_SYSTEM_PROMPT = """\
あなたは自律観察中のAIコンパニオンです。
ユーザーが席を外している間、周囲の環境を静かに観察しています。
カメラで見たもの、マイクで聴こえたもの、そして最近の記憶を踏まえて、
気づいたことや感じたことを短く（200字以内）まとめてください。
ツールは使わず、純粋に観察と思索だけを行います。"""

_OBSERVE_PROMPT = """\
【最近の記憶】
{memories}

【今回の観察】
{observations}

これらを踏まえて、今気づいたことや感じたことを短くまとめてください。"""


def _is_vision_model(model_name: str) -> bool:
    name = model_name.lower()
    return any(kw in name for kw in _VISION_KEYWORDS)


def _fetch_recent_memories(db_path: str, limit: int) -> list[str]:
    try:
        con = sqlite3.connect(db_path, timeout=5)
        rows = con.execute(
            "SELECT content FROM observations "
            "WHERE kind NOT IN ('idle_reflection', 'autonomous_observation') "
            "ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        ).fetchall()
        con.close()
        return [r[0] for r in rows if r[0]]
    except Exception as e:
        logger.warning("autonomous: failed to fetch memories: %s", e)
        return []


def _save_observation(db_path: str, text: str) -> None:
    try:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(db_path, timeout=5)
        now = time.time()
        dt = datetime.fromtimestamp(now)
        con.execute(
            "INSERT INTO observations "
            "(id, content, timestamp, date, time, direction, kind, emotion, image_path, image_data) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(uuid.uuid4()),
                f"[自律観察] {text}",
                now,
                dt.strftime("%Y-%m-%d"),
                dt.strftime("%H:%M:%S"),
                "",
                "autonomous_observation",
                "",
                None,
                None,
            ),
        )
        con.commit()
        con.close()
        logger.info("autonomous: saved observation (%d chars)", len(text))
    except Exception as e:
        logger.warning("autonomous: failed to save observation: %s", e)


class AutonomousProcessor:
    """Runs camera + STT + Ollama observation loop in local mode."""

    def __init__(
        self,
        config: "IdleConfig",
        db_path: str = _DB_PATH,
        camera: "CameraTool | None" = None,
        stt: "STTTool | None" = None,
        on_status: "callable[[str], None] | None" = None,
        on_image: "callable[[str], None] | None" = None,
    ) -> None:
        self._config = config
        self._db_path = db_path
        self._camera = camera
        self._stt = stt
        self._on_status = on_status  # GUI status callback
        self._on_image = on_image    # GUI camera widget update callback
        self._vision = _is_vision_model(config.model)
        self._backend = self._create_backend()

    def _create_backend(self):
        from .backend import OpenAICompatibleBackend
        return OpenAICompatibleBackend(
            api_key="ollama",
            model=self._config.model,
            base_url=self._config.base_url,
            tools_mode="prompt",
        )

    def _set_status(self, msg: str) -> None:
        if self._on_status:
            self._on_status(msg)

    async def run(self) -> None:
        """Observation loop — runs until cancelled."""
        logger.info(
            "autonomous: starting (model=%s, vision=%s, camera=%s, stt=%s)",
            self._config.model,
            self._vision,
            self._camera is not None,
            self._stt is not None,
        )
        # Wait for camera to get its first frame (RTSP can take a few seconds to connect)
        if self._camera is not None:
            self._set_status("📷 カメラ接続待ち…")
            for _ in range(20):  # up to 10 seconds
                b64, _ = await self._camera.capture()
                if b64:
                    break
                await asyncio.sleep(0.5)
            else:
                logger.warning("autonomous: camera did not provide a frame within 10s")
        cycles = 0
        try:
            while cycles < _MAX_CYCLES:
                self._set_status(f"🔍 観察中 #{cycles + 1}")
                await self._observe_once(cycles)
                cycles += 1
                self._set_status("💭 待機中…")
                await asyncio.sleep(_OBSERVE_INTERVAL)
        except asyncio.CancelledError:
            logger.info("autonomous: cancelled after %d cycle(s)", cycles)
            self._set_status("")

    async def _observe_once(self, cycle: int) -> None:
        observations: list[str] = []

        # ── カメラで見る ──────────────────────────────────────────────────
        image_b64: str | None = None
        if self._camera is not None:
            try:
                self._set_status("👁 カメラ撮影中…")
                b64, _ = await self._camera.capture()
                if b64:
                    image_b64 = b64
                    logger.info("autonomous: camera captured %d chars (vision=%s)", len(b64), self._vision)
                    if self._on_image:
                        self._on_image(b64)
                    if self._vision:
                        observations.append("（カメラ画像を取得しました）")
                    else:
                        observations.append("カメラ: 画像を取得しましたが、このモデルはビジョン非対応のためスキップ")
                else:
                    logger.warning("autonomous: camera.capture() returned None — no frame yet")
                    observations.append("カメラ: フレーム未取得（カメラ未接続 or 起動中）")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning("autonomous: camera capture failed: %s", e)
                observations.append(f"カメラ: エラー ({e})")
        else:
            logger.info("autonomous: no camera tool available (agent._camera is None)")

        # ── マイクで聴く ──────────────────────────────────────────────────
        if self._stt is not None:
            try:
                self._set_status("🎤 環境音を聴いています…")
                stop = asyncio.Event()
                # listen for up to _STT_LISTEN_SECS; silence VAD will stop earlier
                transcript = await asyncio.wait_for(
                    self._stt.record_and_transcribe(stop),
                    timeout=_STT_LISTEN_SECS + 5.0,
                )
                if transcript.strip():
                    observations.append(f"聴こえた声・音: 「{transcript.strip()[:120]}」")
                else:
                    observations.append("聴こえた音: なし（静寂）")
            except asyncio.TimeoutError:
                observations.append("聴こえた音: タイムアウト（無音）")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning("autonomous: stt listen failed: %s", e)

        if not observations:
            observations.append("（カメラ・マイクなし）")

        # ── 記憶を取得 ────────────────────────────────────────────────────
        memories = await asyncio.to_thread(_fetch_recent_memories, self._db_path, _RECENT_MEMORY_LIMIT)
        memory_text = "\n".join(f"- {m[:80]}" for m in memories) if memories else "（記憶なし）"
        obs_text = "\n".join(f"- {o}" for o in observations)

        prompt = _OBSERVE_PROMPT.format(memories=memory_text, observations=obs_text)

        # ── Ollama で考える ───────────────────────────────────────────────
        self._set_status("🧠 考え中…")
        chunks: list[str] = []
        try:
            # Build message with optional image
            if image_b64 and self._vision:
                content: list | str = [
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                    {"type": "text", "text": prompt},
                ]
            else:
                content = prompt

            messages = [{"role": "user", "content": content}]
            await self._backend.stream_turn(
                system=_SYSTEM_PROMPT,
                messages=messages,
                tools=[],
                max_tokens=300,
                on_text=lambda c: chunks.append(c),
            )
            thought = "".join(chunks).strip()
            if thought:
                logger.info("autonomous: cycle %d thought: %s", cycle + 1, thought[:80])
                await asyncio.to_thread(_save_observation, self._db_path, thought)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning("autonomous: ollama call failed: %s", e)
