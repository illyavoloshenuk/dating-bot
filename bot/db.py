"""Работа с базой данных PostgreSQL."""
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import asyncpg

from . import config

# Расстояние в км между анкетой c и пользователем me (формула гаверсинуса)
DIST_SQL = """
6371 * 2 * asin(sqrt(
    power(sin(radians(c.lat - me.lat) / 2), 2)
    + cos(radians(me.lat)) * cos(radians(c.lat))
    * power(sin(radians(c.lon - me.lon) / 2), 2)
))"""

VISIBLE_SQL = "c.is_active AND NOT c.is_banned AND NOT c.under_review"


def _clean_dsn(dsn: str) -> str:
    parts = urlsplit(dsn)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k != "channel_binding"]
    return urlunsplit(parts._replace(query=urlencode(query)))


class Database:
    pool: asyncpg.Pool

    async def connect(self, dsn: str) -> None:
        # Neon даёт адрес с channel_binding, который asyncpg не понимает — убираем его.
        # statement_cache_size=0 — чтобы работало и через пулер соединений (pgbouncer).
        dsn = _clean_dsn(dsn)
        self.pool = await asyncpg.create_pool(dsn, min_size=1, max_size=5, statement_cache_size=0)
        schema = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
        async with self.pool.acquire() as conn:
            await conn.execute(schema)

    async def close(self) -> None:
        await self.pool.close()

    # --- Пользователи ---
    async def get_user(self, user_id: int):
        return await self.pool.fetchrow("SELECT * FROM users WHERE id = $1", user_id)

    async def touch(self, user_id: int, username: str | None):
        """Отмечаем, что человек был онлайн, и возвращаем его анкету (или None)."""
        return await self.pool.fetchrow(
            "UPDATE users SET last_active = now(), username = $2 WHERE id = $1 RETURNING *",
            user_id, username,
        )

    async def save_profile(self, user_id: int, username: str | None, d: dict) -> None:
        await self.pool.execute(
            """
            INSERT INTO users (id, username, name, age, gender, looking_for, goal, city,
                               lat, lon, languages, interests, about, prompt_q, prompt_a,
                               lifestyle, socials, photos)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18)
            ON CONFLICT (id) DO UPDATE SET
                username = EXCLUDED.username, name = EXCLUDED.name, age = EXCLUDED.age,
                gender = EXCLUDED.gender, looking_for = EXCLUDED.looking_for,
                goal = EXCLUDED.goal, city = EXCLUDED.city, lat = EXCLUDED.lat,
                lon = EXCLUDED.lon, languages = EXCLUDED.languages,
                interests = EXCLUDED.interests, about = EXCLUDED.about,
                prompt_q = EXCLUDED.prompt_q, prompt_a = EXCLUDED.prompt_a,
                lifestyle = EXCLUDED.lifestyle, socials = EXCLUDED.socials,
                photos = EXCLUDED.photos, is_active = TRUE, last_active = now()
            """,
            user_id, username, d["name"], d["age"], d["gender"], d["looking_for"],
            d["goal"], d["city"], d["lat"], d["lon"], d["languages"], d["interests"],
            d.get("about"), d.get("prompt_q"), d.get("prompt_a"),
            d.get("lifestyle", []), d.get("socials", []), d["photos"],
        )

    async def update_field(self, user_id: int, field: str, value) -> None:
        allowed = {"photos", "about", "radius_km", "is_active", "current_view",
                   "is_banned", "under_review"}
        if field not in allowed:
            raise ValueError(field)
        await self.pool.execute(f"UPDATE users SET {field} = $2 WHERE id = $1", user_id, value)

    async def delete_user(self, user_id: int) -> None:
        await self.pool.execute("DELETE FROM users WHERE id = $1", user_id)

    async def get_visible(self, user_id: int):
        return await self.pool.fetchrow(
            f"SELECT * FROM users c WHERE id = $1 AND {VISIBLE_SQL}", user_id
        )

    # --- Лента ---
    async def next_incoming_like(self, me: int):
        """Первый человек, который лайкнул меня, а я ему ещё не ответил."""
        return await self.pool.fetchrow(
            f"""
            SELECT c.*, r.message AS like_message
            FROM reactions r JOIN users c ON c.id = r.from_id
            WHERE r.to_id = $1 AND r.action = 'like' AND {VISIBLE_SQL}
              AND NOT EXISTS (
                  SELECT 1 FROM reactions m
                  WHERE m.from_id = $1 AND m.to_id = c.id
                    AND (m.action = 'like' OR m.created_at >= r.created_at))
              AND NOT EXISTS (SELECT 1 FROM reports p WHERE p.from_id = $1 AND p.to_id = c.id)
            ORDER BY r.created_at
            LIMIT 1
            """,
            me,
        )

    async def pending_likes_count(self, me: int) -> int:
        return await self.pool.fetchval(
            """
            SELECT count(*) FROM reactions r
            WHERE r.to_id = $1 AND r.action = 'like'
              AND NOT EXISTS (
                  SELECT 1 FROM reactions m
                  WHERE m.from_id = $1 AND m.to_id = r.from_id
                    AND (m.action = 'like' OR m.created_at >= r.created_at))
            """,
            me,
        )

    async def next_candidate(self, me: int, everywhere: bool = False, recycle: bool = False):
        """Подбор анкеты: общие интересы и языки + близость + немного случайности.
        everywhere — искать по всей Германии, игнорируя радиус.
        recycle — показывать и тех, кого уже пропускал (сначала давно пропущенных)."""
        return await self.pool.fetchrow(
            f"""
            WITH me AS (SELECT * FROM users WHERE id = $1),
            cand AS (
                SELECT c.*, {DIST_SQL} AS dist,
                    (SELECT count(*) FROM unnest(c.interests) i WHERE i = ANY(me.interests)) AS common_i,
                    (SELECT count(*) FROM unnest(c.languages) l
                     WHERE split_part(l, ':', 1) = ANY(
                         ARRAY(SELECT split_part(x, ':', 1) FROM unnest(me.languages) x))) AS common_l,
                    (SELECT r.created_at FROM reactions r
                     WHERE r.from_id = me.id AND r.to_id = c.id) AS seen_at
                FROM users c, me
                WHERE c.id <> me.id AND {VISIBLE_SQL}
                  AND cardinality(c.photos) > 0
                  AND c.last_active > now() - make_interval(days => $2)
                  AND (me.looking_for = 'a' OR c.gender = me.looking_for)
                  AND (c.looking_for = 'a' OR c.looking_for = me.gender)
                  AND c.goal = me.goal
                  AND abs(c.age - me.age) <= $3
                  AND NOT EXISTS (
                      SELECT 1 FROM reactions r
                      WHERE r.from_id = me.id AND r.to_id = c.id
                        AND (r.action = 'like'
                             OR (NOT $6 AND r.created_at > now() - make_interval(days => $4))))
                  AND NOT EXISTS (SELECT 1 FROM reports p WHERE p.from_id = me.id AND p.to_id = c.id)
            )
            SELECT cand.* FROM cand, me
            WHERE cand.common_l > 0
              AND ($5 OR me.radius_km = 0 OR cand.dist <= me.radius_km)
            ORDER BY
                CASE WHEN $6 THEN coalesce(cand.seen_at, '-infinity'::timestamptz) END ASC,
                cand.common_i * 3 + cand.common_l - cand.dist / 50.0 + random() * 2 DESC
            LIMIT 1
            """,
            me, config.INACTIVE_DAYS, config.AGE_SPREAD, config.DISLIKE_RECYCLE_DAYS,
            everywhere, recycle,
        )

    async def users_to_remind(self, limit: int = 50):
        """Кто давно не заходил: 2–30 дней, напоминаем не чаще раза в 3 дня."""
        return await self.pool.fetch(
            f"""
            SELECT c.* FROM users c
            WHERE {VISIBLE_SQL}
              AND c.last_active < now() - interval '2 days'
              AND c.last_active > now() - interval '30 days'
              AND (c.last_reminded IS NULL OR c.last_reminded < now() - interval '3 days')
            ORDER BY c.last_active
            LIMIT $1
            """,
            limit,
        )

    async def cleanup_old_dislikes(self) -> int:
        """Удаляет дизлайки старше DISLIKE_KEEP_DAYS — они уже не нужны, база не растёт бесконечно.
        Лайки не трогаем: на них держатся мэтчи."""
        result = await self.pool.execute(
            "DELETE FROM reactions WHERE action = 'dislike' AND created_at < now() - make_interval(days => $1)",
            config.DISLIKE_KEEP_DAYS,
        )
        return int(result.split()[-1])

    async def mark_reminded(self, user_id: int) -> None:
        await self.pool.execute("UPDATE users SET last_reminded = now() WHERE id = $1", user_id)

    async def react(self, me: int, target: int, action: str, message: str | None = None) -> None:
        await self.pool.execute(
            """
            INSERT INTO reactions (from_id, to_id, action, message) VALUES ($1, $2, $3, $4)
            ON CONFLICT (from_id, to_id) DO UPDATE
                SET action = EXCLUDED.action, message = EXCLUDED.message, created_at = now()
            """,
            me, target, action, message,
        )

    async def has_liked(self, a: int, b: int) -> bool:
        return bool(await self.pool.fetchval(
            "SELECT 1 FROM reactions WHERE from_id = $1 AND to_id = $2 AND action = 'like'", a, b
        ))

    async def likes_today(self, me: int) -> int:
        return await self.pool.fetchval(
            "SELECT count(*) FROM reactions WHERE from_id = $1 AND action = 'like' "
            "AND created_at > now() - interval '1 day'", me,
        )

    async def has_reacted(self, me: int, target: int) -> bool:
        return bool(await self.pool.fetchval(
            "SELECT 1 FROM reactions WHERE from_id = $1 AND to_id = $2", me, target
        ))

    async def pop_last_dislike(self, me: int) -> int | None:
        """Удаляет последний дизлайк и возвращает ID этой анкеты (для кнопки «Назад»)."""
        return await self.pool.fetchval(
            """
            DELETE FROM reactions
            WHERE (from_id, to_id) = (
                SELECT r.from_id, r.to_id FROM reactions r
                WHERE r.from_id = $1 AND r.action = 'dislike'
                  AND NOT EXISTS (SELECT 1 FROM reports p WHERE p.from_id = $1 AND p.to_id = r.to_id)
                ORDER BY r.created_at DESC
                LIMIT 1)
            RETURNING to_id
            """,
            me,
        )

    async def matches(self, me: int, limit: int = 30):
        return await self.pool.fetch(
            """
            SELECT u.* FROM reactions a
            JOIN reactions b ON b.from_id = a.to_id AND b.to_id = a.from_id AND b.action = 'like'
            JOIN users u ON u.id = a.to_id
            WHERE a.from_id = $1 AND a.action = 'like' AND NOT u.is_banned
            ORDER BY greatest(a.created_at, b.created_at) DESC
            LIMIT $2
            """,
            me, limit,
        )

    # --- Жалобы ---
    async def report(self, me: int, target: int, reason: str) -> int:
        """Сохраняет жалобу, возвращает общее число жалоб на эту анкету."""
        async with self.pool.acquire() as conn, conn.transaction():
            await conn.execute(
                "INSERT INTO reports (from_id, to_id, reason) VALUES ($1, $2, $3) "
                "ON CONFLICT DO NOTHING", me, target, reason,
            )
            return await conn.fetchval("SELECT count(*) FROM reports WHERE to_id = $1", target)

    async def clear_reports(self, target: int) -> None:
        await self.pool.execute("DELETE FROM reports WHERE to_id = $1", target)

    async def stats(self):
        return await self.pool.fetchrow(
            """
            SELECT
                count(*) AS users,
                count(*) FILTER (WHERE gender = 'm') AS men,
                count(*) FILTER (WHERE gender = 'f') AS women,
                count(*) FILTER (WHERE gender = 'm' AND looking_for = 'f') AS m_f,
                count(*) FILTER (WHERE gender = 'm' AND looking_for = 'm') AS m_m,
                count(*) FILTER (WHERE gender = 'm' AND looking_for = 'a') AS m_a,
                count(*) FILTER (WHERE gender = 'f' AND looking_for = 'm') AS f_m,
                count(*) FILTER (WHERE gender = 'f' AND looking_for = 'f') AS f_f,
                count(*) FILTER (WHERE gender = 'f' AND looking_for = 'a') AS f_a,
                count(*) FILTER (WHERE created_at > now() - interval '1 day') AS new_day,
                count(*) FILTER (WHERE created_at > now() - interval '7 days') AS new_week,
                count(*) FILTER (WHERE last_active > now() - interval '1 day') AS active_day,
                count(*) FILTER (WHERE last_active > now() - interval '7 days') AS active_week,
                count(*) FILTER (WHERE NOT is_active) AS paused,
                count(*) FILTER (WHERE under_review) AS on_review,
                count(*) FILTER (WHERE is_banned) AS banned,
                round(avg(age)) AS avg_age,
                (SELECT count(*) FROM reactions WHERE action = 'like') AS likes,
                (SELECT count(*) FROM reactions WHERE action = 'dislike') AS dislikes,
                (SELECT count(*) FROM reactions a JOIN reactions b
                    ON a.from_id = b.to_id AND a.to_id = b.from_id
                    WHERE a.action = 'like' AND b.action = 'like' AND a.from_id < a.to_id) AS matches
            FROM users
            """
        )

    async def stats_groups(self, column: str, limit: int = 10):
        if column not in {"goal", "city"}:
            raise ValueError(column)
        return await self.pool.fetch(
            f"SELECT {column} AS key, count(*) AS n FROM users GROUP BY 1 ORDER BY 2 DESC LIMIT $1", limit
        )

    async def recent_users(self, limit: int = 20):
        return await self.pool.fetch(
            "SELECT id, username, name, age, gender, city, created_at, last_active, is_banned "
            "FROM users ORDER BY created_at DESC LIMIT $1", limit
        )

db = Database()
