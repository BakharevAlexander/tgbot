from aiogram import Router, F, Bot
from aiogram.types import Message
from sqlalchemy import select
from bot.db import async_session
from bot.models import Staff, StaffRole, Tariff, Subscription, ReferralVisit
import re

router = Router()

@router.message(F.text.startswith("/discount"))
async def handle_discount(message: Message, bot: Bot):
    async with async_session() as session:
        staff = await session.execute(
            select(Staff).join(StaffRole).where(
                Staff.tg_id == message.from_user.id,
                StaffRole.role == "manager"
            )
        )
        if not staff.scalar_one_or_none():
            return

    try:
        parts = message.text.split()
        if len(parts) != 3:
            raise ValueError()
        
        _, discount_str, tariff_key = parts
        discount = int(discount_str)
        if not (0 <= discount <= 100):
            raise ValueError()
            
        if not message.reply_to_message:
            await message.answer("ℹ️ Используйте эту команду в ответ на сообщение клиента.")
            return
            
        reply_text = message.reply_to_message.text or ""
        match = re.search(r"ID:\s*(\d+)", reply_text)
        if not match:
            await message.answer("❌ Не удалось определить ID клиента.")
            return
            
        user_tg_id = int(match.group(1))

    except:
        await message.answer(
            "ℹ️ Используйте: /discount [процент] [ключ_тарифа]\n"
            "Пример: /discount 15 basic",
            parse_mode=None
        )
        return

    async with async_session() as session:
        tariff = await session.execute(
            select(Tariff).where(Tariff.key == tariff_key, Tariff.is_active == True)
        )
        tariff = tariff.scalar_one_or_none()
        if not tariff:
            await message.answer(f"❌ Тариф '{tariff_key}' не найден.")
            return

        # Получаем последний ref_source
        last_ref = await session.execute(
            select(ReferralVisit.ref_source)
            .where(ReferralVisit.user_id == user_tg_id)
            .order_by(ReferralVisit.visited_at.desc())
            .limit(1)
        )
        ref_source = last_ref.scalar()

        existing = await session.execute(
            select(Subscription).where(
                Subscription.user_id == user_tg_id,
                Subscription.status == "pending"
            )
        )
        sub = existing.scalar_one_or_none()
        if not sub:
            sub = Subscription(
                user_id=user_tg_id,
                tariff_key=tariff_key,
                discount_percent=discount,
                final_price=int(tariff.price * (100 - discount) / 100),
                status="pending",
                ref_source=ref_source
            )
            session.add(sub)
        else:
            sub.tariff_key = tariff_key
            sub.discount_percent = discount
            sub.final_price = int(tariff.price * (100 - discount) / 100)
            sub.ref_source = ref_source
        await session.commit()

        await bot.send_message(
            user_tg_id,
            f"💬 Менеджер предложил вам тариф:\n"
            f"🔹 {tariff.name}\n"
            f"💰 Цена: {tariff.price} ₽ → {sub.final_price} ₽\n"
            f"📉 Скидка: {discount}%\n\n"
            f"Оплатите и пришлите чек!"
        )

    await message.answer(f"✅ Скидка {discount}% на тариф '{tariff_key}' применена для клиента {user_tg_id}")
