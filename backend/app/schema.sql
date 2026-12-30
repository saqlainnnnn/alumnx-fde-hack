CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    is_admin BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS sessions_user ON sessions (user_id);

CREATE TABLE IF NOT EXISTS conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT 'New chat',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS conversations_user_recent
    ON conversations (user_id, updated_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS messages (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id UUID NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS messages_conversation ON messages (conversation_id, id DESC);

-- Added by the planner. Category stays empty if planning failed.
ALTER TABLE messages ADD COLUMN IF NOT EXISTS category TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS goals TEXT[] NOT NULL DEFAULT '{}';

-- On user messages: whether it was answered. On replies: the tool that wrote it.
ALTER TABLE messages ADD COLUMN IF NOT EXISTS reply_status TEXT NOT NULL DEFAULT 'done'
    CHECK (reply_status IN ('replying', 'done', 'failed'));
ALTER TABLE messages ADD COLUMN IF NOT EXISTS reply_started_at TIMESTAMPTZ NOT NULL DEFAULT now();
ALTER TABLE messages ADD COLUMN IF NOT EXISTS tool TEXT;

CREATE TABLE IF NOT EXISTS daily_use (
    user_id UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    day DATE NOT NULL,
    messages INTEGER NOT NULL DEFAULT 0,
    resumes INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day)
);

-- A running summary of older messages, and the last message it covers.
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS summary TEXT NOT NULL DEFAULT '';
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS summary_until BIGINT NOT NULL DEFAULT 0;

-- Slow work that runs outside a request. A running job holds a lease. If the server dies,
-- the lease runs out and the job is picked up again.
CREATE TABLE IF NOT EXISTS background_jobs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind TEXT NOT NULL,
    conversation_id UUID NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'done', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    run_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    lease_until TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- The message this job will reply to, if any.
ALTER TABLE background_jobs ADD COLUMN IF NOT EXISTS message_id BIGINT
    REFERENCES messages (id) ON DELETE CASCADE;

CREATE INDEX IF NOT EXISTS background_jobs_waiting
    ON background_jobs (run_at) WHERE status IN ('queued', 'running');
-- The same work is never queued twice for one chat.
CREATE UNIQUE INDEX IF NOT EXISTS background_jobs_once
    ON background_jobs (conversation_id, kind) WHERE status IN ('queued', 'running');

-- What the user sees while a slow reply is prepared, such as "Reading your resume...".
ALTER TABLE messages ADD COLUMN IF NOT EXISTS progress TEXT;

-- A resume being read. The file is removed once its text is out, and the row once it is done.
-- UNIQUE means a user can have only one at a time.
CREATE TABLE IF NOT EXISTS resume_uploads (
    message_id BIGINT PRIMARY KEY REFERENCES messages (id) ON DELETE CASCADE,
    user_id UUID NOT NULL UNIQUE REFERENCES users (id) ON DELETE CASCADE,
    file_type TEXT NOT NULL CHECK (file_type IN ('pdf', 'docx')),
    file BYTEA,
    text TEXT
);

-- One resume per user. It belongs to the user, so it outlives the chat it was sent in.
CREATE TABLE IF NOT EXISTS resumes (
    user_id UUID PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    profile JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Resumes read before job titles were added to the profile.
UPDATE resumes SET profile = profile || '{"job_titles": []}' WHERE NOT profile ? 'job_titles';

-- One row per AI call. Deleting a chat clears the links, which leaves an anonymous record.
CREATE TABLE IF NOT EXISTS llm_calls (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id UUID REFERENCES conversations (id) ON DELETE SET NULL,
    message_id BIGINT REFERENCES messages (id) ON DELETE SET NULL,
    stage TEXT NOT NULL,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL,
    cached_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    cost_usd NUMERIC(12, 8) NOT NULL,
    duration_ms INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS llm_calls_conversation ON llm_calls (conversation_id);
CREATE INDEX IF NOT EXISTS llm_calls_message ON llm_calls (message_id);
CREATE INDEX IF NOT EXISTS llm_calls_created ON llm_calls (created_at);

-- Supabase can expose tables through its own web API. With no policies, this blocks that.
-- The backend owns the tables, so it is not affected.
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE llm_calls ENABLE ROW LEVEL SECURITY;
ALTER TABLE background_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE daily_use ENABLE ROW LEVEL SECURITY;
ALTER TABLE resume_uploads ENABLE ROW LEVEL SECURITY;
ALTER TABLE resumes ENABLE ROW LEVEL SECURITY;
