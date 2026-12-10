-- =============================================================
-- Super OPC Hub — 境内自建 PostgreSQL 版 schema（可移植）
--
-- 和原 Supabase 版（migrations/001-004）的差别：
--   1. 不用 Supabase Auth：本地自建 users 表，替代 auth.users
--   2. 不开 RLS：API 是唯一写入方，客户端不直连数据库
--   3. 把 003 的合并结果直接写进来：opc_profiles 自带 user_id
--   4. 把 004 补的列直接写进来：demand_profiles 一次建全
--
-- 在服务器上执行：
--   psql "postgresql://opc@localhost/superopchub" -f 001_local_schema.sql
-- =============================================================

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- -----------------------------------------------------------
-- 0. 用户表（替代 Supabase auth.users）
-- -----------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    email TEXT UNIQUE,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- -----------------------------------------------------------
-- 1. OPC 画像表（合并了 003 的 user_id / contact_phone）
-- -----------------------------------------------------------
CREATE TABLE IF NOT EXISTS opc_profiles (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    avatar_url TEXT,
    role TEXT NOT NULL,
    description TEXT,
    skills TEXT,
    contact_phone TEXT,
    is_available BOOLEAN DEFAULT TRUE,
    is_deleted BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_opc_profiles_user_id ON opc_profiles(user_id);
CREATE INDEX IF NOT EXISTS idx_opc_profiles_available ON opc_profiles(is_deleted, is_available);

-- -----------------------------------------------------------
-- 2. 需求画像表（合并了 004 的六列）
-- -----------------------------------------------------------
CREATE TABLE IF NOT EXISTS demand_profiles (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    session_id TEXT NOT NULL,
    user_id TEXT,
    project_type TEXT DEFAULT '',
    project_scope TEXT DEFAULT '',
    target_users TEXT DEFAULT '',
    "constraints" TEXT DEFAULT '',
    collaboration_mode TEXT DEFAULT '',
    industry TEXT DEFAULT '',
    service_expectations TEXT DEFAULT '',
    budget_min FLOAT,
    budget_max FLOAT,
    timeline TEXT DEFAULT '',
    skills_required TEXT DEFAULT '',
    description TEXT DEFAULT '',
    status TEXT DEFAULT 'active',
    is_deleted BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_demand_session ON demand_profiles(session_id, is_deleted);

-- -----------------------------------------------------------
-- 3. 对话历史表
-- -----------------------------------------------------------
CREATE TABLE IF NOT EXISTS conversation_history (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    session_id TEXT NOT NULL,
    user_id TEXT,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_conv_session ON conversation_history(session_id);

-- -----------------------------------------------------------
-- 4. updated_at 自动刷新（原 Supabase 版靠触发器，这里保留）
-- -----------------------------------------------------------
CREATE OR REPLACE FUNCTION touch_updated_at() RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_opc_profiles_updated ON opc_profiles;
CREATE TRIGGER trg_opc_profiles_updated
    BEFORE UPDATE ON opc_profiles
    FOR EACH ROW EXECUTE FUNCTION touch_updated_at();

DROP TRIGGER IF EXISTS trg_users_updated ON users;
CREATE TRIGGER trg_users_updated
    BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
