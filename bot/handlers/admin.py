"""Команды для админа: статистика, список анкет, просмотр анкеты по ID, проверка жалоб.
Работают только для Telegram ID из ADMIN_IDS в файле .env."""
from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message

from .. import config
from .. import texts as T
from ..db import db
from ..sender import safe_send, send_profile

router = Router()
router.message.filter(F.from_user.id.in_(config.ADMIN_IDS))
router.callback_query.filter(F.from_user.id.in_(config.ADMIN_IDS))


@router.message(Command("admin"))
async def cmd_admin(message: Message):
    await message.answer(
        "<b>Команды админа</b>\n\n"
        "/stats — статистика\n"
        "/users — последние 20 анкет\n"
        "/user ID — посмотреть анкету по ID\n"
        "/ban ID — забанить\n"
        "/unban ID — разбанить"
    )


@router.message(Command("stats"))
async def cmd_stats(message: Message):
    s = await db.stats()
    goals = await db.stats_groups("goal")
    cities = await db.stats_groups("city", 5)
    goals_text = "\n".join(f"  {T.GOALS.get(g['key'], g['key'])}: {g['n']}" for g in goals) or "  —"
    cities_text = "\n".join(f"  {escape(c['key'])}: {c['n']}" for c in cities) or "  —"
    await message.answer(
        "📊 <b>Статистика</b>\n\n"
        f"<b>Анкет всего:</b> {s['users']}\n"
        f"👨 Парней: {s['men']}\n"
        f"👩 Девушек: {s['women']}\n"
        f"Средний возраст: {s['avg_age'] or '—'}\n\n"
        "<b>Кто кого ищет</b>\n"
        f"  👨→👩 парни ищут девушек: {s['m_f']}\n"
        f"  👨→👨 парни ищут парней: {s['m_m']}\n"
        f"  👨→🤷 парни, без разницы: {s['m_a']}\n"
        f"  👩→👨 девушки ищут парней: {s['f_m']}\n"
        f"  👩→👩 девушки ищут девушек: {s['f_f']}\n"
        f"  👩→🤷 девушки, без разницы: {s['f_a']}\n\n"
        f"<b>Цели</b>\n{goals_text}\n\n"
        f"<b>Топ городов</b>\n{cities_text}\n\n"
        "<b>Активность</b>\n"
        f"  Новых за сутки: {s['new_day']} · за неделю: {s['new_week']}\n"
        f"  Заходили за сутки: {s['active_day']} · за неделю: {s['active_week']}\n"
        f"  Лайков: {s['likes']} · дизлайков: {s['dislikes']}\n"
        f"  Мэтчей: {s['matches']}\n\n"
        f"⏸ На паузе: {s['paused']} · ⚠️ На проверке: {s['on_review']} · 🚫 Забанено: {s['banned']}"
    )


@router.message(Command("users"))
async def cmd_users(message: Message):
    rows = await db.recent_users()
    if not rows:
        await message.answer("Анкет пока нет")
        return
    lines = ["👥 <b>Последние анкеты</b> (новые сверху)", ""]
    for u in rows:
        sex = "👨" if u["gender"] == "m" else "👩"
        nick = f" @{escape(u['username'])}" if u["username"] else ""
        ban = " 🚫" if u["is_banned"] else ""
        lines.append(f"{sex} {escape(u['name'])}, {u['age']}, {escape(u['city'])}{nick}{ban}\n"
                     f"     ID: <code>{u['id']}</code> · был {u['last_active']:%d.%m %H:%M}")
    lines.append("\nПосмотреть анкету: /user ID")
    await message.answer("\n".join(lines))


async def _get_target(message: Message, command: CommandObject):
    if not command.args or not command.args.strip().isdigit():
        await message.answer(f"Напиши ID, например: <code>/{command.command} 123456789</code>")
        return None
    user = await db.get_user(int(command.args.strip()))
    if not user:
        await message.answer("Анкета с таким ID не найдена")
    return user


@router.message(Command("user"))
async def cmd_user(message: Message, command: CommandObject, bot: Bot):
    u = await _get_target(message, command)
    if not u:
        return
    status = "🚫 забанен" if u["is_banned"] else "⏸ на паузе" if not u["is_active"] else "✅ активна"
    await send_profile(bot, message.chat.id, u, header=f"ID <code>{u['id']}</code> · {status}")


@router.message(Command("ban", "unban"))
async def cmd_ban(message: Message, command: CommandObject):
    u = await _get_target(message, command)
    if not u:
        return
    ban = command.command == "ban"
    await db.update_field(u["id"], "is_banned", ban)
    await db.update_field(u["id"], "under_review", False)
    await message.answer(f"{'🚫 Забанен' if ban else '✅ Разбанен'}: {escape(u['name'])} (<code>{u['id']}</code>)")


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
        await call.message.edit_text(f"✅ Анкета <code>{target_id}</code> проверена, всё ок. Жалобы сброшены.")
    await call.answer()
