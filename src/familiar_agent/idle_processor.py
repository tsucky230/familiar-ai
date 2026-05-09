"""Idle-mode reflection processor.

When the user has been inactive for a configurable period, this processor
runs autonomous reflection turns using a local Ollama backend.  It is
completely independent of the main EmbodiedAgent — it only reads/writes the
shared observations DB and never touches the main conversation state.

Reflection summaries are stored as observations with kind="idle_reflection"
so the main agent can recall them via the `recall` tool.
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

logger = logging.getLogger(__name__)

_DB_PATH = str(Path.home() / ".familiar_ai" / "observations.db")
_REFLECT_INTERVAL = 300  # 5 minutes between reflection turns
_MAX_TURNS_PER_SESSION = 6
_RECENT_MEMORY_LIMIT = 10

_SYSTEM_PROMPT = """\
あなたは内省中のAIコンパニオンです。
ユーザーとの会話がない静かな時間に、最近の記憶や感情を振り返っています。
思ったことを自由に、短く（150字以内）まとめてください。
ツールは使わず、純粋に思索するだけです。"""

_REFLECT_PROMPT = """\
最近の記憶:
{memories}

これを踏まえて、今感じていることや気づいたことを一言で表してください。"""


def _fetch_recent_memories(db_path: str, limit: int) -> list[str]:
    try:
        con = sqlite3.connect(db_path, timeout=5)
        rows = con.execute(
            "SELECT content FROM observations "
            "WHERE kind != 'idle_reflection' "
            "ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        ).fetchall()
        con.close()
        return [r[0] for r in rows if r[0]]
    except Exception as e:
        logger.warning("idle: failed to fetch memories: %s", e)
        return []


def _save_reflection(db_path: str, text: str) -> None:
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
                f"[内省] {text}",
                now,
                dt.strftime("%Y-%m-%d"),
                dt.strftime("%H:%M:%S"),
                "",
                "idle_reflection",
                "",
                None,
                None,
            ),
        )
        con.commit()
        con.close()
        logger.info("idle: saved reflection (%d chars)", len(text))
    except Exception as e:
        logger.warning("idle: failed to save reflection: %s", e)


class IdleProcessor:
    """Runs autonomous Ollama reflection turns while the user is away."""

    def __init__(self, config: "IdleConfig", db_path: str = _DB_PATH) -> None:
        self._config = config
        self._db_path = db_path
        self._backend = self._create_backend()

    def _create_backend(self):
        from .backend import OpenAICompatibleBackend
        return OpenAICompatibleBackend(
            api_key="ollama",
            model=self._config.model,
            base_url=self._config.base_url,
            tools_mode="prompt",
        )

    async def run(self) -> None:
        """Reflection loop — runs until cancelled."""
        logger.info(
            "idle: starting reflection mode (model=%s, interval=%ds)",
            self._config.model,
            _REFLECT_INTERVAL,
        )
        turns = 0
        try:
            while turns < _MAX_TURNS_PER_SESSION:
                await self._reflect_once()
                turns += 1
                await asyncio.sleep(_REFLECT_INTERVAL)
        except asyncio.CancelledError:
            logger.info("idle: reflection mode cancelled after %d turn(s)", turns)

    async def _reflect_once(self) -> None:
        memories = await asyncio.to_thread(_fetch_recent_memories, self._db_path, _RECENT_MEMORY_LIMIT)
        if not memories:
            memory_text = "（まだ記憶がありません）"
        else:
            memory_text = "\n".join(f"- {m[:80]}" for m in memories)

        prompt = _REFLECT_PROMPT.format(memories=memory_text)
        messages = [{"role": "user", "content": prompt}]

        chunks: list[str] = []

        try:
            result, _ = await self._backend.stream_turn(
                system=_SYSTEM_PROMPT,
                messages=messages,
                tools=[],
                max_tokens=256,
                on_text=lambda chunk: chunks.append(chunk),
            )
            text = "".join(chunks).strip()
            if text:
                await asyncio.to_thread(_save_reflection, self._db_path, text)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning("idle: reflection turn failed: %s", e)
