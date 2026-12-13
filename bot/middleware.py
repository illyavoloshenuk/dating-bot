"""Перед каждым сообщением: обновляем «был онлайн», подгружаем анкету, блокируем забаненных."""
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.filters import Filter
from aiogram.types import CallbackQuery, Message, TelegramObject

from . import config
from .db import db


class UserMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user = data.get("event_from_user")
        user = await db.touch(tg_user.id, tg_user.username) if tg_user else None

        if user and user["is_banned"] and tg_user.id not in config.ADMIN_IDS:
            if isinstance(event, Message):
                await event.answer("🚫 Твоя анкета заблокирована за нарушение правил.")
            elif isinstance(event, CallbackQuery):
                await event.answer("🚫 Анкета заблокирована", show_alert=True)
            return None

        data["user"] = user
        return await handler(event, data)


class HasProfile(Filter):
    """Пропускает только тех, у кого есть анкета (защита от старых кнопок после удаления)."""
    async def __call__(self, event: TelegramObject, user=None) -> bool:
        return user is not None
