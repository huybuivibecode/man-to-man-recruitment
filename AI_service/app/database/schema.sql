-- ============================================================================
-- MAN TO MAN VIETNAM - CREATE NEW DATABASE SCHEMA
-- Supabase / PostgreSQL / pgvector
--
-- 8 bang nghiep vu:
-- employees, customers, conversations, conversation_contexts, messages, job_applications,
-- knowledge_documents, knowledge_chunks.
--
-- File co the chay tren database hien tai: CREATE IF NOT EXISTS va ADD COLUMN.
-- ============================================================================

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;

-- Bang phan tich mau cu khong con nam trong he thong runtime.

-- Enum duoc tao theo cach idempotent.
DO $$ BEGIN
    CREATE TYPE public.employee_role AS ENUM ('admin', 'recruiter', 'tester', 'ai_agent');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
    CREATE TYPE public.account_status AS ENUM ('active', 'inactive');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
    CREATE TYPE public.customer_status AS ENUM ('new', 'consulting', 'interviewed', 'hired', 'rejected');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
    CREATE TYPE public.platform_type AS ENUM ('messenger', 'zalo');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
    CREATE TYPE public.conversation_status AS ENUM ('active', 'handoff', 'closed');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
    CREATE TYPE public.sender_type AS ENUM ('customer', 'employee', 'ai');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
    CREATE TYPE public.application_status AS ENUM (
        'received', 'not_application', 'missing_cv', 'processing',
        'needs_review', 'qualified', 'rejected', 'replied', 'failed'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- 1. Tai khoan nhan vien va AI agent.
CREATE TABLE IF NOT EXISTS public.employees (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    full_name VARCHAR(255) NOT NULL,
    username VARCHAR(100),
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role public.employee_role NOT NULL DEFAULT 'recruiter',
    is_ai BOOLEAN NOT NULL DEFAULT FALSE,
    status public.account_status NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Ho so ung vien va bo nho trang thai tu van.
CREATE TABLE IF NOT EXISTS public.customers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    full_name VARCHAR(255),
    phone VARCHAR(20),
    email VARCHAR(320),
    messenger_id VARCHAR(100) UNIQUE,
    zalo_id VARCHAR(100) UNIQUE,
    preferred_company TEXT,
    other_company_name TEXT,
    date_of_birth DATE,
    birth_year SMALLINT,
    education_level TEXT,
    preferred_shift TEXT,
    interview_available_at TIMESTAMPTZ,
    interview_availability_note TEXT,
    status public.customer_status NOT NULL DEFAULT 'new',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT customers_preferred_company_check CHECK (
        preferred_company IS NULL OR preferred_company IN
        ('murata', 'daiwa', 'needs_advice', 'other')
    ),
    CONSTRAINT customers_birth_year_check CHECK (
        birth_year IS NULL OR birth_year BETWEEN 1900 AND 2100
    ),
    CONSTRAINT customers_birth_date_year_match_check CHECK (
        date_of_birth IS NULL OR birth_year IS NULL
        OR EXTRACT(YEAR FROM date_of_birth) = birth_year
    )
);

-- Bo sung cot neu bang customers da ton tai tu schema cu.
ALTER TABLE public.customers
    ADD COLUMN IF NOT EXISTS email VARCHAR(320),
    ADD COLUMN IF NOT EXISTS preferred_company TEXT,
    ADD COLUMN IF NOT EXISTS other_company_name TEXT,
    ADD COLUMN IF NOT EXISTS date_of_birth DATE,
    ADD COLUMN IF NOT EXISTS birth_year SMALLINT,
    ADD COLUMN IF NOT EXISTS education_level TEXT,
    ADD COLUMN IF NOT EXISTS preferred_shift TEXT,
    ADD COLUMN IF NOT EXISTS interview_available_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS interview_availability_note TEXT;

-- Them constraint cho database cu neu chua co.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='public.customers'::regclass AND conname='customers_preferred_company_check') THEN
        ALTER TABLE public.customers ADD CONSTRAINT customers_preferred_company_check
        CHECK (preferred_company IS NULL OR preferred_company IN ('murata','daiwa','needs_advice','other'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='public.customers'::regclass AND conname='customers_birth_year_check') THEN
        ALTER TABLE public.customers ADD CONSTRAINT customers_birth_year_check
        CHECK (birth_year IS NULL OR birth_year BETWEEN 1900 AND 2100);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='public.customers'::regclass AND conname='customers_birth_date_year_match_check') THEN
        ALTER TABLE public.customers ADD CONSTRAINT customers_birth_date_year_match_check
        CHECK (date_of_birth IS NULL OR birth_year IS NULL OR EXTRACT(YEAR FROM date_of_birth)=birth_year);
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_customers_email_normalized
    ON public.customers (LOWER(email)) WHERE email IS NOT NULL;

-- 3. Phien tu van Messenger/Zalo.
CREATE TABLE IF NOT EXISTS public.conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_id UUID NOT NULL REFERENCES public.customers(id) ON DELETE CASCADE,
    assigned_employee_id UUID REFERENCES public.employees(id) ON DELETE SET NULL,
    platform public.platform_type NOT NULL,
    external_conversation_id TEXT,
    workflow_step VARCHAR(50) NOT NULL DEFAULT 'GREETING',
    status public.conversation_status NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.conversations
    ADD COLUMN IF NOT EXISTS external_conversation_id TEXT;

-- 4. Trang thai ngu canh rieng cho tung phien hoi thoai.
CREATE TABLE IF NOT EXISTS public.conversation_contexts (
    conversation_id UUID PRIMARY KEY REFERENCES public.conversations(id) ON DELETE CASCADE,
    confirmed_preferred_company BOOLEAN NOT NULL DEFAULT FALSE,
    confirmed_full_name BOOLEAN NOT NULL DEFAULT FALSE,
    confirmed_date_of_birth BOOLEAN NOT NULL DEFAULT FALSE,
    confirmed_education_level BOOLEAN NOT NULL DEFAULT FALSE,
    confirmed_preferred_shift BOOLEAN NOT NULL DEFAULT FALSE,
    confirmed_interview_availability BOOLEAN NOT NULL DEFAULT FALSE,
    current_action VARCHAR(50),
    missing_fields TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    requested_rag_topics TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    context_snapshot JSONB NOT NULL DEFAULT '{}'::JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT conversation_contexts_current_action_check CHECK (
        current_action IS NULL OR current_action IN (
            'ANSWER_QUESTION', 'ASK_MISSING_INFO', 'PROVIDE_INFORMATION',
            'COMPLETE_FOLLOWUP', 'HANDOFF_TO_HUMAN',
            'DISCOVER_CUSTOMER_INTENT', 'COLLECT_CANDIDATE_INFORMATION',
            'PROVIDE_MISSING_INFORMATION', 'ANSWER_CUSTOMER_QUESTION',
            'SCHEDULE_INTERVIEW', 'HANDOFF_TO_CONSULTANT'
        )
    )
);

-- 5. Lich su tin nhan.
CREATE TABLE IF NOT EXISTS public.messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES public.conversations(id) ON DELETE CASCADE,
    sender_type public.sender_type NOT NULL,
    external_message_id TEXT,
    message TEXT NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.messages
    ADD COLUMN IF NOT EXISTS external_message_id TEXT,
    ADD COLUMN IF NOT EXISTS metadata JSONB NOT NULL DEFAULT '{}'::jsonb;

-- 6. Mot bang duy nhat cho email ung tuyen va CV.
-- Tep CV thuc te nam trong bucket Cloudflare R2; database chi luu object key.
CREATE TABLE IF NOT EXISTS public.job_applications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_id UUID REFERENCES public.customers(id) ON DELETE SET NULL,
    assigned_employee_id UUID REFERENCES public.employees(id) ON DELETE SET NULL,
    gmail_message_id TEXT NOT NULL UNIQUE,
    gmail_thread_id TEXT,
    sender_email VARCHAR(320) NOT NULL,
    sender_name VARCHAR(255),
    subject TEXT,
    body_text TEXT,
    received_at TIMESTAMPTZ NOT NULL,
    is_job_application BOOLEAN,
    has_cv BOOLEAN NOT NULL DEFAULT FALSE,
    cv_file_name TEXT,
    cv_content_type VARCHAR(150),
    cv_size_bytes BIGINT,
    cv_r2_bucket TEXT,
    cv_r2_key TEXT,
    extracted_profile JSONB NOT NULL DEFAULT '{}'::jsonb,
    rule_base_result JSONB NOT NULL DEFAULT '{}'::jsonb,
    matching_result JSONB NOT NULL DEFAULT '{}'::jsonb,
    status public.application_status NOT NULL DEFAULT 'received',
    response_subject TEXT,
    response_body TEXT,
    email_metadata JSONB NOT NULL DEFAULT '{}'::JSONB,
    cv_r2_etag TEXT,
    response_gmail_message_id TEXT,
    response_sent_at TIMESTAMPTZ,
    processed_at TIMESTAMPTZ,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT job_applications_cv_storage_check CHECK (
        has_cv = FALSE OR (cv_r2_bucket IS NOT NULL AND cv_r2_key IS NOT NULL)
    ),
    CONSTRAINT job_applications_cv_size_check CHECK (
        cv_size_bytes IS NULL OR cv_size_bytes >= 0
    )
);

ALTER TABLE public.job_applications
    ADD COLUMN IF NOT EXISTS email_metadata JSONB NOT NULL DEFAULT '{}'::JSONB,
    ADD COLUMN IF NOT EXISTS cv_r2_etag TEXT,
    ADD COLUMN IF NOT EXISTS response_gmail_message_id TEXT,
    ADD COLUMN IF NOT EXISTS processed_at TIMESTAMPTZ;

-- 7. Tai lieu nguon cho RAG.
CREATE TABLE IF NOT EXISTS public.knowledge_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title VARCHAR(255) NOT NULL,
    company VARCHAR(100) NOT NULL,
    document_type VARCHAR(100) NOT NULL,
    file_path TEXT NOT NULL,
    content_hash TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.knowledge_documents
    ADD COLUMN IF NOT EXISTS content_hash TEXT,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

-- 8. Cac doan van ban va embedding 768 chieu.
CREATE TABLE IF NOT EXISTS public.knowledge_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES public.knowledge_documents(id) ON DELETE CASCADE,
    chunk_id VARCHAR(255) NOT NULL UNIQUE,
    chunk_content TEXT NOT NULL,
    embedding vector(768),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Index nghiep vu.
CREATE INDEX IF NOT EXISTS idx_conversations_customer ON public.conversations(customer_id);
CREATE INDEX IF NOT EXISTS idx_conversations_employee ON public.conversations(assigned_employee_id);
CREATE INDEX IF NOT EXISTS idx_conversation_contexts_updated_at ON public.conversation_contexts(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_messages_conversation_created ON public.messages(conversation_id, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_messages_external_id ON public.messages(external_message_id) WHERE external_message_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_applications_customer ON public.job_applications(customer_id);
CREATE INDEX IF NOT EXISTS idx_applications_status_received ON public.job_applications(status, received_at DESC);
CREATE INDEX IF NOT EXISTS idx_applications_sender_email ON public.job_applications(LOWER(sender_email));
CREATE INDEX IF NOT EXISTS idx_knowledge_documents_company_type ON public.knowledge_documents(company, document_type);
CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_document ON public.knowledge_chunks(document_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_knowledge_chunks_chunk_id ON public.knowledge_chunks(chunk_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_embedding ON public.knowledge_chunks USING hnsw (embedding vector_cosine_ops);

-- Tu dong cap nhat updated_at.
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_employees_updated_at ON public.employees;
CREATE TRIGGER trg_employees_updated_at BEFORE UPDATE ON public.employees
FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();
DROP TRIGGER IF EXISTS trg_customers_updated_at ON public.customers;
CREATE TRIGGER trg_customers_updated_at BEFORE UPDATE ON public.customers
FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();
DROP TRIGGER IF EXISTS trg_conversations_updated_at ON public.conversations;
CREATE TRIGGER trg_conversations_updated_at BEFORE UPDATE ON public.conversations
FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();
DROP TRIGGER IF EXISTS trg_conversation_contexts_updated_at ON public.conversation_contexts;
CREATE TRIGGER trg_conversation_contexts_updated_at BEFORE UPDATE ON public.conversation_contexts
FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();
DROP TRIGGER IF EXISTS trg_applications_updated_at ON public.job_applications;
CREATE TRIGGER trg_applications_updated_at BEFORE UPDATE ON public.job_applications
FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();
DROP TRIGGER IF EXISTS trg_knowledge_documents_updated_at ON public.knowledge_documents;
CREATE TRIGGER trg_knowledge_documents_updated_at BEFORE UPDATE ON public.knowledge_documents
FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- Tao context cho conversation da co va tu dong tao cho conversation moi.
INSERT INTO public.conversation_contexts (conversation_id)
SELECT id FROM public.conversations
ON CONFLICT (conversation_id) DO NOTHING;

CREATE OR REPLACE FUNCTION public.create_context_for_new_conversation()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO public.conversation_contexts (conversation_id)
    VALUES (NEW.id)
    ON CONFLICT (conversation_id) DO NOTHING;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_create_context_for_new_conversation ON public.conversations;
CREATE TRIGGER trg_create_context_for_new_conversation
AFTER INSERT ON public.conversations
FOR EACH ROW EXECUTE FUNCTION public.create_context_for_new_conversation();

CREATE OR REPLACE VIEW public.agent_conversation_context
WITH (security_invoker = true) AS
SELECT
    c.id AS conversation_id,
    c.customer_id,
    c.platform,
    c.workflow_step,
    c.status AS conversation_status,
    cu.full_name,
    cu.preferred_company,
    cu.other_company_name,
    cu.date_of_birth,
    cu.birth_year,
    cu.education_level,
    cu.preferred_shift,
    cu.interview_available_at,
    cu.interview_availability_note,
    cc.confirmed_preferred_company,
    cc.confirmed_full_name,
    cc.confirmed_date_of_birth,
    cc.confirmed_education_level,
    cc.confirmed_preferred_shift,
    cc.confirmed_interview_availability,
    cc.current_action,
    cc.missing_fields,
    cc.requested_rag_topics,
    cc.context_snapshot,
    cc.updated_at
FROM public.conversations c
JOIN public.customers cu ON cu.id = c.customer_id
JOIN public.conversation_contexts cc ON cc.conversation_id = c.id;

-- RPC cho KnowledgeRepository gọi sau khi tạo query embedding.
CREATE OR REPLACE FUNCTION public.match_knowledge_chunks(
    query_embedding vector(768),
    match_threshold FLOAT DEFAULT 0.2,
    match_count INT DEFAULT 5,
    filter_company TEXT DEFAULT 'all'
)
RETURNS TABLE (
    id UUID,
    document_id UUID,
    chunk_id VARCHAR,
    chunk_content TEXT,
    metadata JSONB,
    similarity FLOAT
)
LANGUAGE sql STABLE
AS $$
    SELECT kc.id, kc.document_id, kc.chunk_id, kc.chunk_content, kc.metadata,
           (1 - (kc.embedding <=> query_embedding))::FLOAT AS similarity
    FROM public.knowledge_chunks kc
    JOIN public.knowledge_documents kd ON kd.id = kc.document_id
    WHERE kc.embedding IS NOT NULL
      AND (filter_company = 'all' OR kd.company = filter_company OR kd.company = 'all')
      AND 1 - (kc.embedding <=> query_embedding) >= match_threshold
    ORDER BY kc.embedding <=> query_embedding
    LIMIT GREATEST(match_count, 0);
$$;

-- RLS: backend dung service_role; khong mo quyen anon truc tiep vao du lieu ung vien.
ALTER TABLE public.employees ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.customers ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.conversation_contexts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.job_applications ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.knowledge_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.knowledge_chunks ENABLE ROW LEVEL SECURITY;

COMMIT;

