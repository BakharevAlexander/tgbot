from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy import select
from bot.db import async_session
from bot.models import Tariff

async def get_dynamic_tariff_kb():
    async with async_session() as session:
        result = await session.execute(select(Tariff).where(Tariff.is_active == True))
        tariffs = result.scalars().all()
        buttons = [
            [InlineKeyboardButton(text=t.name, callback_data=f"tariff_{t.key}")]
            for t in tariffs
        ]
        return InlineKeyboardMarkup(inline_keyboard=buttons)

def approve_kb(sub_id: int):
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Одобрить", callback_data=f"approve_{sub_id}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject_{sub_id}")
        ]
    ])
