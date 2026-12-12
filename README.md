# Бот знакомств для украинцев в Германии

Telegram-бот в стиле Давинчика, но с подбором по интересам, цели знакомства и языкам.

**Что умеет:**
- анкета: имя, возраст, пол, кого ищет, цель знакомства, город (или геолокация), языки, интересы, «о себе», вопрос с ответом, ники Instagram/TikTok (только ник, ссылки запрещены), до 3 фото
- лента: сначала люди с общими интересами и языками рядом; анкеты, которые не заходили 14 дней, скрыты
- ❤️ лайк, 💌 лайк с сообщением, 👎 дальше, ⏪ вернуться к пропущенной анкете
- взаимный лайк → обоим приходят ссылки друг на друга
- ⚠️ жалобы: после 3 жалоб анкета скрывается и приходит админу на проверку
- настройки: радиус поиска, пауза, полное удаление анкеты (/delete)
- админ: /stats

Стек: Python 3.12, aiogram 3, PostgreSQL, Docker.

---

## Часть 1. Запуск на своём компьютере

### 1. Создай бота в Telegram
1. Найди **@BotFather**, напиши `/newbot`.
2. Придумай имя и username (в конце обязательно `bot`).
3. Скопируй **токен** — длинная строка вида `123456789:AAH...`. Никому его не показывай.

### 2. Установи Docker (CachyOS / Arch)
```bash
sudo pacman -S docker docker-compose
sudo systemctl enable --now docker
sudo usermod -aG docker $USER   # чтобы не писать sudo перед docker
```
После последней команды **выйди из системы и зайди снова** (или перезагрузи комп).

### 3. Настрой бота
В папке с проектом:
```bash
cp .env.example .env
nano .env
```
- `BOT_TOKEN` — вставь токен от BotFather
- `ADMIN_IDS` — твой Telegram ID (узнать: напиши боту **@userinfobot**)
- `POSTGRES_PASSWORD` — придумай любой пароль

Сохранить в nano: `Ctrl+O`, `Enter`, выйти: `Ctrl+X`.

### 4. Запусти
```bash
docker compose up -d --build
```
Первый раз займёт пару минут (скачивается Python и база). Открой своего бота в Telegram и нажми **Start**.

### Полезные команды
| Что сделать | Команда |
|---|---|
| Посмотреть логи (ошибки) | `docker compose logs -f bot` |
| Остановить | `docker compose down` |
| Запустить снова | `docker compose up -d` |
| Перезапустить после изменений в коде | `docker compose up -d --build` |
| Удалить бота вместе с базой (все анкеты!) | `docker compose down -v` |

Бот работает, пока включён компьютер. После перезагрузки Docker сам запустит его снова.

> 💡 Для теста нужны минимум 2 анкеты. Попроси друга создать анкету, или создай вторую со второго аккаунта Telegram. Для проверки ставьте одинаковую цель знакомства и подходящий пол.

---

## Часть 2. Залить на GitHub

```bash
git init
git add .
git commit -m "Бот знакомств: первая версия"
git branch -M main
git remote add origin https://github.com/ТВОЙ_НИК/dating-bot.git
git push -u origin main
```
Перед этим создай пустой репозиторий `dating-bot` на github.com.

Файл `.env` с токеном **не попадёт** на GitHub — он в `.gitignore`. Так и должно быть.

---

## Часть 3. Сервер + автодеплой (потом, когда купишь сервер)

Схема: `git push` → GitHub сам заходит на сервер → обновляет бота.

### На сервере (Ubuntu), один раз
```bash
curl -fsSL https://get.docker.com | sh
git clone https://github.com/ТВОЙ_НИК/dating-bot.git ~/dating-bot
cd ~/dating-bot
cp .env.example .env && nano .env      # вставь токен и пароль
docker compose up -d --build
```
Если репозиторий приватный, для `git clone` понадобится deploy key или токен GitHub. Проще всего сделать репозиторий публичным — секретов в нём нет.

> ⚠️ Не запускай бота одновременно на компе и на сервере с одним токеном — Telegram будет выдавать ошибку `Conflict`. Сначала `docker compose down` на компе.

### Ключ для GitHub (на сервере)
```bash
ssh-keygen -t ed25519 -f ~/.ssh/github_deploy -N ""
cat ~/.ssh/github_deploy.pub >> ~/.ssh/authorized_keys
cat ~/.ssh/github_deploy          # это приватный ключ — скопируй весь текст
```

### В репозитории на GitHub
**Settings → Secrets and variables → Actions**:
- вкладка **Secrets** → New repository secret:
  - `SERVER_HOST` — IP сервера
  - `SERVER_USER` — имя пользователя (обычно `root`)
  - `SSH_KEY` — приватный ключ из команды выше (весь текст, вместе с `-----BEGIN...` и `-----END...`)
- вкладка **Variables** → New repository variable:
  - `DEPLOY_ENABLED` = `true`

Готово. Теперь после каждого `git push` бот на сервере обновится сам примерно за минуту. Ход деплоя видно на вкладке **Actions** в репозитории.

---

## Где что лежит
```
bot/
  __main__.py      запуск бота
  config.py        настройки из .env
  texts.py         все тексты, интересы, цели, языки, вопросы — меняй здесь
  cities.py        города Германии с координатами
  db.py            запросы к базе (подбор анкет — функция next_candidate)
  schema.sql       таблицы базы
  handlers/
    registration.py  создание анкеты
    feed.py          лента, лайки, «Назад», жалобы
    profile.py       моя анкета, мэтчи, настройки
    admin.py         /stats и проверка жалоб
    common.py        /start, /help, /privacy, /delete
```
