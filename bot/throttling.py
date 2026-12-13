"""Защита от спама: не даём одному человеку слать слишком много нажатий подряд.

Работает как «ведро с жетонами»: у каждого 5 жетонов, каждое сообщение или нажатие
тратит один, а жетоны восстанавливаются по 2 в секунду. Обычный человек этого
не заметит, а скрипт или бешеное нажатие кнопок — упрётся в лимит.
"""
import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

CAPACITY = 5      # сколько действий можно сделать подряд
REFILL_PER_SEC = 2  # сколько действий в секунду восстанавливается


class ThrottlingMiddleware(BaseMiddleware):
    def __init__(self) -> None:
        self._buckets: dict[int, tuple[float, float]] = {}  # user_id → (жетоны, время)

    def _allow(self, user_id: int) -> bool:
        now = time.monotonic()
        tokens, last = self._buckets.get(user_id, (CAPACITY, now))
        tokens = min(CAPACITY, tokens + (now - last) * REFILL_PER_SEC)
        if tokens < 1:
            self._buckets[user_id] = (tokens, now)
            return False
        self._buckets[user_id] = (tokens - 1, now)
        if len(self._buckets) > 50_000:  # чистим память от давно неактивных
            self._buckets = {k: v for k, v in self._buckets.items() if now - v[1] < 60}
        return True

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        # Альбом фото приходит пачкой сообщений — его не ограничиваем
        if isinstance(event, Message) and event.media_group_id:
            return await handler(event, data)
        if user and not self._allow(user.id):
            if isinstance(event, CallbackQuery):
                await event.answer("Не так быстро 🙂")
            return None
        return await handler(event, data)
