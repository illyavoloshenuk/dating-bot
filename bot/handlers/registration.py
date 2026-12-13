"""Создание анкеты — шаг за шагом."""
import asyncio
import re
from collections import defaultdict

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove

from .. import config
from .. import keyboards as kb
from .. import texts as T
from ..db import db
from ..sender import send_profile
from ..states import Reg
from ..utils import clean_nick, find_city, has_link, nearest_city, to_list, valid_name

router = Router()

# Когда человек шлёт несколько фото разом, они приходят почти одновременно.
# Замок не даёт им перезаписать друг друга.
_photo_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)


async def start_registration(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(Reg.name)
    await message.answer("Как тебя зовут?", reply_markup=ReplyKeyboardRemove())


@router.callback_query(F.data == "reg:start")
async def cb_start(call: CallbackQuery, state: FSMContext):
    await call.answer()
    await start_registration(call.message, state)


# 1. Имя
@router.message(Reg.name, F.text)
async def reg_name(message: Message, state: FSMContext):
    name = " ".join(message.text.split())
    if not valid_name(name):
        await message.answer("Имя — только буквами, от 2 до 30 символов, без цифр, точек и смайликов. "
                             "Например: Аня или Анна-Мария. Попробуй ещё раз:")
        return
    await state.update_data(name=name)
    await state.set_state(Reg.age)
    await message.answer("Сколько тебе лет?")


# 2. Возраст
@router.message(Reg.age, F.text)
async def reg_age(message: Message, state: FSMContext):
    text = message.text.strip()
    if not re.fullmatch(r"[0-9]{1,3}", text):
        await message.answer("Напиши возраст числом, например: 23")
        return
    age = int(text)
    if age < 18:
        await state.clear()
        await message.answer("Извини, бот только для совершеннолетних 🙏")
        return
    if age > 99:
        await message.answer("Хм, проверь возраст 🙂")
        return
    await state.update_data(age=age)
    await state.set_state(Reg.gender)
    await message.answer("Кто ты?", reply_markup=kb.reply([list(T.GENDER_BTNS)]))


# 3. Пол
@router.message(Reg.gender, F.text.in_(T.GENDER_BTNS))
async def reg_gender(message: Message, state: FSMContext):
    await state.update_data(gender=T.GENDER_BTNS[message.text])
    await state.set_state(Reg.looking_for)
    await message.answer("Кого ты ищешь?", reply_markup=kb.reply([list(T.LOOKING_BTNS)]))


# 4. Кого ищет
@router.message(Reg.looking_for, F.text.in_(T.LOOKING_BTNS))
async def reg_looking(message: Message, state: FSMContext):
    await state.update_data(looking_for=T.LOOKING_BTNS[message.text])
    await state.set_state(Reg.goal)
    goals = list(T.GOALS.values())
    await message.answer(
        "Какая у тебя цель знакомства?\n"
        "<i>Мы показываем только людей с такой же целью.</i>",
        reply_markup=kb.reply([goals[:2], goals[2:]]),
    )


# 5. Цель
@router.message(Reg.goal, F.text.in_(set(T.GOALS.values())))
async def reg_goal(message: Message, state: FSMContext):
    goal = next(k for k, v in T.GOALS.items() if v == message.text)
    await state.update_data(goal=goal)
    await state.set_state(Reg.city)
    await message.answer(
        "Где ты живёшь? Напиши город (например, <b>Münster</b> или <b>Мюнстер</b>) "
        "или отправь геолокацию — так поиск по расстоянию будет точнее.\n\n"
        "<i>Кнопка геолокации работает только в телефоне. На компьютере просто напиши город.</i>",
        reply_markup=kb.location_kb(),
    )


# 6. Город
LANG_TEXT = ("На каких языках ты говоришь?\n\n"
             "Нажимай на язык, чтобы выбрать уровень:\n"
             "●●● родной → ●●○ средний → ●○○ базовый → убрать")


async def _after_city(message: Message, state: FSMContext, city: str, lat: float, lon: float):
    await state.update_data(city=city, lat=lat, lon=lon, lang_sel={})
    await state.set_state(Reg.languages)
    await message.answer(f"📍 {city}", reply_markup=ReplyKeyboardRemove())
    await message.answer(LANG_TEXT, reply_markup=kb.languages_kb({}))


@router.message(Reg.city, F.location)
async def reg_city_location(message: Message, state: FSMContext):
    lat, lon = message.location.latitude, message.location.longitude
    # Округляем координаты (~1 км), чтобы не хранить точный адрес
    lat, lon = round(lat, 2), round(lon, 2)
    await _after_city(message, state, nearest_city(lat, lon), lat, lon)


@router.message(Reg.city, F.text)
async def reg_city_text(message: Message, state: FSMContext):
    found = find_city(message.text)
    if not found:
        await message.answer(
            "Не нашёл такой город 🤔 Напиши ближайший крупный город по-немецки "
            "или нажми «📍 Отправить геолокацию» (работает с телефона)."
        )
        return
    await _after_city(message, state, *found)


async def _safe_edit(call: CallbackQuery, text: str | None = None, markup=None):
    try:
        if text is None:
            await call.message.edit_reply_markup(reply_markup=markup)
        else:
            await call.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        pass  # сообщение не изменилось


# 7. Языки (с уровнем)
@router.callback_query(Reg.languages, F.data.startswith("lang:"))
async def reg_languages(call: CallbackQuery, state: FSMContext):
    code = call.data.split(":", 1)[1]
    selected: dict = (await state.get_data()).get("lang_sel", {})

    if code == "__done":
        if not selected:
            await call.answer("Выбери хотя бы один язык", show_alert=True)
            return
        await call.answer()
        await state.update_data(languages=to_list(selected), interests=[])
        await state.set_state(Reg.interests)
        await _safe_edit(call, "🗣 Языки: " + ", ".join(T.LANGUAGES[c] for c in selected))
        await call.message.answer(INTERESTS_TEXT, reply_markup=kb.categories_kb([]))
        return

    if code not in T.LANGUAGES:
        await call.answer()
        return
    cycle = T.LEVEL_CYCLE
    level = cycle[(cycle.index(selected.get(code)) + 1) % len(cycle)]
    if level:
        selected[code] = level
    else:
        selected.pop(code, None)
    await state.update_data(lang_sel=selected)
    await call.answer(f"{T.LANGUAGES[code]}: {T.LEVELS[level]}" if level else f"{T.LANGUAGES[code]}: убран")
    await _safe_edit(call, markup=kb.languages_kb(selected))


# 8. Интересы (категории → варианты)
INTERESTS_TEXT = (f"Теперь интересы — по ним мы подбираем людей.\n"
                  f"Открой категорию и отметь, что тебе близко (до {config.MAX_INTERESTS}):")


@router.callback_query(Reg.interests, F.data.startswith("icat:"))
async def reg_interest_category(call: CallbackQuery, state: FSMContext):
    category = call.data.split(":", 1)[1]
    if category not in T.INTEREST_CATEGORIES:
        await call.answer()
        return
    selected = (await state.get_data()).get("interests", [])
    await state.update_data(int_cat=category)
    await call.answer()
    label = T.INTEREST_CATEGORIES[category][0]
    await _safe_edit(call, f"{label} — отметь всё, что подходит:", kb.category_items_kb(category, selected))


@router.callback_query(Reg.interests, F.data.startswith("int:"))
async def reg_interests(call: CallbackQuery, state: FSMContext):
    key = call.data.split(":", 1)[1]
    data = await state.get_data()
    selected: list = data.get("interests", [])

    if key == "__back":
        await call.answer()
        await _safe_edit(call, INTERESTS_TEXT, kb.categories_kb(selected))
        return

    if key == "__done":
        if not selected:
            await call.answer("Выбери хотя бы один интерес", show_alert=True)
            return
        await call.answer()
        await _safe_edit(call, "✨ Интересы: " + ", ".join(T.INTERESTS[k] for k in selected))
        await _ask_lifestyle(call.message, state, 0)
        return

    if key not in T.INTERESTS:
        await call.answer()
        return
    if key in selected:
        selected.remove(key)
    else:
        if len(selected) >= config.MAX_INTERESTS:
            await call.answer(f"Максимум {config.MAX_INTERESTS} интересов", show_alert=True)
            return
        selected.append(key)
    await state.update_data(interests=selected)
    await call.answer(f"Выбрано {len(selected)}/{config.MAX_INTERESTS}")
    await _safe_edit(call, markup=kb.category_items_kb(data.get("int_cat", "sport"), selected))


# 9. Образ жизни (несколько коротких вопросов)
LIFESTYLE_KEYS = list(T.LIFESTYLE)


async def _ask_lifestyle(message: Message, state: FSMContext, step: int, edit: Message | None = None):
    if step == 0:
        await state.update_data(ls_sel={})
    if step >= len(LIFESTYLE_KEYS):
        await state.set_state(Reg.about)
        if edit:
            await edit.edit_text("👍 Образ жизни заполнен")
        await message.answer(
            "Расскажи немного о себе (до 300 символов). Ссылки и юзернеймы писать нельзя.",
            reply_markup=kb.skip_kb(),
        )
        return
    await state.set_state(Reg.lifestyle)
    key = LIFESTYLE_KEYS[step]
    text = f"Немного об образе жизни ({step + 1}/{len(LIFESTYLE_KEYS)})\n\n{T.LIFESTYLE[key][0]}"
    if edit:
        await edit.edit_text(text, reply_markup=kb.lifestyle_kb(key))
    else:
        await message.answer(text, reply_markup=kb.lifestyle_kb(key))


@router.callback_query(Reg.lifestyle, F.data.startswith("ls:"))
async def reg_lifestyle(call: CallbackQuery, state: FSMContext):
    parts = call.data.split(":")
    if len(parts) != 3 or parts[1] not in T.LIFESTYLE:
        await call.answer()
        return
    _, key, value = parts
    if key not in T.LIFESTYLE:
        await call.answer()
        return
    selected: dict = (await state.get_data()).get("ls_sel", {})
    if value != "skip" and value in T.LIFESTYLE[key][1]:
        selected[key] = value
    await state.update_data(ls_sel=selected, lifestyle=to_list(selected))
    await call.answer()
    await _ask_lifestyle(call.message, state, LIFESTYLE_KEYS.index(key) + 1, edit=call.message)


# 10. О себе
@router.message(Reg.about, F.text)
async def reg_about(message: Message, state: FSMContext):
    if message.text == T.BTN_SKIP:
        about = None
    else:
        about = message.text.strip()
        if len(about) > 300:
            await message.answer(f"Слишком длинно ({len(about)}/300). Сократи, пожалуйста:")
            return
        if has_link(about):
            await message.answer("Ссылки и @юзернеймы в анкете запрещены. Напиши без них:")
            return
    await state.update_data(about=about)
    await state.set_state(Reg.prompt_q)
    await message.answer("Ок!", reply_markup=ReplyKeyboardRemove())
    await message.answer("Выбери вопрос, на который ответишь в анкете — так проще начать разговор:",
                         reply_markup=kb.prompts_kb())


# 11. Вопрос + ответ
@router.callback_query(Reg.prompt_q, F.data.startswith("pq:"))
async def reg_prompt_q(call: CallbackQuery, state: FSMContext):
    await call.answer()
    value = call.data.split(":", 1)[1]
    if value == "skip":
        await state.update_data(prompt_q=None, prompt_a=None)
        await _safe_edit(call, "Вопрос пропущен")
        await _ask_socials(call.message, state)
        return
    if not value.isdecimal() or not 0 <= int(value) < len(T.PROMPTS):
        return
    question = T.PROMPTS[int(value)]
    await state.update_data(prompt_q=question)
    await state.set_state(Reg.prompt_a)
    await _safe_edit(call, f"<b>{question}</b>\n\nНапиши ответ (до 150 символов):")


@router.message(Reg.prompt_a, F.text)
async def reg_prompt_a(message: Message, state: FSMContext):
    answer = message.text.strip()
    if len(answer) > 150:
        await message.answer(f"Слишком длинно ({len(answer)}/150). Сократи:")
        return
    if has_link(answer):
        await message.answer("Без ссылок и @юзернеймов, пожалуйста:")
        return
    await state.update_data(prompt_a=answer)
    await _ask_socials(message, state, first=True)


# 12. Соцсети (меню с галочками)
async def _ask_socials(message: Message, state: FSMContext, first: bool = False, saved: str | None = None):
    await state.set_state(Reg.socials)
    data = await state.get_data()
    selected: dict = data.get("soc_sel", {})
    if first or "soc_sel" not in data:
        selected = {}
        await state.update_data(soc_sel={}, socials=[])
    text = (f"✅ {saved} сохранён. Добавить ещё соцсеть?" if saved else
            "Хочешь оставить ник в соцсетях? Выбери соцсеть — только ник, без ссылки.")
    await message.answer(text, reply_markup=kb.socials_kb(selected))


@router.callback_query(Reg.socials, F.data.startswith("soc:"))
async def reg_social_pick(call: CallbackQuery, state: FSMContext):
    net = call.data.split(":", 1)[1]
    selected: dict = (await state.get_data()).get("soc_sel", {})
    await call.answer()

    if net == "__done":
        await _safe_edit(call, "📱 Соцсети: " + (", ".join(T.SOCIALS[k][0] for k in selected) or "не указаны"))
        await state.update_data(socials=to_list(selected), photos=[])
        await state.set_state(Reg.photos)
        await call.message.answer(f"И последнее — отправь от 1 до {config.MAX_PHOTOS} фото 📸",
                                  reply_markup=ReplyKeyboardRemove())
        return

    if net not in T.SOCIALS:
        return
    name, _, example = T.SOCIALS[net]
    await state.update_data(soc_net=net)
    await state.set_state(Reg.social_nick)
    rows = [[T.BTN_CANCEL]] + ([[BTN_REMOVE]] if net in selected else [])
    await _safe_edit(call, f"📱 {name}")
    await call.message.answer(f"Напиши свой ник в <b>{name}</b> (без ссылки). Например: <code>{example}</code>",
                              reply_markup=kb.reply(rows))


BTN_REMOVE = "🗑 Убрать эту соцсеть"


@router.message(Reg.social_nick, F.text)
async def reg_social_nick(message: Message, state: FSMContext):
    data = await state.get_data()
    net = data.get("soc_net")
    selected: dict = data.get("soc_sel", {})
    name, pattern, _ = T.SOCIALS[net]

    if message.text == T.BTN_CANCEL:
        await message.answer("Ок", reply_markup=ReplyKeyboardRemove())
        await _ask_socials(message, state)
        return
    if message.text == BTN_REMOVE:
        selected.pop(net, None)
        await state.update_data(soc_sel=selected)
        await message.answer(f"{name} убран", reply_markup=ReplyKeyboardRemove())
        await _ask_socials(message, state)
        return

    nick = clean_nick(message.text, pattern)
    if not nick:
        await message.answer(f"Это не похоже на ник в {name} 🤔 Только латинские буквы, цифры, "
                             "точка и _, без ссылок. Попробуй ещё раз или нажми «Отмена».")
        return
    selected[net] = nick
    await state.update_data(soc_sel=selected)
    await message.answer("👌", reply_markup=ReplyKeyboardRemove())
    await _ask_socials(message, state, saved=name)


# 13. Фото
async def collect_photo(message: Message, state: FSMContext) -> list[str] | None:
    """Добавляет фото в список. Возвращает список, если набрали максимум."""
    async with _photo_locks[message.from_user.id]:
        data = await state.get_data()
        photos: list = data.get("photos", [])
        if len(photos) >= config.MAX_PHOTOS:
            return None
        photos.append(message.photo[-1].file_id)
        await state.update_data(photos=photos)
        if len(photos) >= config.MAX_PHOTOS:
            return photos
        await message.answer(
            f"Фото добавлено ({len(photos)}/{config.MAX_PHOTOS}). Отправь ещё или нажми «Готово».",
            reply_markup=kb.reply([[T.BTN_DONE]]),
        )
        return None


@router.message(Reg.photos, F.photo)
async def reg_photo(message: Message, state: FSMContext, bot: Bot):
    if await collect_photo(message, state):
        await show_preview(message, state, bot)


@router.message(Reg.photos, F.text == T.BTN_DONE)
async def reg_photos_done(message: Message, state: FSMContext, bot: Bot):
    if not (await state.get_data()).get("photos"):
        await message.answer("Нужно хотя бы одно фото 📸")
        return
    await show_preview(message, state, bot)


# 14. Проверка анкеты
async def show_preview(message: Message, state: FSMContext, bot: Bot):
    await state.set_state(Reg.confirm)
    data = await state.get_data()
    preview = {**data, "id": message.from_user.id}
    await message.answer("Вот так выглядит твоя анкета:", reply_markup=ReplyKeyboardRemove())
    await send_profile(bot, message.chat.id, preview)
    await message.answer("Всё верно?", reply_markup=kb.reply([[T.BTN_CONFIRM], [T.BTN_RESTART]]))


@router.message(Reg.confirm, F.text == T.BTN_CONFIRM)
async def reg_confirm(message: Message, state: FSMContext):
    data = await state.get_data()
    await db.save_profile(message.from_user.id, message.from_user.username, data)
    await state.clear()
    await message.answer("🎉 Анкета готова! Жми «Смотреть анкеты».", reply_markup=kb.main_menu())


@router.message(Reg.confirm, F.text == T.BTN_RESTART)
async def reg_restart(message: Message, state: FSMContext):
    await start_registration(message, state)


# Любой другой ввод во время регистрации
@router.message(Reg.confirm, F.photo)
async def reg_extra_photo(message: Message):
    pass  # лишние фото из альбома после того, как набрали максимум


@router.message(Reg.city)
async def reg_city_wrong(message: Message):
    await message.answer("Напиши название города текстом или отправь геолокацию 📍")


@router.message(Reg.photos)
async def reg_photos_wrong(message: Message):
    await message.answer("Отправь фото (именно как фото, не файлом) 📸")


@router.message(StateFilter(Reg.languages, Reg.interests, Reg.lifestyle, Reg.prompt_q, Reg.socials))
async def reg_use_buttons_inline(message: Message):
    await message.answer("Выбери вариант на кнопках под сообщением выше 👆")


@router.message(StateFilter(Reg.gender, Reg.looking_for, Reg.goal, Reg.confirm))
async def reg_use_buttons(message: Message):
    await message.answer("Выбери вариант на кнопках внизу 👇")


@router.message(StateFilter(Reg.name, Reg.age, Reg.about, Reg.prompt_a, Reg.social_nick))
async def reg_need_text(message: Message):
    await message.answer("Напиши ответ текстом ✍️")
