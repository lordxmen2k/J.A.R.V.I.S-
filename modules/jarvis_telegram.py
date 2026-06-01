"""
modules/jarvis_telegram.py
═══════════════════════════════════════════════════════════════════════════════
Telegram Bridge for JARVIS Ghost v10.

Allows remote text and voice messaging with JARVIS via Telegram Bot API.
- Polls for incoming messages in a background thread.
- Routes messages through the same intent→handler→ranker pipeline as voice.
- Sends responses back via Telegram (text + files + optional voice).
- Sends generated files (music, drawings, PDFs, images) as attachments.
- Supports /audiomode toggle to always reply with voice messages.
- Mirror mode: optional local TTS in addition to Telegram reply.

Config: .jarvis_tools/telegram_config.json
  {
    "bot_token": "...",
    "chat_id": 123456789,
    "mirror_mode": true,
    "enabled": true
  }

File type mapping:
  .png .jpg .jpeg .gif .bmp .webp  → send_photo
  .mp3 .wav .ogg .m4a .flac        → send_audio
  .mp4 .avi .mkv .mov .wmv         → send_video
  everything else                   → send_document
═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import asyncio, json, mimetypes, os, tempfile, threading, time
from pathlib import Path
from typing import Any, Callable


class TelegramBridge:
    """Polls Telegram for messages and routes them through JARVIS."""

    def __init__(
        self,
        bot_token: str,
        chat_id: int | str,
        message_callback: Callable[[str | None, str | None, bool], tuple[str, list[str], str | None]],
        *,
        mirror_mode: bool = True,
        poll_interval: float = 1.0,
    ):
        self.bot_token = bot_token
        self.chat_id = int(chat_id)
        self.message_callback = message_callback
        self.mirror_mode = mirror_mode
        self.poll_interval = poll_interval
        self._audio_mode = False

        self._app = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._started = False

    # ── Lifecycle ───────────────────────────────────────────────────────

    def start(self) -> bool:
        if self._started:
            return True
        try:
            from telegram import Update
            from telegram.ext import (
                ApplicationBuilder, CommandHandler, MessageHandler, filters,
            )
        except ImportError as e:
            print(f"  [Telegram] python-telegram-bot not installed: {e}", flush=True)
            return False

        try:
            self._app = ApplicationBuilder().token(self.bot_token).build()
            self._app.add_handler(CommandHandler("start", self._on_start))
            self._app.add_handler(CommandHandler("audiomode", self._on_audiomode))
            self._app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self._on_message))
            self._app.add_handler(MessageHandler(filters.VOICE, self._on_voice))
            self._app.add_handler(MessageHandler(filters.AUDIO, self._on_voice))

            self._thread = threading.Thread(target=self._run_polling, daemon=True)
            self._thread.start()
            self._started = True
            print(f"  [Telegram] Bridge started. Chat ID: {self.chat_id}", flush=True)
            return True
        except Exception as e:
            print(f"  [Telegram] Failed to start: {e}", flush=True)
            return False

    def stop(self) -> None:
        self._stop_event.set()
        if self._app:
            try:
                self._app.stop_running()
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5.0)
        self._started = False
        print("  [Telegram] Bridge stopped.", flush=True)

    # ── Send text ───────────────────────────────────────────────────────

    def send_message(self, text: str) -> bool:
        if not self._app or not self._started:
            return False
        try:
            import asyncio
            chunks = [text[i:i + 4000] for i in range(0, len(text), 4000)]
            for chunk in chunks:
                asyncio.run(self._app.bot.send_message(chat_id=self.chat_id, text=chunk))
            return True
        except Exception as e:
            print(f"  [Telegram] Send failed: {e}", flush=True)
            return False

    # ── Send voice ──────────────────────────────────────────────────────

    def send_voice(self, voice_path: str | Path, caption: str = "") -> bool:
        if not self._app or not self._started:
            return False
        path = Path(voice_path)
        if not path.exists():
            print(f"  [Telegram] Voice file not found: {path}", flush=True)
            return False
        try:
            import asyncio
            asyncio.run(
                self._app.bot.send_voice(
                    chat_id=self.chat_id,
                    voice=open(path, "rb"),
                    caption=caption[:1024] if caption else None,
                )
            )
            print(f"  [Telegram] Sent voice: {path.name}", flush=True)
            return True
        except Exception as e:
            print(f"  [Telegram] Voice send failed: {e}", flush=True)
            return False

    # ── Send files ──────────────────────────────────────────────────────

    def send_file(self, file_path: str | Path, caption: str = "") -> bool:
        """Auto-detect file type and send via the appropriate Telegram method."""
        path = Path(file_path)
        if not path.exists():
            print(f"  [Telegram] File not found: {path}", flush=True)
            return False
        if not self._app or not self._started:
            return False

        ext = path.suffix.lower()
        mime, _ = mimetypes.guess_type(str(path))
        mime = mime or "application/octet-stream"

        try:
            import asyncio
            coro = self._dispatch_send(path, mime, ext, caption)
            asyncio.run(coro)
            print(f"  [Telegram] Sent {ext} file: {path.name}", flush=True)
            return True
        except Exception as e:
            print(f"  [Telegram] File send failed: {e}", flush=True)
            return False

    async def _dispatch_send(self, path: Path, mime: str, ext: str, caption: str):
        bot = self._app.bot
        if ext in (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp") or mime.startswith("image/"):
            await bot.send_photo(chat_id=self.chat_id, photo=open(path, "rb"), caption=caption[:1024])
        elif ext in (".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac") or mime.startswith("audio/"):
            await bot.send_audio(chat_id=self.chat_id, audio=open(path, "rb"), caption=caption[:1024])
        elif ext in (".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm") or mime.startswith("video/"):
            await bot.send_video(chat_id=self.chat_id, video=open(path, "rb"), caption=caption[:1024])
        else:
            await bot.send_document(chat_id=self.chat_id, document=open(path, "rb"), caption=caption[:1024])

    # ── Internal handlers ───────────────────────────────────────────────

    async def _on_start(self, update: Any, context: Any) -> None:
        if update.effective_chat.id != self.chat_id:
            await update.message.reply_text("Unauthorized.")
            return
        await update.message.reply_text(
            "JARVIS online. What do you need, sir?\n"
            "Commands:\n"
            "  /audiomode — check audio mode status\n"
            "  /audiomode on — always reply with voice\n"
            "  /audiomode off — text-only replies"
        )

    async def _on_audiomode(self, update: Any, context: Any) -> None:
        if update.effective_chat.id != self.chat_id:
            return
        args = (context.args or [])
        if args:
            val = args[0].lower().strip()
            if val in ("on", "1", "true", "yes"):
                self._audio_mode = True
                await update.message.reply_text("Audio mode enabled. I'll reply with voice messages.")
            elif val in ("off", "0", "false", "no"):
                self._audio_mode = False
                await update.message.reply_text("Audio mode disabled. I'll reply with text only.")
            else:
                await update.message.reply_text("Usage: /audiomode [on|off]")
        else:
            status = "ON" if self._audio_mode else "OFF"
            await update.message.reply_text(f"Audio mode is {status}.")

    async def _on_message(self, update: Any, context: Any) -> None:
        if update.effective_chat.id != self.chat_id:
            return
        text = update.message.text.strip()
        if not text:
            return
        print(f"  [Telegram] <- text: {text!r}", flush=True)
        await self._process_and_reply(update, text, audio_path=None)

    async def _on_voice(self, update: Any, context: Any) -> None:
        if update.effective_chat.id != self.chat_id:
            return
        voice = update.message.voice or update.message.audio
        if not voice:
            return
        print(f"  [Telegram] <- voice message ({voice.duration}s)", flush=True)
        try:
            tmp = tempfile.NamedTemporaryFile(suffix=".ogg", delete=False)
            tmp.close()
            file_obj = await voice.get_file()
            await file_obj.download_to_drive(tmp.name)
            await self._process_and_reply(update, text=None, audio_path=tmp.name)
        except Exception as e:
            print(f"  [Telegram] Voice download failed: {e}", flush=True)
            await update.message.reply_text("I couldn't download your voice message.")
        finally:
            try:
                os.unlink(tmp.name)
            except Exception:
                pass

    async def _process_and_reply(self, update: Any, text: str | None, audio_path: str | None) -> None:
        try:
            resp, files, voice = self.message_callback(text, audio_path, self._audio_mode)
        except Exception as e:
            resp = f"I ran into a problem: {e}"
            files, voice = [], None
            print(f"  [Telegram] Handler error: {e}", flush=True)

        if resp:
            await update.message.reply_text(resp[:4095])
            print(f"  [Telegram] -> {resp[:100]!r}", flush=True)

        for fpath in files:
            if Path(fpath).exists():
                await self._dispatch_send(Path(fpath), "", Path(fpath).suffix.lower(), "")

        if voice and Path(voice).exists():
            await self._app.bot.send_voice(
                chat_id=self.chat_id,
                voice=open(voice, "rb"),
            )
            print(f"  [Telegram] -> voice reply sent", flush=True)
            try:
                os.unlink(voice)
            except Exception:
                pass

    def _run_polling(self) -> None:
        try:
            self._app.run_polling(
                poll_interval=self.poll_interval,
                drop_pending_updates=True,
                stop_signals=(),
            )
        except Exception as e:
            if not self._stop_event.is_set():
                print(f"  [Telegram] Polling error: {e}", flush=True)

    # ── Config loader ───────────────────────────────────────────────────

    @staticmethod
    def load_config(config_path: str | Path = ".jarvis_tools/telegram_config.json") -> dict | None:
        path = Path(config_path)
        if not path.exists():
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None
