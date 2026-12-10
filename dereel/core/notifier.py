from loguru import logger
from telegram import Bot
from telegram.request import HTTPXRequest

from dereel.core.settings import get_settings

MAX_LENGTH = 4096


class Notifier:

    def __init__(self, bot_token: str | None = None, chat_id: str | None = None) -> None:
        if bot_token is None or chat_id is None:
            app_settings = get_settings()
            if bot_token is None:
                bot_token = app_settings.telegram_bot_token.get_secret_value()
            if chat_id is None:
                chat_id = app_settings.telegram_chat_id

        request = HTTPXRequest(connect_timeout=30.0, read_timeout=30.0)
        self._bot = Bot(token=bot_token, request=request)
        self._chat_id = chat_id

    async def send(self, message: str, dry_run: bool = False) -> bool:
        """Telegram 메시지를 발송하고 성공 여부를 반환한다."""
        if dry_run:
            logger.info(f"[DRY-RUN] 알림 발송 스킵\n{message}")
            return True

        text = message if len(message) <= MAX_LENGTH else message[:MAX_LENGTH - 3] + "..."

        try:
            await self._bot.send_message(
                chat_id=self._chat_id,
                text=text,
            )
            logger.info("Telegram 알림 발송 완료")
            return True
        except Exception as e:
            logger.error(f"Telegram 알림 발송 실패 — {e}")
            return False
