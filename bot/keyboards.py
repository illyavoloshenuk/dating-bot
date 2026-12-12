"""Клавиатуры (кнопки)."""
from aiogram.types import (InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton,
                           ReplyKeyboardMarkup)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from . import config
from . import texts as T


def reply(rows: list[list[str]], placeholder: str | None = None) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=t) for t in row] for row in rows],
        resize_keyboard=True,
        input_field_placeholder=placeholder,
    )


def main_menu() -> ReplyKeyboardMarkup:
    return reply([[T.BTN_FEED], [T.BTN_MY, T.BTN_MATCHES, T.BTN_SETTINGS]])


def feed_kb() -> ReplyKeyboardMarkup:
    return reply([[T.BTN_LIKE, T.BTN_LIKE_MSG, T.BTN_DISLIKE],
                  [T.BTN_BACK, T.BTN_REPORT, T.BTN_MENU]])


def skip_kb() -> ReplyKeyboardMarkup:
    return reply([[T.BTN_SKIP]])


def cancel_kb() -> ReplyKeyboardMarkup:
    return reply([[T.BTN_CANCEL]])


def location_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=T.BTN_LOCATION, request_location=True)]],
        resize_keyboard=True,
        input_field_placeholder="Или напиши город, например: Münster",
    )


def _rows(buttons: list, columns: int) -> list[list]:
    return [buttons[i:i + columns] for i in range(0, len(buttons), columns)]


def languages_kb(selected: dict[str, str]):
    """Нажатие на язык меняет уровень: нет → родной → средний → базовый → нет."""
    buttons = []
    for code, name in T.LANGUAGES.items():
        level = selected.get(code)
        text = f"{name} {T.LEVEL_MARKS[level]}" if level else name
        buttons.append(InlineKeyboardButton(text=text, callback_data=f"lang:{code}"))
    rows = _rows(buttons, 2)
    rows.append([InlineKeyboardButton(text=T.BTN_DONE, callback_data="lang:__done")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def categories_kb(selected: list[str]):
    buttons = []
    for key, (label, items) in T.INTEREST_CATEGORIES.items():
        n = sum(1 for x in selected if x in items)
        buttons.append(InlineKeyboardButton(text=f"{label} · {n}" if n else label,
                                            callback_data=f"icat:{key}"))
    rows = _rows(buttons, 2)
    rows.append([InlineKeyboardButton(text=f"{T.BTN_DONE} ({len(selected)}/{config.MAX_INTERESTS})",
                                      callback_data="int:__done")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def category_items_kb(category: str, selected: list[str]):
    _, items = T.INTEREST_CATEGORIES[category]
    buttons = [InlineKeyboardButton(text=("✅ " if k in selected else "") + v, callback_data=f"int:{k}")
               for k, v in items.items()]
    rows = _rows(buttons, 2)
    rows.append([InlineKeyboardButton(text="◀️ К категориям", callback_data="int:__back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def lifestyle_kb(key: str):
    _, options = T.LIFESTYLE[key]
    buttons = [InlineKeyboardButton(text=btn, callback_data=f"ls:{key}:{v}")
               for v, (btn, _) in options.items()]
    rows = _rows(buttons, 2)
    rows.append([InlineKeyboardButton(text=T.BTN_SKIP, callback_data=f"ls:{key}:skip")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def socials_kb(selected: dict[str, str]):
    buttons = [InlineKeyboardButton(text=("✅ " if k in selected else "") + name, callback_data=f"soc:{k}")
               for k, (name, _, _) in T.SOCIALS.items()]
    rows = _rows(buttons, 2)
    last = T.BTN_DONE if selected else T.BTN_SKIP
    rows.append([InlineKeyboardButton(text=last, callback_data="soc:__done")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def prompts_kb():
    b = InlineKeyboardBuilder()
    for i, q in enumerate(T.PROMPTS):
        b.button(text=q, callback_data=f"pq:{i}")
    b.button(text=T.BTN_SKIP, callback_data="pq:skip")
    b.adjust(1)
    return b.as_markup()


def report_kb(target_id: int):
    b = InlineKeyboardBuilder()
    for key, label in T.REPORT_REASONS.items():
        b.button(text=label, callback_data=f"rep:{target_id}:{key}")
    b.button(text=T.BTN_CANCEL, callback_data="rep:cancel")
    b.adjust(1)
    return b.as_markup()


def my_profile_kb():
    b = InlineKeyboardBuilder()
    b.button(text=T.BTN_RESTART, callback_data="prof:refill")
    b.button(text="🖼 Изменить фото", callback_data="prof:photos")
    b.button(text="📝 Изменить «О себе»", callback_data="prof:about")
    b.adjust(1)
    return b.as_markup()


def settings_kb(user):
    b = InlineKeyboardBuilder()
    b.button(text=f"📏 Радиус поиска: {T.RADIUS_OPTIONS.get(user['radius_km'], user['radius_km'])}",
             callback_data="set:radius")
    if user["is_active"]:
        b.button(text="⏸ Скрыть мою анкету", callback_data="set:pause")
    else:
        b.button(text="▶️ Снова показывать мою анкету", callback_data="set:resume")
    b.button(text="🗑 Удалить анкету", callback_data="set:delete")
    b.adjust(1)
    return b.as_markup()


def radius_kb():
    b = InlineKeyboardBuilder()
    for km, label in T.RADIUS_OPTIONS.items():
        b.button(text=label, callback_data=f"rad:{km}")
    b.adjust(2)
    return b.as_markup()


def delete_confirm_kb():
    b = InlineKeyboardBuilder()
    b.button(text="🗑 Да, удалить навсегда", callback_data="del:yes")
    b.button(text="Нет, оставить", callback_data="del:no")
    b.adjust(1)
    return b.as_markup()


def admin_review_kb(target_id: int):
    b = InlineKeyboardBuilder()
    b.button(text="🚫 Забанить", callback_data=f"adm:ban:{target_id}")
    b.button(text="✅ Всё ок, вернуть", callback_data=f"adm:ok:{target_id}")
    b.adjust(2)
    return b.as_markup()
