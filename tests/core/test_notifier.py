from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import SecretStr

from dereel.core import notifier as notifier_module
from dereel.core.notifier import MAX_LENGTH, Notifier
from dereel.core.settings import get_settings


@pytest.mark.asyncio
async def test_notifier_dry_run_skips_send_and_returns_true(monkeypatch):
    mock_bot = MagicMock()
    mock_bot.send_message = AsyncMock()
    monkeypatch.setattr(notifier_module, "Bot", MagicMock(return_value=mock_bot))

    notifier = Notifier(bot_token="123456:TEST_TOKEN", chat_id="999")
    sent = await notifier.send("테스트 메시지", dry_run=True)

    assert sent is True
    mock_bot.send_message.assert_not_called()


@pytest.mark.asyncio
async def test_notifier_send_success_and_truncates_long_message(monkeypatch):
    mock_bot = MagicMock()
    mock_bot.send_message = AsyncMock()
    bot_cls = MagicMock(return_value=mock_bot)
    monkeypatch.setattr(notifier_module, "Bot", bot_cls)

    notifier = Notifier(bot_token="123456:TEST_TOKEN", chat_id="999")
    long_msg = "A" * (MAX_LENGTH + 100)
    sent = await notifier.send(long_msg, dry_run=False)

    assert sent is True
    assert bot_cls.call_args.kwargs["token"] == "123456:TEST_TOKEN"
    mock_bot.send_message.assert_awaited_once()
    sent_text = mock_bot.send_message.call_args.kwargs["text"]
    assert mock_bot.send_message.call_args.kwargs["chat_id"] == "999"
    assert len(sent_text) == MAX_LENGTH
    assert sent_text.endswith("...")


@pytest.mark.asyncio
async def test_notifier_send_returns_false_on_error(monkeypatch):
    mock_bot = MagicMock()
    mock_bot.send_message = AsyncMock(side_effect=RuntimeError("network error"))
    monkeypatch.setattr(notifier_module, "Bot", MagicMock(return_value=mock_bot))

    notifier = Notifier(bot_token="123456:TEST_TOKEN", chat_id="999")
    sent = await notifier.send("테스트 메시지", dry_run=False)

    assert sent is False


def test_get_settings_loads_secret_str_lazily(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "secret-bot-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    get_settings.cache_clear()
    try:
        loaded = get_settings()
        assert isinstance(loaded.telegram_bot_token, SecretStr)
        assert loaded.telegram_bot_token.get_secret_value() == "secret-bot-token"
        assert loaded.telegram_chat_id == "12345"
        assert "secret-bot-token" not in repr(loaded)
    finally:
        get_settings.cache_clear()
