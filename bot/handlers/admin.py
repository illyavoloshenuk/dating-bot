"""Команды для админа: /stats и проверка анкет с жалобами."""
from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from .. import config
from ..db import db
from ..sender import safe_send

router = Router()
router.message.filter(F.from_user.id.in_(config.ADMIN_IDS))
router.callback_query.filter(F.from_user.id.in_(config.ADMIN_IDS))


@router.message(Command("stats"))
async def cmd_stats(message: Message):
    s = await db.stats()
    await message.answer(
        "📊 <b>Статистика</b>\n\n"
        f"Анкет: {s['users']} (👨 {s['men']} / 👩 {s['women']})\n"
        f"Активны за сутки: {s['active_day']}\n"
        f"Лайков: {s['likes']}\n"
        f"Мэтчей: {s['matches']}\n"
        f"На проверке: {s['on_review']}"
    )


@router.callback_query(F.data.startswith("adm:"))
async def admin_review(call: CallbackQuery, bot: Bot):
    _, action, target_id = call.data.split(":")
    target_id = int(target_id)
    if action == "ban":
        await db.update_field(target_id, "is_banned", True)
        await db.update_field(target_id, "under_review", False)
        await call.message.edit_text(f"🚫 Пользователь <code>{target_id}</code> забанен.")
        await safe_send(bot, target_id, "🚫 Твоя анкета заблокирована за нарушение правил.")
    else:
        await db.update_field(target_id, "under_review", False)
        await db.clear_reports(target_id)
        await call.message.edit_text(f"✅ Анкета <code>{target_id}</code> снова видна.")
    await call.answer()
