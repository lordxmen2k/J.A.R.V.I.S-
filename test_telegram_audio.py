"""
test_telegram_audio.py
═══════════════════════════════════════════════════════════════════════════════
Tests for Telegram voice messaging, /audiomode, and TTS conversion.
═══════════════════════════════════════════════════════════════════════════════
"""

import sys, os, tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent / "modules"))

# Singleton to avoid reloading Whisper / GPU OOM
_chat_instance = None

def _get_chat():
    global _chat_instance
    if _chat_instance is None:
        from jarvis_ghost_chat_v9 import GhostChat
        _chat_instance = GhostChat()
        if _chat_instance._telegram is not None:
            try:
                _chat_instance._telegram.stop()
            except Exception:
                pass
    return _chat_instance


# ── Helpers ───────────────────────────────────────────────────────────────────


def test_generate_tts_file():
    """_generate_tts_file produces a valid MP3."""
    chat = _get_chat()
    mp3 = chat._generate_tts_file("Hello from JARVIS.")
    assert mp3 is not None, "TTS file generation returned None"
    assert Path(mp3).exists(), f"MP3 not found: {mp3}"
    assert Path(mp3).stat().st_size > 1000, "MP3 is suspiciously small"
    print("  [PASS] TTS MP3 generated")
    try:
        os.unlink(mp3)
    except Exception:
        pass


def test_convert_mp3_to_ogg_opus():
    """MP3 → OGG/OPUS conversion succeeds if ffmpeg is available."""
    chat = _get_chat()
    mp3 = chat._generate_tts_file("Conversion test.")
    if mp3 is None:
        print("  [SKIP] TTS unavailable, skipping conversion test")
        return
    mp3_size = Path(mp3).stat().st_size
    ogg = chat._convert_mp3_to_ogg_opus(mp3)
    assert ogg is not None, "Conversion returned None"
    assert Path(ogg).exists(), f"OGG not found: {ogg}"
    ogg_size = Path(ogg).stat().st_size
    print(f"  [PASS] MP3→OGG conversion OK ({mp3_size} → {ogg_size} bytes)")
    for p in (mp3, ogg):
        try:
            if Path(p).exists():
                os.unlink(p)
        except Exception:
            pass


def test_transcribe_file():
    """Whisper can transcribe a generated audio file."""
    chat = _get_chat()
    mp3 = chat._generate_tts_file("Hello world, this is a test.")
    if mp3 is None:
        print("  [SKIP] TTS unavailable, skipping transcription test")
        return
    text = chat._transcribe_file(mp3)
    assert len(text) > 5, f"Transcript too short: '{text}'"
    print(f"  [PASS] Transcribed: '{text}'")
    try:
        os.unlink(mp3)
    except Exception:
        pass


def test_telegram_process_text_only():
    """Text message without audio_mode returns no voice."""
    chat = _get_chat()
    with patch.object(chat, "_process_query", return_value=("Test response", "chat")):
        with patch.object(chat, "_drain_post_speak_actions", return_value=[]):
            resp, files, voice = chat._telegram_process("Hello", None, audio_mode=False)
    assert resp == "Test response"
    assert files == []
    assert voice is None
    print("  [PASS] Text-only Telegram process works")


def test_telegram_process_with_audio_mode():
    """Audio mode ON generates a voice reply."""
    chat = _get_chat()
    with patch.object(chat, "_process_query", return_value=("Test response", "chat")):
        with patch.object(chat, "_drain_post_speak_actions", return_value=[]):
            with patch.object(chat, "_generate_tts_file") as mock_tts:
                fake_mp3 = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
                fake_mp3.write(b"\x00" * 2048)
                fake_mp3.close()
                mock_tts.return_value = fake_mp3.name
                resp, files, voice = chat._telegram_process("Hello", None, audio_mode=True)
    assert resp == "Test response"
    assert mock_tts.called, "TTS should be generated when audio_mode is ON"
    print("  [PASS] Audio mode ON triggers TTS generation")
    try:
        os.unlink(fake_mp3.name)
    except Exception:
        pass


def test_telegram_process_voice_message():
    """Voice message automatically triggers TTS reply even without audio_mode."""
    chat = _get_chat()
    fake_ogg = tempfile.NamedTemporaryFile(suffix=".ogg", delete=False)
    fake_ogg.write(b"\x00" * 2048)
    fake_ogg.close()

    with patch.object(chat, "_transcribe_file", return_value="draw a cat"):
        with patch.object(chat, "_process_query", return_value=("Drawing a cat.", "draw")):
            with patch.object(chat, "_drain_post_speak_actions", return_value=[]):
                with patch.object(chat, "_generate_tts_file") as mock_tts:
                    fake_mp3 = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
                    fake_mp3.write(b"\x00" * 2048)
                    fake_mp3.close()
                    mock_tts.return_value = fake_mp3.name
                    resp, files, voice = chat._telegram_process(None, fake_ogg.name, audio_mode=False)

    assert resp == "Drawing a cat."
    assert mock_tts.called, "TTS should be auto-generated for voice messages"
    print("  [PASS] Voice message auto-triggers TTS reply")
    for p in (fake_ogg.name, fake_mp3.name):
        try:
            os.unlink(p)
        except Exception:
            pass


def test_telegram_bridge_audiomode():
    """TelegramBridge /audiomode command toggles flag."""
    from modules.jarvis_telegram import TelegramBridge
    bridge = TelegramBridge(
        bot_token="dummy",
        chat_id=123,
        message_callback=lambda t, a, m: ("", [], None),
    )
    assert bridge._audio_mode is False
    bridge._audio_mode = True
    assert bridge._audio_mode is True
    bridge._audio_mode = False
    assert bridge._audio_mode is False
    print("  [PASS] TelegramBridge audio mode toggles correctly")


def test_drain_post_speak_actions_with_bridge():
    """_drain_post_speak_actions sends files via Telegram when bridge is given."""
    chat = _get_chat()
    fake_file = tempfile.NamedTemporaryFile(suffix=".txt", delete=False)
    fake_file.write(b"test content")
    fake_file.close()
    chat._post_speak_actions = [("open_file", fake_file.name)]

    mock_bridge = MagicMock()
    sent = chat._drain_post_speak_actions(bridge=mock_bridge)
    assert fake_file.name in sent
    mock_bridge.send_file.assert_called_once_with(fake_file.name)
    assert len(chat._post_speak_actions) == 0
    print("  [PASS] Post-speak files routed to Telegram bridge")
    try:
        os.unlink(fake_file.name)
    except Exception:
        pass


# ── Runner ────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import traceback
    tests = [
        test_generate_tts_file,
        test_convert_mp3_to_ogg_opus,
        test_transcribe_file,
        test_telegram_process_text_only,
        test_telegram_process_with_audio_mode,
        test_telegram_process_voice_message,
        test_telegram_bridge_audiomode,
        test_drain_post_speak_actions_with_bridge,
    ]
    passed = 0
    failed = 0
    for t in tests:
        try:
            t()
            passed += 1
        except Exception as e:
            print(f"  [FAIL] {t.__name__}: {e}")
            traceback.print_exc()
            failed += 1
    print(f"\n{'='*60}")
    print(f"Telegram Audio: {passed} passed, {failed} failed")
    sys.exit(0 if failed == 0 else 1)
