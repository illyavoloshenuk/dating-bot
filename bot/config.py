"""Настройки бота. Всё берётся из файла .env (переменные окружения)."""
import os


def _int_list(value: str) -> set[int]:
    return {int(x) for x in value.replace(" ", "").split(",") if x}


BOT_TOKEN = os.environ["BOT_TOKEN"]
DATABASE_URL = os.environ["DATABASE_URL"]

# Telegram ID админов через запятую (узнать свой ID: бот @userinfobot)
ADMIN_IDS = _int_list(os.getenv("ADMIN_IDS", ""))

# Сколько жалоб от разных людей нужно, чтобы анкета скрылась до проверки
REPORTS_TO_HIDE = int(os.getenv("REPORTS_TO_HIDE", "3"))

# Анкеты, которые не заходили столько дней, не показываются в ленте
INACTIVE_DAYS = int(os.getenv("INACTIVE_DAYS", "14"))

# Через сколько дней дизлайкнутые анкеты снова могут попасться в ленте
DISLIKE_RECYCLE_DAYS = int(os.getenv("DISLIKE_RECYCLE_DAYS", "14"))

# Через сколько дней старые дизлайки удаляются из базы совсем (чтобы база не разрасталась)
DISLIKE_KEEP_DAYS = int(os.getenv("DISLIKE_KEEP_DAYS", "60"))

# Разница в возрасте (в обе стороны), в пределах которой показываются анкеты
AGE_SPREAD = int(os.getenv("AGE_SPREAD", "5"))

# --- Сервер (Render) ---
# Если задан адрес — бот работает через webhook. На Render RENDER_EXTERNAL_URL подставляется сам.
WEBHOOK_URL = os.getenv("WEBHOOK_URL") or os.getenv("RENDER_EXTERNAL_URL") or ""
PORT = int(os.getenv("PORT", "8080"))
# Секретный ключ для адреса /cron/remind (придумай любой, например длинное слово с цифрами)
CRON_SECRET = os.getenv("CRON_SECRET", "")

# Лимит лайков в день — защита от спам-ботов (живой человек столько не ставит)
LIKES_PER_DAY = int(os.getenv("LIKES_PER_DAY", "150"))

MAX_PHOTOS = 3
MAX_INTERESTS = 10
