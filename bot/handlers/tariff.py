from aiogram import Router, F, Bot
from aiogram.types import CallbackQuery, FSInputFile
from aiogram.fsm.context import FSMContext
from pathlib import Path
from sqlalchemy import select
from bot.db import async_session
from bot.models import Tariff, Subscription, ReferralVisit
from bot.states import UserState

router = Router()

@router.callback_query(F.data.startswith("tariff_"))
async def tariff_selected(callback: CallbackQuery, state: FSMContext, bot: Bot):
    key = callback.data.replace("tariff_", "")
    user_id = callback.from_user.id

    async with async_session() as session:
        result = await session.execute(select(Tariff).where(Tariff.key == key, Tariff.is_active == True))
        tariff = result.scalar_one_or_none()
        if not tariff:
            await callback.answer("Тариф недоступен")
            return

        last_ref = await session.execute(
            select(ReferralVisit.ref_source)
            .where(ReferralVisit.user_id == user_id)
            .order_by(ReferralVisit.visited_at.desc())
            .limit(1)
        )
        ref_source = last_ref.scalar()

        existing = await session.execute(
            select(Subscription).where(
                Subscription.user_id == user_id,
                Subscription.status == "pending"
            )
        )
        sub = existing.scalar_one_or_none()
        if not sub:
            sub = Subscription(
                user_id=user_id,
                tariff_key=key,
                discount_percent=0,
                final_price=tariff.price,
                status="pending",
                ref_source=ref_source
            )
            session.add(sub)
        else:
            sub.tariff_key = key
            sub.discount_percent = 0
            sub.final_price = tariff.price
            sub.ref_source = ref_source

        await session.commit()

    caption = (
        f"Тариф: {tariff.name} ({tariff.price} ₽)\n\n"
        f"{tariff.instructions}\n\n"
        "После оплаты пришлите чек."
    )

    if tariff.photo_path and Path(tariff.photo_path).exists():
        photo = FSInputFile(tariff.photo_path)
        await callback.message.answer_photo(photo=photo, caption=caption)
    else:
        await callback.message.answer(caption)

    await callback.answer()
    await state.set_state(UserState.waiting_for_receipt)
