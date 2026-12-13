"""Команды /start, /help, /privacy, /delete и ответ на непонятные сообщения."""
from html import escape

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from .. import keyboards as kb
from .. import texts as T

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, user):
    await state.clear()
    if user is not None:
        await message.answer(f"С возвращением, {escape(user['name'])}! 👋", reply_markup=kb.main_menu())
        return
    start_btn = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Мне есть 18, создать анкету", callback_data="reg:start")
    ]])
    await message.answer(T.WELCOME, reply_markup=start_btn)


@router.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(T.HELP)


@router.message(Command("privacy"))
async def cmd_privacy(message: Message):
    await message.answer(T.PRIVACY)


@router.message(Command("delete"))
async def cmd_delete(message: Message, state: FSMContext, user):
    await state.clear()
    if user is None:
        await message.answer("У тебя нет анкеты — удалять нечего.")
        return
    await message.answer("Удалить анкету, лайки и мэтчи <b>навсегда</b>? Это нельзя отменить.",
                         reply_markup=kb.delete_confirm_kb())


# Этот роутер подключается последним — сюда попадает всё, что не подошло другим
fallback_router = Router()


@fallback_router.callback_query()
async def stale_button(call: CallbackQuery):
    await call.answer("Эта кнопка устарела. Нажми /start", show_alert=True)


@fallback_router.message(F.text)
async def unknown(message: Message, user):
    if user is None:
        await message.answer("Чтобы начать, нажми /start")
    else:
        await message.answer("Не понял 🙂 Используй кнопки меню.", reply_markup=kb.main_menu())


@fallback_router.message()
async def unknown_other(message: Message):
    await message.answer("Используй кнопки меню 🙂 Если что-то сломалось — нажми /start")
