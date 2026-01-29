import asyncio
import logging
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.bot import BotCommand
from aiogram.enums import ParseMode
from bot.config import BOT_TOKEN
from bot.handlers import start, tariff, moderation, manager, support
from bot.db import engine
from bot.models import Base

async def main():
    logging.basicConfig(level=logging.INFO)

    async with engine.begin() as conn:
        # КРИТИЧЕСКОЕ ИСПРАВЛЕНИЕ: checkfirst=True
        await conn.run_sync(Base.metadata.create_all, checkfirst=True)

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()

    dp.include_router(start.router)
    dp.include_router(tariff.router)
    dp.include_router(moderation.router)
    dp.include_router(manager.router)
    dp.include_router(support.router)

    await bot.set_my_commands([
        BotCommand(command="start", description="Главное меню"),
    ])

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
