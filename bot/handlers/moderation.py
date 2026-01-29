from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from sqlalchemy import select
from bot.db import async_session
from bot.models import Subscription, Staff, StaffRole
from bot.keyboards import approve_kb
from datetime import datetime, timezone, timedelta

router = Router()

@router.message(F.content_type.in_({"photo", "document"}))
async def receive_receipt(message: Message, state: FSMContext, bot: Bot):
    user_id = message.from_user.id

    async with async_session() as session:
        result = await session.execute(
            select(Subscription).where(
                Subscription.user_id == user_id,
                Subscription.status == "pending"
            )
        )
        sub = result.scalar_one_or_none()

        if not sub:
            await message.answer("❌ У вас нет активного запроса на оплату. Выберите тариф или дождитесь предложения от менеджера.")
            return

        file_id = message.photo[-1].file_id if message.photo else message.document.file_id
        caption = message.caption or ""
        sub.payment_proof_file_id = file_id
        await session.commit()
        sub_id = sub.id

    async with async_session() as session:
        verifiers = await session.execute(
            select(Staff).join(StaffRole).where(StaffRole.role == "verifier")
        )
        for verifier in verifiers.scalars():
            try:
                await bot.send_message(
                    chat_id=verifier.tg_id,
                    text=(
                        f"Новая оплата!\n"
                        f"Пользователь: @{message.from_user.username} (ID: {user_id})\n"
                        f"Тариф: {sub.tariff_key}\n"
                        f"Скидка: {sub.discount_percent or 0}%\n"
                        f"Итог: {sub.final_price} ₽\n"
                        f"Комментарий: {caption}"
                    ),
                    reply_markup=approve_kb(sub_id)
                )
                if message.photo:
                    await bot.send_photo(chat_id=verifier.tg_id, photo=file_id)
                else:
                    await bot.send_document(chat_id=verifier.tg_id, document=file_id)
            except Exception as e:
                print(f"Не удалось отправить верификатору {verifier.tg_id}: {e}")

    await message.answer("✅ Чек отправлен на проверку. Ожидайте подтверждения.")
    await state.clear()

@router.callback_query(F.data.startswith("approve_"))
async def approve_payment(callback: CallbackQuery, bot: Bot):
    sub_id = int(callback.data.split("_")[1])
    async with async_session() as session:
        staff = await session.execute(
            select(Staff).join(StaffRole).where(
                Staff.tg_id == callback.from_user.id,
                StaffRole.role == "verifier"
            )
        )
        if not staff.scalar_one_or_none():
            await callback.answer("Только верификаторы могут подтверждать")
            return

        sub = await session.get(Subscription, sub_id)
        if not sub or sub.status != "pending":
            await callback.answer("Неверный статус")
            return

        sub.status = "approved"
        sub.approved_by = callback.from_user.id
        sub.approved_at = datetime.now(timezone.utc)
        sub.expires_at = datetime.now(timezone.utc) + timedelta(days=30)
        await session.commit()

        await bot.send_message(
            chat_id=sub.user_id,
            text="✅ Оплата подтверждена! Доступ активирован на 30 дней.\n\n👉 Перейдите в бот: https://t.me/access_bot"
        )

    await callback.answer("✅ Подтверждено")

@router.callback_query(F.data.startswith("reject_"))
async def reject_payment(callback: CallbackQuery, bot: Bot):
    sub_id = int(callback.data.split("_")[1])
    async with async_session() as session:
        staff = await session.execute(
            select(Staff).join(StaffRole).where(
                Staff.tg_id == callback.from_user.id,
                StaffRole.role == "verifier"
            )
        )
        if not staff.scalar_one_or_none():
            return

        sub = await session.get(Subscription, sub_id)
        if sub and sub.status == "pending":
            sub.status = "rejected"
            await session.commit()
            await bot.send_message(chat_id=sub.user_id, text="❌ В оплате отказано.")
    await callback.answer("❌ Отклонено")
