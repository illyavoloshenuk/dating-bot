"""Отправка анкет и уведомлений."""
import logging
import re
from html import unescape

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import InputMediaPhoto

from .db import db
from .utils import profile_caption

log = logging.getLogger(__name__)


CAPTION_LIMIT = 1024  # Telegram не даёт подпись к фото длиннее


def _visible_len(html_text: str) -> int:
    return len(unescape(re.sub(r"<[^>]+>", "", html_text)))


async def send_profile(bot: Bot, chat_id: int, target, viewer=None, header: str | None = None,
                       reply_markup=None) -> None:
    caption = profile_caption(target, viewer, header)
    photos = list(target["photos"])
    too_long = _visible_len(caption) > CAPTION_LIMIT
    photo_caption = None if too_long else caption

    if len(photos) == 1:
        await bot.send_photo(chat_id, photos[0], caption=photo_caption,
                             reply_markup=None if too_long else reply_markup)
    else:
        media = [InputMediaPhoto(media=p, caption=photo_caption if i == 0 else None, parse_mode="HTML")
                 for i, p in enumerate(photos)]
        await bot.send_media_group(chat_id, media=media)

    if too_long:
        # Длинная анкета: фото отдельно, текст отдельным сообщением
        await bot.send_message(chat_id, caption, reply_markup=reply_markup)
    elif reply_markup is not None and len(photos) > 1:
        await bot.send_message(chat_id, "👆", reply_markup=reply_markup)


async def safe_send(bot: Bot, chat_id: int, text: str, **kwargs) -> bool:
    """Отправить сообщение другому пользователю. Если он заблокировал бота — ставим анкету на паузу."""
    try:
        await bot.send_message(chat_id, text, **kwargs)
        return True
    except TelegramForbiddenError:
        await db.update_field(chat_id, "is_active", False)
    except TelegramBadRequest as e:
        log.warning("Не удалось отправить %s: %s", chat_id, e)
    return False


async def safe_send_profile(bot: Bot, chat_id: int, target, viewer=None, header=None) -> bool:
    try:
        await send_profile(bot, chat_id, target, viewer, header)
        return True
    except TelegramForbiddenError:
        await db.update_field(chat_id, "is_active", False)
    except TelegramBadRequest as e:
        log.warning("Не удалось отправить анкету %s: %s", chat_id, e)
    return False
