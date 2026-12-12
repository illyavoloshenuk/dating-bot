from aiogram import Router

from . import admin, common, feed, profile, registration


def get_routers() -> list[Router]:
    # Порядок важен: команды → регистрация → админка → лента → профиль → «не понял»
    return [
        common.router,
        registration.router,
        admin.router,
        feed.router,
        profile.router,
        common.fallback_router,
    ]
