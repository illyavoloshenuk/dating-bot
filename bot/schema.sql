-- Таблицы создаются автоматически при запуске бота

CREATE TABLE IF NOT EXISTS users (
    id           BIGINT PRIMARY KEY,           -- Telegram ID
    username     TEXT,
    name         TEXT NOT NULL,
    age          INT  NOT NULL,
    gender       TEXT NOT NULL CHECK (gender IN ('m', 'f')),
    looking_for  TEXT NOT NULL CHECK (looking_for IN ('m', 'f', 'a')),
    goal         TEXT NOT NULL,
    city         TEXT NOT NULL,
    lat          DOUBLE PRECISION NOT NULL,
    lon          DOUBLE PRECISION NOT NULL,
    radius_km    INT  NOT NULL DEFAULT 50,     -- 0 = вся Германия
    languages    TEXT[] NOT NULL DEFAULT '{}',
    interests    TEXT[] NOT NULL DEFAULT '{}',
    about        TEXT,
    prompt_q     TEXT,
    prompt_a     TEXT,
    instagram    TEXT,
    tiktok       TEXT,
    photos       TEXT[] NOT NULL DEFAULT '{}', -- file_id фото в Telegram
    is_active    BOOLEAN NOT NULL DEFAULT TRUE,  -- FALSE = анкета на паузе
    is_banned    BOOLEAN NOT NULL DEFAULT FALSE,
    under_review BOOLEAN NOT NULL DEFAULT FALSE, -- скрыта из-за жалоб
    current_view BIGINT,                         -- какую анкету сейчас смотрит
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_active  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS reactions (
    from_id    BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    to_id      BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    action     TEXT   NOT NULL CHECK (action IN ('like', 'dislike')),
    message    TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (from_id, to_id)
);
CREATE INDEX IF NOT EXISTS reactions_to_idx ON reactions (to_id, action);
CREATE INDEX IF NOT EXISTS reactions_from_time_idx ON reactions (from_id, created_at DESC);

CREATE TABLE IF NOT EXISTS reports (
    from_id    BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    to_id      BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    reason     TEXT   NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (from_id, to_id)
);

-- v2: образ жизни и соцсети списком ('instagram:nick'), языки с уровнем ('de:mid')
ALTER TABLE users ADD COLUMN IF NOT EXISTS lifestyle TEXT[] NOT NULL DEFAULT '{}';
ALTER TABLE users ADD COLUMN IF NOT EXISTS socials   TEXT[] NOT NULL DEFAULT '{}';
UPDATE users
SET socials = array_remove(ARRAY[
        CASE WHEN instagram IS NOT NULL THEN 'instagram:' || instagram END,
        CASE WHEN tiktok    IS NOT NULL THEN 'tiktok:'    || tiktok    END], NULL),
    instagram = NULL, tiktok = NULL
WHERE instagram IS NOT NULL OR tiktok IS NOT NULL;

-- v3: когда последний раз отправляли напоминание «зайди в бота»
ALTER TABLE users ADD COLUMN IF NOT EXISTS last_reminded TIMESTAMPTZ;

-- v4: быстрый поиск старых дизлайков для автоочистки
CREATE INDEX IF NOT EXISTS reactions_old_dislikes_idx ON reactions (created_at) WHERE action = 'dislike';

-- v5: рост (необязательный, в разделе «Рассказать о себе больше»)
ALTER TABLE users ADD COLUMN IF NOT EXISTS height INT;
