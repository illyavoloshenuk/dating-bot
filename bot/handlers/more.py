"""«✨ Рассказать о себе больше» — необязательные детали анкеты, заполняются после регистрации."""
from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove

from .. import keyboards as kb
from .. import texts as T
from ..db import db
from ..middleware import HasProfile
from ..sender import send_profile
from ..states import More
from ..utils import clean_nick, has_link, to_dict, to_list

router = Router()
router.callback_query.filter(HasProfile())

MENU_TEXT = ("✨ <b>Расскажи о себе больше</b>\n\n"
             "Всё необязательно — заполняй, что хочешь. Анкеты с подробностями получают больше лайков 😉")
BTN_REMOVE = "🗑 Убрать"


def _filled(user) -> set[str]:
    filled = set(to_dict(user["lifestyle"]))
    if user["about"]:
        filled.add("about")
    if user["prompt_q"] and user["prompt_a"]:
        filled.add("prompt")
    if user["height"]:
        filled.add("height")
    if user["socials"]:
        filled.add("socials")
    return filled


async def _edit(call: CallbackQuery, text: str, markup=None):
    try:
        await call.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        pass  # сообщение не изменилось (или было фото) — не страшно


async def send_menu(message: Message, user_id: int):
    user = await db.get_user(user_id)
    await message.answer(MENU_TEXT, reply_markup=kb.more_menu_kb(_filled(user)))


# --- Меню ---
@router.callback_query(F.data == "more:menu")
async def menu(call: CallbackQuery, state: FSMContext, user):
    await state.clear()
    await call.answer()
    if call.message.photo:  # кнопка под фото — шлём меню отдельным сообщением
        await call.message.answer(MENU_TEXT, reply_markup=kb.more_menu_kb(_filled(user)))
    else:
        await _edit(call, MENU_TEXT, kb.more_menu_kb(_filled(user)))


@router.callback_query(F.data == "more:done")
async def done(call: CallbackQuery):
    await call.answer()
    await _edit(call, "👍 Сохранено! Изменить можно в любой момент: «👤 Моя анкета» → «✨ Рассказать о себе больше».")
    await call.message.answer("Главное меню", reply_markup=kb.main_menu())


@router.callback_query(F.data == "more:preview")
async def preview(call: CallbackQuery, bot: Bot, user):
    await call.answer()
    await send_profile(bot, call.message.chat.id, user, header="Так тебя видят другие:")
    await call.message.answer(MENU_TEXT, reply_markup=kb.more_menu_kb(_filled(user)))


# --- Вопросы с выбором: образование, общение, язык любви, зодиак, курение, алкоголь, спорт, дети ---
@router.callback_query(F.data.startswith("more:"), F.data.func(lambda d: d.split(":", 1)[1] in T.DETAIL_CHOICES))
async def choice_open(call: CallbackQuery, user):
    key = call.data.split(":", 1)[1]
    await call.answer()
    current = to_dict(user["lifestyle"]).get(key)
    await _edit(call, T.DETAIL_CHOICES[key][0], kb.detail_options_kb(key, current))


@router.callback_query(F.data.startswith("mset:"))
async def choice_set(call: CallbackQuery, user):
    parts = call.data.split(":")
    if len(parts) != 3 or parts[1] not in T.DETAIL_CHOICES:
        await call.answer()
        return
    _, key, value = parts
    details = to_dict(user["lifestyle"])
    if value == "__del":
        details.pop(key, None)
    elif value in T.DETAIL_CHOICES[key][1]:
        details[key] = value
    else:
        await call.answer()
        return
    await db.update_field(user["id"], "lifestyle", to_list(details))
    await call.answer("Сохранено ✅" if value != "__del" else "Убрано")
    fresh = await db.get_user(user["id"])
    await _edit(call, MENU_TEXT, kb.more_menu_kb(_filled(fresh)))


# --- О себе ---
@router.callback_query(F.data == "more:about")
async def about_open(call: CallbackQuery, state: FSMContext, user):
    await call.answer()
    await state.set_state(More.about)
    rows = [[T.BTN_CANCEL]] + ([[BTN_REMOVE]] if user["about"] else [])
    await call.message.answer("📝 Расскажи немного о себе (до 300 символов). Ссылки и @юзернеймы писать нельзя.",
                              reply_markup=kb.reply(rows))


@router.message(More.about, F.text)
async def about_text(message: Message, state: FSMContext):
    text = message.text.strip()
    if text == T.BTN_CANCEL:
        about = ...
    elif text == BTN_REMOVE:
        about = None
    else:
        if len(text) > 300:
            await message.answer(f"Слишком длинно ({len(text)}/300). Сократи, пожалуйста:")
            return
        if has_link(text):
            await message.answer("Ссылки и @юзернеймы в анкете запрещены. Напиши без них:")
            return
        about = text
    if about is not ...:
        await db.update_field(message.from_user.id, "about", about)
    await _back_to_menu(message, state, "Сохранено ✅" if about is not ... else "Ок")


# --- Вопрос-ответ ---
@router.callback_query(F.data == "more:prompt")
async def prompt_open(call: CallbackQuery, user):
    await call.answer()
    await _edit(call, "❓ Выбери вопрос, на который ответишь в анкете:",
                kb.edit_prompts_kb(bool(user["prompt_q"])))


@router.callback_query(F.data.startswith("epq:"))
async def prompt_pick(call: CallbackQuery, state: FSMContext, user):
    value = call.data.split(":", 1)[1]
    await call.answer()
    if value == "del":
        await db.update_field(user["id"], "prompt_q", None)
        await db.update_field(user["id"], "prompt_a", None)
        fresh = await db.get_user(user["id"])
        await _edit(call, MENU_TEXT, kb.more_menu_kb(_filled(fresh)))
        return
    if not value.isdecimal() or not 0 <= int(value) < len(T.PROMPTS):
        return
    await state.set_state(More.prompt_a)
    await state.update_data(prompt_q=T.PROMPTS[int(value)])
    await _edit(call, f"<b>{T.PROMPTS[int(value)]}</b>")
    await call.message.answer("Напиши ответ (до 150 символов):", reply_markup=kb.cancel_kb())


@router.message(More.prompt_a, F.text)
async def prompt_answer(message: Message, state: FSMContext):
    text = message.text.strip()
    if text != T.BTN_CANCEL:
        if len(text) > 150:
            await message.answer(f"Слишком длинно ({len(text)}/150). Сократи:")
            return
        if has_link(text):
            await message.answer("Без ссылок и @юзернеймов, пожалуйста:")
            return
        question = (await state.get_data()).get("prompt_q")
        await db.update_field(message.from_user.id, "prompt_q", question)
        await db.update_field(message.from_user.id, "prompt_a", text)
    await _back_to_menu(message, state, "Ок" if text == T.BTN_CANCEL else "Сохранено ✅")


# --- Рост ---
@router.callback_query(F.data == "more:height")
async def height_open(call: CallbackQuery, state: FSMContext, user):
    await call.answer()
    await state.set_state(More.height)
    rows = [[T.BTN_CANCEL]] + ([[BTN_REMOVE]] if user["height"] else [])
    await call.message.answer("📏 Какой у тебя рост в сантиметрах? Например: 175", reply_markup=kb.reply(rows))


@router.message(More.height, F.text)
async def height_text(message: Message, state: FSMContext):
    text = message.text.strip().lower().replace("см", "").strip()
    if message.text == T.BTN_CANCEL:
        await _back_to_menu(message, state, "Ок")
        return
    if message.text == BTN_REMOVE:
        await db.update_field(message.from_user.id, "height", None)
        await _back_to_menu(message, state, "Убрано")
        return
    if not text.isascii() or not text.isdigit() or not 130 <= int(text) <= 230:
        await message.answer("Напиши рост числом от 130 до 230, например: 175")
        return
    await db.update_field(message.from_user.id, "height", int(text))
    await _back_to_menu(message, state, "Сохранено ✅")


# --- Соцсети ---
SOCIALS_TEXT = "📱 Выбери соцсеть и напиши ник (только ник, без ссылки):"


@router.callback_query(F.data == "more:socials")
async def socials_open(call: CallbackQuery, user):
    await call.answer()
    await _edit(call, SOCIALS_TEXT, kb.socials_kb(to_dict(user["socials"])))


@router.callback_query(F.data.startswith("esoc:"))
async def social_pick(call: CallbackQuery, state: FSMContext, user):
    net = call.data.split(":", 1)[1]
    await call.answer()
    if net == "__done":
        await _edit(call, MENU_TEXT, kb.more_menu_kb(_filled(user)))
        return
    if net not in T.SOCIALS:
        return
    name, _, example = T.SOCIALS[net]
    await state.set_state(More.social_nick)
    await state.update_data(net=net)
    rows = [[T.BTN_CANCEL]] + ([[BTN_REMOVE]] if net in to_dict(user["socials"]) else [])
    await call.message.answer(f"Напиши свой ник в <b>{name}</b> (без ссылки). Например: <code>{example}</code>",
                              reply_markup=kb.reply(rows))


@router.message(More.social_nick, F.text)
async def social_nick(message: Message, state: FSMContext):
    net = (await state.get_data()).get("net")
    if net not in T.SOCIALS:
        await _back_to_menu(message, state, "Ок")
        return
    name, pattern, _ = T.SOCIALS[net]
    user = await db.get_user(message.from_user.id)
    socials = to_dict(user["socials"])

    if message.text == T.BTN_CANCEL:
        note = "Ок"
    elif message.text == BTN_REMOVE:
        socials.pop(net, None)
        note = f"{name} убран"
    else:
        nick = clean_nick(message.text, pattern)
        if not nick:
            await message.answer(f"Это не похоже на ник в {name} 🤔 Только латинские буквы, цифры, "
                                 "точка и _, без ссылок. Попробуй ещё раз или нажми «Отмена».")
            return
        socials[net] = nick
        note = f"✅ {name} сохранён"
    await db.update_field(message.from_user.id, "socials", to_list(socials))
    await state.clear()
    await message.answer(note, reply_markup=ReplyKeyboardRemove())
    await message.answer(SOCIALS_TEXT, reply_markup=kb.socials_kb(socials))


# --- Общее ---
async def _back_to_menu(message: Message, state: FSMContext, note: str):
    await state.clear()
    await message.answer(note, reply_markup=kb.main_menu())
    await send_menu(message, message.from_user.id)


@router.message(StateFilter(More.about, More.prompt_a, More.height, More.social_nick))
async def need_text(message: Message):
    await message.answer("Напиши ответ текстом или нажми «Отмена» ✍️")
