from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from sqlalchemy import select
from bot.db import async_session
from bot.models import User, ReferralVisit
from bot.states import UserState
from bot.keyboards import get_dynamic_tariff_kb
from datetime import datetime, timezone

router = Router()

main_menu_kb = InlineKeyboardMarkup(inline_keyboard=[
    [InlineKeyboardButton(text="🚀 Выбрать тариф", callback_data="show_tariffs")],
    [InlineKeyboardButton(text="💬 Написать менеджеру", callback_data="support")]
])

@router.message(F.text.startswith("/start"))
async def cmd_start(message: Message, state: FSMContext):
    user = message.from_user
    args = message.text.split()
    ref_source = args[1] if len(args) > 1 else None

    async with async_session() as session:
        result = await session.execute(select(User).where(User.tg_id == user.id))
        db_user = result.scalar_one_or_none()
        if not db_user:
            db_user = User(
                tg_id=user.id,
                username=user.username,
                first_name=user.first_name,
                last_name=user.last_name
            )
            session.add(db_user)
            await session.commit()

        if ref_source:
            visit = ReferralVisit(user_id=user.id, ref_source=ref_source)
            session.add(visit)
            await session.commit()

    await message.answer(
        "👋 Добро пожаловать!\n\nВыберите действие:",
        reply_markup=main_menu_kb
    )

@router.callback_query(F.data == "show_tariffs")
async def show_tariffs(callback: CallbackQuery, state: FSMContext):
    kb = await get_dynamic_tariff_kb()
    await callback.message.answer("Выберите тариф:", reply_markup=kb)
    await state.set_state(UserState.choosing_tariff)
    await callback.answer()
