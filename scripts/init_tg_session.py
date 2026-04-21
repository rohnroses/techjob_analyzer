import asyncio
from pathlib import Path

from telethon import TelegramClient

from app.core.config import settings


async def main() -> None:
    if not settings.TELEGRAM_API_ID or not settings.TELEGRAM_API_HASH:
        raise RuntimeError("Set TELEGRAM_API_ID and TELEGRAM_API_HASH before initializing the Telegram session")

    session_path = Path(settings.TELEGRAM_SESSION_PATH)
    session_path.parent.mkdir(parents=True, exist_ok=True)

    client = TelegramClient(
        str(session_path),
        settings.TELEGRAM_API_ID,
        settings.TELEGRAM_API_HASH,
    )

    async with client:
        await client.start()
        me = await client.get_me()
        print(f"Telegram session initialized for {me.username or me.id}")


if __name__ == "__main__":
    asyncio.run(main())
