from aiogram import Router

from . import admin, common, feed, more, profile, registration


def get_routers() -> list[Router]:
    # Порядок важен: команды → регистрация → админка → лента → профиль → детали анкеты → «не понял»
    return [
        common.router,
        registration.router,
        admin.router,
        feed.router,
        profile.router,
        more.router,
        common.fallback_router,
    ]
