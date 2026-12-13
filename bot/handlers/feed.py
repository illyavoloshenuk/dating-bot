"""Лента анкет: лайк, лайк с сообщением, дизлайк, назад, жалоба."""
from html import escape

import asyncpg
from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from .. import config
from .. import keyboards as kb
from .. import texts as T
from ..db import db
from ..sender import safe_send, safe_send_profile, send_profile
from ..states import Feed
from ..utils import contact_link, has_link, write_url

router = Router()


async def show_next(bot: Bot, chat_id: int, me: int) -> None:
    """Показать следующую анкету: сначала тех, кто лайкнул, потом подбор."""
    viewer = await db.get_user(me)
    incoming = await db.next_incoming_like(me)
    if incoming:
        target, header = incoming, "💘 <b>Ты понравился(-ась) этому человеку!</b>"
        if incoming["like_message"]:
            await bot.send_message(chat_id, f"💌 Сообщение к лайку:\n<i>{escape(incoming['like_message'])}</i>")
    else:
        # Лента не заканчивается: рядом → вся Германия → по кругу пропущенные
        header = None
        target = (await db.next_candidate(me)
                  or await db.next_candidate(me, everywhere=True)
                  or await db.next_candidate(me, everywhere=True, recycle=True))

    if not target:
        # Сюда попадаем, только если подходящих людей нет вообще
        await db.update_field(me, "current_view", None)
        await bot.send_message(
            chat_id,
            "Пока нет анкет, которые тебе подходят 🙈\nЗагляни чуть позже — новые люди появляются каждый день.",
            reply_markup=kb.main_menu(),
        )
        return

    await send_profile(bot, chat_id, target, viewer, header)
    # Запоминаем анкету только после того, как её реально показали
    await db.update_field(me, "current_view", target["id"])


def match_message(other):
    """Сообщение о мэтче: подпись + кнопка «Написать» с готовым «Привет! Я из Bimloo»."""
    wish = ("Может, это твоя будущая жена 😉 Начни хотя бы с «Привет»!" if other["gender"] == "f"
            else "Может, это твой будущий муж 😉 Удачи!")
    text = f"🎉 <b>Взаимная симпатия с {escape(other['name'])}!</b>\n\n{wish}"
    url = write_url(other)
    if url:
        markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="💬 Написать", url=url)]])
        return text, markup
    return f"{text}\n\nНаписать 👉 {contact_link(other)}", None


async def _need_profile(message: Message, user) -> bool:
    if user is None:
        await message.answer("Сначала создай анкету — нажми /start")
        return True
    return False


@router.message(StateFilter(None), F.text == T.BTN_FEED)
async def open_feed(message: Message, bot: Bot, user):
    if await _need_profile(message, user):
        return
    if not user["is_active"]:
        await message.answer("Твоя анкета на паузе, поэтому тебя никто не видит. "
                             "Включить её можно в ⚙️ Настройках.")
    await message.answer("🔍 Ищу анкеты…", reply_markup=kb.feed_kb())
    await show_next(bot, message.chat.id, message.from_user.id)


async def do_like(bot: Bot, me_user, target_id: int, text: str | None = None) -> bool:
    """Ставит лайк. Возвращает False, если исчерпан дневной лимит."""
    me = me_user["id"]
    if await db.likes_today(me) >= config.LIKES_PER_DAY:
        await bot.send_message(me, f"На сегодня лайки закончились ({config.LIKES_PER_DAY} в день) 🙂 "
                                   "Это защита от спам-ботов. Возвращайся завтра!",
                               reply_markup=kb.main_menu())
        return False
    try:
        await db.react(me, target_id, "like", text)
    except asyncpg.ForeignKeyViolationError:
        return True  # анкету уже удалили

    target = await db.get_visible(target_id)
    if not target:
        return True

    if await db.has_liked(target_id, me):
        # Взаимная симпатия!
        text, markup = match_message(target)
        await bot.send_message(me, text, reply_markup=markup)
        me_fresh = await db.get_user(me)
        if await safe_send_profile(bot, target_id, me_fresh, target, "🎉 <b>Взаимная симпатия!</b>"):
            text, markup = match_message(me_fresh)
            await safe_send(bot, target_id, text, reply_markup=markup)
    elif await db.pending_likes_count(target_id) == 1:
        # Уведомляем только о первом новом лайке, чтобы не спамить
        await safe_send(bot, target_id, "💘 Ты кому-то понравился(-ась)! "
                                        f"Нажми «{T.BTN_FEED}», чтобы посмотреть.")
    return True


@router.message(StateFilter(None), F.text == T.BTN_LIKE)
async def like(message: Message, bot: Bot, user):
    if await _need_profile(message, user):
        return
    if user["current_view"] and not await do_like(bot, user, user["current_view"]):
        return
    await show_next(bot, message.chat.id, user["id"])


@router.message(StateFilter(None), F.text == T.BTN_DISLIKE)
async def dislike(message: Message, bot: Bot, user):
    if await _need_profile(message, user):
        return
    if user["current_view"]:
        try:
            await db.react(user["id"], user["current_view"], "dislike")
        except asyncpg.ForeignKeyViolationError:
            pass
    await show_next(bot, message.chat.id, user["id"])


# --- Лайк с сообщением ---
@router.message(StateFilter(None), F.text == T.BTN_LIKE_MSG)
async def like_with_message(message: Message, state: FSMContext, user):
    if await _need_profile(message, user):
        return
    if not user["current_view"]:
        await message.answer("Сначала открой анкету 🙂", reply_markup=kb.feed_kb())
        return
    await state.set_state(Feed.like_message)
    await state.update_data(target=user["current_view"])
    await message.answer("Напиши сообщение к лайку (до 300 символов):", reply_markup=kb.cancel_kb())


@router.message(Feed.like_message, F.text == T.BTN_CANCEL)
async def like_message_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Отменено. Анкета всё ещё перед тобой 👆", reply_markup=kb.feed_kb())


@router.message(Feed.like_message, F.text)
async def like_message_text(message: Message, state: FSMContext, bot: Bot, user):
    text = message.text.strip()
    if len(text) > 300:
        await message.answer(f"Слишком длинно ({len(text)}/300). Сократи:")
        return
    if has_link(text):
        await message.answer("Ссылки и @юзернеймы отправлять нельзя. Напиши без них:")
        return
    target = (await state.get_data()).get("target")
    await state.clear()
    await message.answer("💌 Отправлено!", reply_markup=kb.feed_kb())
    if target and not await do_like(bot, user, target, text):
        return
    await show_next(bot, message.chat.id, user["id"])


@router.message(Feed.like_message)
async def like_message_wrong(message: Message):
    await message.answer("Напиши сообщение текстом или нажми «Отмена».")


# --- Назад ---
@router.message(StateFilter(None), F.text == T.BTN_BACK)
async def go_back(message: Message, bot: Bot, user):
    if await _need_profile(message, user):
        return
    while True:
        target_id = await db.pop_last_dislike(user["id"])
        if target_id is None:
            await message.answer("Некуда возвращаться — пропущенных анкет нет 🙂", reply_markup=kb.feed_kb())
            return
        target = await db.get_visible(target_id)
        if target:
            break
        # Анкету скрыли или удалили — берём предыдущую

    await db.update_field(user["id"], "current_view", target_id)
    header = "⏪ <b>Возвращаемся к пропущенной анкете</b>"
    if await db.has_liked(target_id, user["id"]):
        header += "\n💘 Кстати, ты понравился(-ась) этому человеку!"
    await send_profile(bot, message.chat.id, target, user, header)


# --- Жалоба ---
@router.message(StateFilter(None), F.text == T.BTN_REPORT)
async def report_start(message: Message, user):
    if await _need_profile(message, user):
        return
    if not user["current_view"]:
        await message.answer("Сначала открой анкету 🙂")
        return
    await message.answer("Что не так с этой анкетой?", reply_markup=kb.report_kb(user["current_view"]))


@router.callback_query(F.data.startswith("rep:"))
async def report_reason(call: CallbackQuery, bot: Bot, user):
    if call.data == "rep:cancel":
        await call.message.delete()
        await call.answer("Отменено")
        return
    if user is None:
        await call.answer()
        return
    parts = call.data.split(":")
    if len(parts) != 3 or not parts[1].isdecimal() or parts[2] not in T.REPORT_REASONS:
        await call.answer()
        return
    _, target_id, reason = parts
    target_id = int(target_id)
    # Кнопку можно подделать: жаловаться можно только на анкету, которую тебе реально показывали
    if target_id == user["id"] or not (
            target_id == user["current_view"] or await db.has_reacted(user["id"], target_id)):
        await call.answer("Эта анкета недоступна", show_alert=True)
        return

    try:
        count = await db.report(user["id"], target_id, reason)
        await db.react(user["id"], target_id, "dislike")
    except asyncpg.ForeignKeyViolationError:
        count = 0

    await call.message.edit_text("Спасибо, жалоба отправлена 🙏 Больше ты эту анкету не увидишь.")
    await call.answer()

    if count >= config.REPORTS_TO_HIDE:
        target = await db.get_user(target_id)
        if target and not target["under_review"] and not target["is_banned"]:
            await db.update_field(target_id, "under_review", True)
            for admin in config.ADMIN_IDS:
                if await safe_send_profile(bot, admin, target, header=f"⚠️ <b>{count} жалоб(ы)</b> — анкета скрыта до проверки"):
                    await safe_send(bot, admin, f"ID: <code>{target_id}</code>. Последняя причина: "
                                                f"{T.REPORT_REASONS.get(reason, reason)}",
                                    reply_markup=kb.admin_review_kb(target_id))
    elif reason == "minor" and count > 0:
        # «Младше 18»: анкета НЕ скрывается (чтобы шутники не прятали чужие анкеты),
        # но сразу приходит админу на проверку, вне очереди
        target = await db.get_user(target_id)
        if target and not target["under_review"] and not target["is_banned"]:
            for admin in config.ADMIN_IDS:
                if await safe_send_profile(bot, admin, target,
                                           header="🚨 <b>Жалоба: возможно, младше 18</b> — проверь в первую очередь"):
                    await safe_send(bot, admin, f"ID: <code>{target_id}</code>. Жалоб всего: {count}. "
                                                "Анкета пока видна в ленте.",
                                    reply_markup=kb.admin_review_kb(target_id))

    if user["current_view"] == target_id:
        await show_next(bot, call.message.chat.id, user["id"])


@router.message(StateFilter(None), F.text == T.BTN_MENU)
async def to_menu(message: Message):
    await message.answer("Главное меню", reply_markup=kb.main_menu())
