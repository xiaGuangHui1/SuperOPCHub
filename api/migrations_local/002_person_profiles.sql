-- =============================================================
-- 002: 人档案表（person_profiles）—— 境内库里的权威源
--
-- 为什么叫 person_profiles 而不是 profiles：
--   原 Supabase 版里 profiles 指「注册用户的资料」，和这里的「观察来的人」
--   不是一回事。名字分开，免得以后混淆。
--
-- 为什么用 host 做主键：
--   一个站 = 一个人。同一人换域名目前不合并（宁可两条，也不要错合成一条）。
-- =============================================================

CREATE TABLE IF NOT EXISTS person_profiles (
    host          TEXT PRIMARY KEY,                 -- 站点主域名（去 www）
    name          TEXT DEFAULT '',
    url           TEXT DEFAULT '',
    kind          TEXT DEFAULT 'unknown',           -- personal / company / unknown
    industry      TEXT DEFAULT '',
    has_agent     TEXT DEFAULT 'unknown',           -- yes / no / unknown
    summary       TEXT DEFAULT '',                  -- 一句话：他是谁、做什么
    services      TEXT[] DEFAULT '{}',              -- 明确的服务声明（原文句）
    skills        TEXT[] DEFAULT '{}',
    emails        TEXT[] DEFAULT '{}',
    github        TEXT DEFAULT '',
    evidence      JSONB DEFAULT '[]'::jsonb,        -- [{quote, source, type}]
    text_len      INT DEFAULT 0,
    confidence    REAL DEFAULT 0,                   -- 0-1，模型自评
    first_seen    DATE,
    last_verified DATE,
    version       INT DEFAULT 1,
    status        TEXT DEFAULT 'seed',              -- seed / profiled / stale / removed
    denied        INT DEFAULT 0,                    -- 被用户否掉几次
    updated_at    TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_pp_industry   ON person_profiles(industry);
CREATE INDEX IF NOT EXISTS idx_pp_kind       ON person_profiles(kind);
CREATE INDEX IF NOT EXISTS idx_pp_agent      ON person_profiles(has_agent);
CREATE INDEX IF NOT EXISTS idx_pp_status     ON person_profiles(status);
CREATE INDEX IF NOT EXISTS idx_pp_verified   ON person_profiles(last_verified);
CREATE INDEX IF NOT EXISTS idx_pp_skills     ON person_profiles USING GIN(skills);
CREATE INDEX IF NOT EXISTS idx_pp_emails     ON person_profiles USING GIN(emails);

-- 全文检索留一手：中文分词靠应用层（jieba），这里只建 trigram 便于 LIKE 加速
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX IF NOT EXISTS idx_pp_summary_trgm ON person_profiles USING GIN (summary gin_trgm_ops);
