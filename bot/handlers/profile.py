"""Моя анкета, мэтчи, настройки, удаление."""
import asyncio
from collections import defaultdict

from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove

from .. import config
from .. import keyboards as kb
from .. import texts as T
from ..db import db
from ..middleware import HasProfile
from ..sender import send_profile
from ..states import Edit
from ..utils import contact_link, has_link
from .registration import start_registration

router = Router()
router.callback_query.filter(HasProfile())
_photo_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)


@router.message(StateFilter(None), F.text == T.BTN_MY)
async def my_profile(message: Message, bot: Bot, user):
    if user is None:
        await message.answer("У тебя ещё нет анкеты — нажми /start")
        return
    status = "" if user["is_active"] else "\n\n⏸ <i>Анкета на паузе — её никто не видит.</i>"
    await send_profile(bot, message.chat.id, user, header="Твоя анкета:")
    await message.answer("Что хочешь изменить?" + status, reply_markup=kb.my_profile_kb())


@router.callback_query(F.data == "prof:refill")
async def prof_refill(call: CallbackQuery, state: FSMContext):
    await call.answer()
    await start_registration(call.message, state)


# --- Изменить фото ---
@router.callback_query(F.data == "prof:photos")
async def prof_photos(call: CallbackQuery, state: FSMContext):
    await call.answer()
    await state.set_state(Edit.photos)
    await state.update_data(photos=[])
    await call.message.answer(f"Отправь новые фото (от 1 до {config.MAX_PHOTOS}). Старые заменятся.",
                              reply_markup=kb.cancel_kb())


async def _save_photos(message: Message, state: FSMContext, photos: list[str]):
    await db.update_field(message.from_user.id, "photos", photos)
    await state.clear()
    await message.answer("🖼 Фото обновлены!", reply_markup=kb.main_menu())


@router.message(Edit.photos, F.photo)
async def edit_photo(message: Message, state: FSMContext):
    async with _photo_locks[message.from_user.id]:
        data = await state.get_data()
        if await state.get_state() != Edit.photos.state:
            return  # уже сохранили (лишнее фото из альбома)
        photos = data.get("photos", []) + [message.photo[-1].file_id]
        if len(photos) >= config.MAX_PHOTOS:
            await _save_photos(message, state, photos[:config.MAX_PHOTOS])
            return
        await state.update_data(photos=photos)
        await message.answer(f"Фото добавлено ({len(photos)}/{config.MAX_PHOTOS}). Ещё или «Готово»?",
                             reply_markup=kb.reply([[T.BTN_DONE], [T.BTN_CANCEL]]))


@router.message(Edit.photos, F.text == T.BTN_DONE)
async def edit_photos_done(message: Message, state: FSMContext):
    photos = (await state.get_data()).get("photos", [])
    if not photos:
        await message.answer("Отправь хотя бы одно фото 📸")
        return
    await _save_photos(message, state, photos)


# --- Изменить «О себе» ---
@router.callback_query(F.data == "prof:about")
async def prof_about(call: CallbackQuery, state: FSMContext):
    await call.answer()
    await state.set_state(Edit.about)
    await call.message.answer("Напиши новый текст «О себе» (до 300 символов) "
                              "или нажми «Пропустить», чтобы убрать его:",
                              reply_markup=kb.reply([[T.BTN_SKIP], [T.BTN_CANCEL]]))


@router.message(Edit.about, F.text, ~F.text.in_({T.BTN_CANCEL}))
async def edit_about(message: Message, state: FSMContext):
    about = None if message.text == T.BTN_SKIP else message.text.strip()
    if about and len(about) > 300:
        await message.answer(f"Слишком длинно ({len(about)}/300). Сократи:")
        return
    if about and has_link(about):
        await message.answer("Ссылки и @юзернеймы запрещены. Напиши без них:")
        return
    await db.update_field(message.from_user.id, "about", about)
    await state.clear()
    await message.answer("📝 Сохранено!", reply_markup=kb.main_menu())


@router.message(StateFilter(Edit.photos, Edit.about), F.text == T.BTN_CANCEL)
async def edit_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Отменено", reply_markup=kb.main_menu())


@router.message(StateFilter(Edit.photos, Edit.about))
async def edit_wrong(message: Message):
    await message.answer("Не понял 🙂 Отправь то, что просили, или нажми «Отмена».")


# --- Мэтчи ---
@router.message(StateFilter(None), F.text == T.BTN_MATCHES)
async def matches(message: Message, user):
    if user is None:
        await message.answer("Сначала создай анкету — нажми /start")
        return
    rows = await db.matches(user["id"])
    if not rows:
        await message.answer("Пока взаимных симпатий нет. Лайкай анкеты — и они появятся 💘")
        return
    lines = ["💘 <b>Твои взаимные симпатии:</b>", ""]
    for i, m in enumerate(rows, 1):
        lines.append(f"{i}. {contact_link(m).splitlines()[0]}, {m['age']}, {m['city']}")
    await message.answer("\n".join(lines), disable_web_page_preview=True)


# --- Настройки ---
@router.message(StateFilter(None), F.text == T.BTN_SETTINGS)
async def settings(message: Message, user):
    if user is None:
        await message.answer("Сначала создай анкету — нажми /start")
        return
    await message.answer("⚙️ Настройки", reply_markup=kb.settings_kb(user))


@router.callback_query(F.data == "set:radius")
async def set_radius(call: CallbackQuery):
    await call.answer()
    await call.message.edit_text("В каком радиусе искать людей?", reply_markup=kb.radius_kb())


@router.callback_query(F.data.startswith("rad:"))
async def radius_chosen(call: CallbackQuery):
    value = call.data.split(":")[1]
    km = int(value) if value.isdecimal() else -1
    if km not in T.RADIUS_OPTIONS:
        await call.answer()
        return
    await db.update_field(call.from_user.id, "radius_km", km)
    user = await db.get_user(call.from_user.id)
    await call.answer(f"Радиус: {T.RADIUS_OPTIONS[km]}")
    await call.message.edit_text("⚙️ Настройки", reply_markup=kb.settings_kb(user))


@router.callback_query(F.data.in_({"set:pause", "set:resume"}))
async def set_pause(call: CallbackQuery):
    active = call.data == "set:resume"
    await db.update_field(call.from_user.id, "is_active", active)
    user = await db.get_user(call.from_user.id)
    await call.answer("Анкета снова видна 👀" if active else "Анкета скрыта ⏸")
    await call.message.edit_text("⚙️ Настройки", reply_markup=kb.settings_kb(user))


@router.callback_query(F.data == "set:delete")
async def set_delete(call: CallbackQuery):
    await call.answer()
    await call.message.edit_text("Удалить анкету, лайки и мэтчи <b>навсегда</b>? Это нельзя отменить.",
                                 reply_markup=kb.delete_confirm_kb())


@router.callback_query(F.data.startswith("del:"))
async def delete_confirm(call: CallbackQuery):
    await call.answer()
    if call.data == "del:yes":
        await db.delete_user(call.from_user.id)
        await call.message.edit_text("Анкета и все данные удалены. Если захочешь вернуться — /start 👋")
        await call.message.answer("До встречи!", reply_markup=ReplyKeyboardRemove())
    else:
        await call.message.edit_text("Ок, анкета остаётся 🙂")
