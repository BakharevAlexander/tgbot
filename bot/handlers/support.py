from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from sqlalchemy import select
from bot.db import async_session
from bot.models import Staff, StaffRole
from bot.states import UserState  # ← КРИТИЧЕСКИ ВАЖНЫЙ ИМПОРТ
import re

router = Router()

@router.callback_query(F.data == "support")
async def start_support(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "✍️ Напишите ваше сообщение менеджеру (текст, фото или файл):"
    )
    await state.set_state(UserState.in_support_chat)
    await callback.answer()

@router.message(UserState.in_support_chat)
async def forward_to_managers(message: Message, bot: Bot):
    user = message.from_user
    header = f"📩 Сообщение от @{user.username or 'user'} (ID: {user.id})"

    async with async_session() as session:
        managers = await session.execute(
            select(Staff).join(StaffRole).where(StaffRole.role == "manager")
        )
        manager_list = managers.scalars().all()

    if not manager_list:
        await message.answer("❌ Нет доступных менеджеров. Попробуйте позже.")
        return

    for manager in manager_list:
        try:
            quick_text = f"{header}\n\n{message.text or ''}\n\n💡 Быстрая команда: /discount [процент] [ключ_тарифа]"
            if message.text:
                await bot.send_message(manager.tg_id, quick_text)
            elif message.photo:
                await bot.send_photo(
                    manager.tg_id,
                    photo=message.photo[-1].file_id,
                    caption=f"{header}\n\n{message.caption or ''}\n\n💡 Быстрая команда: /discount [процент] [ключ_тарифа]"
                )
            elif message.document:
                await bot.send_document(
                    manager.tg_id,
                    document=message.document.file_id,
                    caption=f"{header}\n\n{message.caption or ''}\n\n💡 Быстрая команда: /discount [процент] [ключ_тарифа]"
                )
        except Exception as e:
            print(f"Не удалось отправить менеджеру {manager.tg_id}: {e}")

    await message.answer("✅ Сообщение отправлено менеджеру!")
