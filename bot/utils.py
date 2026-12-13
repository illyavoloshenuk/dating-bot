"""Вспомогательные функции: проверка текста, поиск города, текст анкеты."""
import math
import re
from html import escape
from urllib.parse import quote

from .cities import CITIES
from .texts import ABOUT_ME, ABOUT_ME_LABELS, GREETING, GOALS, INTERESTS, LANGUAGES, LEVELS, LIFESTYLE, SOCIALS

# Ссылки, домены и @юзернеймы запрещены в тексте анкеты (защита от спама и фишинга)
LINK_RE = re.compile(
    r"(https?://|www\.|tg://|t\.me/|telegram\.(me|dog)/|@\w{4,}"
    r"|\b[\w-]+\s?\.\s?(com|ru|de|net|org|io|me|ly|ua|app|xyz|site|link|info|online"
    r"|shop|top|cc|biz|gg|to|su|eu|co|live|pro|club|fun|icu|vip|win|bet|casino|store"
    r"|space|website|page|dev|in|pl|fr|it|es|nl|uk|us|tk|ml|ga|cf|gq|cn|by|kz|click|lol|one)\b)",
    re.IGNORECASE,
)


# Имя: только буквы любого языка; между словами можно пробел, дефис или апостроф (Анна-Мария, Мар'яна)
NAME_RE = re.compile(r"[^\W\d_]+(?:[ '’-][^\W\d_]+)*")


def valid_name(text: str) -> bool:
    return 2 <= len(text) <= 30 and bool(NAME_RE.fullmatch(text))


def has_link(text: str) -> bool:
    return bool(LINK_RE.search(text))


def clean_nick(text: str, pattern: str) -> str | None:
    """Ник в соцсети: только разрешённые символы, никаких ссылок."""
    nick = text.strip().lstrip("@")
    if not re.fullmatch(pattern, nick):
        return None
    if nick.lower().startswith("www") or has_link(nick):
        return None
    return nick


def to_dict(items) -> dict[str, str | None]:
    """['de:mid', 'uk:native'] → {'de': 'mid', 'uk': 'native'}"""
    result = {}
    for item in items or []:
        key, _, value = item.partition(":")
        result[key] = value or None
    return result


def to_list(d: dict) -> list[str]:
    return [f"{k}:{v}" for k, v in d.items() if v]


# --- Города ---
def _norm(s: str) -> str:
    s = s.lower().strip()
    for a, b in (("ä", "a"), ("ö", "o"), ("ü", "u"), ("ae", "a"), ("oe", "o"),
                 ("ue", "u"), ("ß", "ss"), ("ё", "е")):
        s = s.replace(a, b)
    return re.sub(r"[^a-zа-я]", "", s)


_CITY_INDEX: dict[str, tuple] = {}
for _c in CITIES:
    _name, _lat, _lon, _ru = _c
    for key in [_name, _name.split()[0].split("(")[0], *_ru]:
        _CITY_INDEX.setdefault(_norm(key), _c)


def find_city(text: str) -> tuple[str, float, float] | None:
    c = _CITY_INDEX.get(_norm(text))
    return (c[0], c[1], c[2]) if c else None


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest_city(lat: float, lon: float) -> str:
    return min(CITIES, key=lambda c: haversine(lat, lon, c[1], c[2]))[0]


# --- Текст анкеты ---
def _languages_lines(items) -> list[str]:
    by_level: dict[str | None, list[str]] = {}
    for code, level in to_dict(items).items():
        name = LANGUAGES.get(code, code).lower()
        by_level.setdefault(level if level in LEVELS else None, []).append(name)
    lines = []
    for level in [*LEVELS, None]:
        if level in by_level:
            names = _cap(", ".join(by_level[level]))
            lines.append(f"{names} — {LEVELS[level]}" if level else names)
    return lines


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _section(title: str, lines: list[str]) -> str:
    """Блок с заголовком-разделителем, чтобы анкету было легко читать глазами."""
    return f"⚜️⚜️⚜️ <b>{title}</b> ⚜️⚜️⚜️\n\n" + "\n".join(lines)


def profile_caption(t, viewer=None, header: str | None = None) -> str:
    """t и viewer — запись из базы или dict с теми же полями.
    Сверху — главное. Подробности — в сворачиваемом блоке (нажал — развернулось)."""
    blocks = []
    if header:
        blocks.append(header)

    city = escape(t["city"])
    other = viewer is not None and viewer["id"] != t.get("id")
    if other:
        d = haversine(viewer["lat"], viewer["lon"], t["lat"], t["lon"])
        city += ", меньше 1 км" if d < 1 else f", {round(d)} км"
    blocks.append(f"<b>{escape(t['name'])}, {t['age']}</b>\n📍 {city}\n{GOALS.get(t['goal'], '')}")

    if t.get("about"):
        blocks.append(escape(t["about"]))
    if t.get("prompt_q") and t.get("prompt_a"):
        blocks.append(f"<b>{escape(t['prompt_q'])}</b>\n{escape(t['prompt_a'])}")
    if other:
        common = [INTERESTS[x] for x in t["interests"] if x in INTERESTS and x in viewer["interests"]]
        if common:
            blocks.append("🔥 <b>Общее:</b> " + ", ".join(common))

    # --- Подробности (сворачиваются) ---
    details = []
    interests = [INTERESTS[x] for x in t["interests"] if x in INTERESTS]
    if interests:
        details.append(_section("Интересы", [", ".join(interests)]))

    langs = _languages_lines(t["languages"])
    if langs:
        details.append(_section("Языки", langs))

    chosen = to_dict(t.get("lifestyle"))
    about_me = []
    if t.get("height"):
        about_me.append(f"📏 {t['height']} см")
    for key, (_, options) in ABOUT_ME.items():
        value = chosen.get(key)
        if value in options:
            label = ABOUT_ME_LABELS.get(key, "")
            about_me.append(f"{label} {options[value][1]}".strip())
    if about_me:
        details.append(_section("Обо мне", about_me))

    life = [options[chosen[key]][1] for key, (_, options) in LIFESTYLE.items() if chosen.get(key) in options]
    if life:
        details.append(_section("Образ жизни", life))

    socials = [f"{SOCIALS[k][0]}: <code>{escape(v)}</code>"
               for k, v in to_dict(t.get("socials")).items() if k in SOCIALS and v]
    if socials:
        details.append(_section("Соцсети", socials))

    if details:
        blocks.append("<blockquote expandable>" + "\n\n".join(details) + "</blockquote>")

    return "\n\n".join(blocks)


def write_url(u) -> str | None:
    """Ссылка на чат, где в поле ввода уже написано приветствие (только если есть username)."""
    if not u.get("username"):
        return None
    return f"https://t.me/{u['username']}?text={quote(GREETING)}"


def contact_link(u) -> str:
    """Ссылка, по которой можно написать человеку."""
    name = escape(u["name"])
    if u.get("username"):
        return f'<a href="{write_url(u)}">{name}</a> (@{escape(u["username"])})'
    return (f'<a href="tg://user?id={u["id"]}">{name}</a>\n'
            "<i>Если ссылка не открывается — у человека закрытый профиль, "
            "он(а) тоже получил(а) твою ссылку и может написать первым.</i>")
