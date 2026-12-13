"""Точка входа: python -m bot

Два режима:
- polling — на своём компьютере (по умолчанию): бот сам спрашивает Telegram о новых сообщениях;
- webhook — на сервере (Render): Telegram сам присылает сообщения по адресу сервера.
  Включается автоматически, если задан WEBHOOK_URL (на Render он подставляется сам).
"""
import asyncio
import hashlib
import hmac
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, ErrorEvent

from . import config
from .db import db
from .handlers import get_routers
from .middleware import UserMiddleware
from .reminders import reminders_loop, send_reminders
from .throttling import ThrottlingMiddleware

log = logging.getLogger("bot")


def build() -> tuple[Bot, Dispatcher]:
    bot = Bot(config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    throttle = ThrottlingMiddleware()
    dp.message.outer_middleware(throttle)
    dp.callback_query.outer_middleware(throttle)
    dp.message.outer_middleware(UserMiddleware())
    dp.callback_query.outer_middleware(UserMiddleware())
    dp.include_routers(*get_routers())
    dp.errors.register(on_error)
    return bot, dp


async def on_error(event: ErrorEvent) -> bool:
    """Любая ошибка: пишем подробности в лог, а человеку — простое сообщение без технических деталей."""
    log.exception("Ошибка при обработке update %s", event.update.update_id, exc_info=event.exception)
    update = event.update
    try:
        if update.callback_query:
            await update.callback_query.answer("Что-то пошло не так 😔 Нажми /start", show_alert=True)
        elif update.message:
            await update.message.answer("Что-то пошло не так 😔 Попробуй ещё раз или нажми /start")
    except Exception:
        pass
    return True


async def run_polling(bot: Bot, dp: Dispatcher) -> None:
    await bot.delete_webhook(drop_pending_updates=False)
    log.info("Бот запущен (polling)")
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


async def run_webhook(bot: Bot, dp: Dispatcher) -> None:
    from aiohttp import web
    from aiogram.webhook.aiohttp_server import SimpleRequestHandler

    # Секрет, чтобы сообщения на /webhook мог присылать только Telegram
    secret = hashlib.sha256(f"webhook:{config.BOT_TOKEN}".encode()).hexdigest()[:32]

    async def health(_request):
        return web.Response(text="ok")

    async def cron_remind(request):
        # Дёргается внешним планировщиком (cron-job.org): будит сервер и рассылает напоминания
        key = request.query.get("key", "")
        if not config.CRON_SECRET or not hmac.compare_digest(key, config.CRON_SECRET):
            return web.Response(status=403, text="forbidden")
        await send_reminders(bot)
        await db.cleanup_old_dislikes()
        return web.Response(text="ok")

    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/cron/remind", cron_remind)
    SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=secret).register(app, path="/webhook")

    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", config.PORT).start()

    url = config.WEBHOOK_URL.rstrip("/") + "/webhook"
    await bot.set_webhook(url, secret_token=secret, allowed_updates=dp.resolve_used_update_types())
    log.info("Бот запущен (webhook): %s, порт %s", url, config.PORT)
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    await db.connect(config.DATABASE_URL)
    log.info("База данных подключена")

    bot, dp = build()
    await bot.set_my_commands([
        BotCommand(command="start", description="Главное меню"),
        BotCommand(command="help", description="Как это работает"),
        BotCommand(command="privacy", description="Конфиденциальность"),
        BotCommand(command="delete", description="Удалить анкету"),
    ])

    reminders = asyncio.create_task(reminders_loop(bot))
    try:
        if config.WEBHOOK_URL:
            await run_webhook(bot, dp)
        else:
            await run_polling(bot, dp)
    finally:
        reminders.cancel()
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
