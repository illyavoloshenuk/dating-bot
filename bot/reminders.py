"""Фоновые задачи: напоминания тем, кто давно не заходил, и очистка старых дизлайков."""
import asyncio
import logging
import random
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Bot

from . import keyboards as kb
from . import texts as T
from .db import db
from .sender import safe_send

log = logging.getLogger(__name__)

CHECK_EVERY_SECONDS = 30 * 60   # проверяем раз в полчаса
SEND_FROM_HOUR, SEND_TO_HOUR = 11, 20  # пишем только днём по времени Германии


async def reminders_loop(bot: Bot) -> None:
    while True:
        try:
            hour = datetime.now(ZoneInfo("Europe/Berlin")).hour
            if SEND_FROM_HOUR <= hour < SEND_TO_HOUR:
                await send_reminders(bot)
            deleted = await db.cleanup_old_dislikes()
            if deleted:
                log.info("Удалено старых дизлайков: %s", deleted)
        except Exception:
            log.exception("Ошибка в напоминаниях")
        await asyncio.sleep(CHECK_EVERY_SECONDS)


async def send_reminders(bot: Bot) -> None:
    users = await db.users_to_remind()
    for user in users:
        pending = await db.pending_likes_count(user["id"])
        if pending:
            text = (f"💘 Тебя лайкнули ({pending})! Загляни, чтобы посмотреть, кто это. "
                    f"Жми «{T.BTN_FEED}»")
        else:
            text = random.choice(T.REMINDERS)
        await safe_send(bot, user["id"], text, reply_markup=kb.main_menu())
        await db.mark_reminded(user["id"])
        await asyncio.sleep(0.1)  # не спамим Telegram слишком быстро
    if users:
        log.info("Отправлено напоминаний: %s", len(users))
