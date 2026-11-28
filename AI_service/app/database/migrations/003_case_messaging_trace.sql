-- Additive migration for Messenger, consultant takeover, candidate cases and Trace Lab.
-- Review in Supabase SQL Editor before running. Existing tables/data are preserved.
BEGIN;

DO $$ BEGIN
    CREATE TYPE public.chat_mode AS ENUM ('agent', 'consultant');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
    CREATE TYPE public.candidate_case_status AS ENUM (
        'contacting', 'interview_scheduled', 'interviewed', 'closed'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
    CREATE TYPE public.handoff_status AS ENUM ('open', 'claimed', 'resolved', 'cancelled');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
    CREATE TYPE public.interview_status AS ENUM ('scheduled', 'attended', 'no_show', 'cancelled');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
    CREATE TYPE public.agent_step_type AS ENUM ('llm', 'tool');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

ALTER TABLE public.conversations
    ADD COLUMN IF NOT EXISTS chat_mode public.chat_mode NOT NULL DEFAULT 'agent',
    ADD COLUMN IF NOT EXISTS case_status public.candidate_case_status NOT NULL DEFAULT 'contacting',
    ADD COLUMN IF NOT EXISTS assigned_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS closed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS last_message_at TIMESTAMPTZ;

ALTER TABLE public.conversation_contexts
    ADD COLUMN IF NOT EXISTS confirmed_phone BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE IF NOT EXISTS public.conversation_handoffs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES public.conversations(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    summary TEXT,
    status public.handoff_status NOT NULL DEFAULT 'open',
    claimed_by_employee_id UUID REFERENCES public.employees(id) ON DELETE SET NULL,
    claimed_at TIMESTAMPTZ,
    resolved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.interview_appointments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_id UUID NOT NULL REFERENCES public.customers(id) ON DELETE CASCADE,
    conversation_id UUID REFERENCES public.conversations(id) ON DELETE SET NULL,
    company TEXT NOT NULL,
    scheduled_at TIMESTAMPTZ,
    availability_note TEXT,
    status public.interview_status NOT NULL DEFAULT 'scheduled',
    created_by_employee_id UUID REFERENCES public.employees(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT interview_appointments_company_check
        CHECK (company IN ('murata', 'daiwa', 'other')),
    CONSTRAINT interview_appointments_time_check
        CHECK (scheduled_at IS NOT NULL OR availability_note IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS public.message_attachments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id UUID NOT NULL REFERENCES public.messages(id) ON DELETE CASCADE,
    storage_provider VARCHAR(30) NOT NULL DEFAULT 'cloudflare_r2',
    bucket TEXT NOT NULL,
    object_key TEXT NOT NULL,
    file_name TEXT NOT NULL,
    mime_type VARCHAR(150) NOT NULL,
    size_bytes BIGINT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT message_attachments_size_check CHECK (size_bytes >= 0),
    UNIQUE (bucket, object_key)
);

CREATE TABLE IF NOT EXISTS public.agent_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES public.conversations(id) ON DELETE CASCADE,
    user_message_id UUID REFERENCES public.messages(id) ON DELETE SET NULL,
    assistant_message_id UUID REFERENCES public.messages(id) ON DELETE SET NULL,
    selected_action VARCHAR(80),
    reason_summary TEXT,
    model VARCHAR(120),
    input_tokens INTEGER,
    output_tokens INTEGER,
    duration_ms INTEGER,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT agent_runs_token_check CHECK (
        (input_tokens IS NULL OR input_tokens >= 0)
        AND (output_tokens IS NULL OR output_tokens >= 0)
        AND (duration_ms IS NULL OR duration_ms >= 0)
    )
);

CREATE TABLE IF NOT EXISTS public.agent_run_steps (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_run_id UUID NOT NULL REFERENCES public.agent_runs(id) ON DELETE CASCADE,
    step_order SMALLINT NOT NULL,
    step_type public.agent_step_type NOT NULL,
    name VARCHAR(150) NOT NULL,
    prompt_name VARCHAR(255),
    prompt_text TEXT,
    input_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    output_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    success BOOLEAN NOT NULL DEFAULT TRUE,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (agent_run_id, step_order)
);

CREATE INDEX IF NOT EXISTS idx_conversations_mode_status
    ON public.conversations(chat_mode, case_status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_handoffs_conversation_status
    ON public.conversation_handoffs(conversation_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_interviews_customer_status
    ON public.interview_appointments(customer_id, status, scheduled_at);
CREATE INDEX IF NOT EXISTS idx_message_attachments_message
    ON public.message_attachments(message_id);
CREATE INDEX IF NOT EXISTS idx_agent_runs_conversation_created
    ON public.agent_runs(conversation_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_agent_run_steps_run_order
    ON public.agent_run_steps(agent_run_id, step_order);

-- Copy current runtime state out of context_snapshot when values are valid.
UPDATE public.conversations c
SET chat_mode = CASE
        WHEN cc.context_snapshot->>'chat_mode' = 'consultant' THEN 'consultant'::public.chat_mode
        ELSE 'agent'::public.chat_mode
    END,
    case_status = CASE cc.context_snapshot->>'case_status'
        WHEN 'interview_scheduled' THEN 'interview_scheduled'::public.candidate_case_status
        WHEN 'interviewed' THEN 'interviewed'::public.candidate_case_status
        WHEN 'closed' THEN 'closed'::public.candidate_case_status
        ELSE 'contacting'::public.candidate_case_status
    END,
    assigned_at = COALESCE(
        c.assigned_at,
        CASE WHEN (cc.context_snapshot#>>'{assignment,accepted_at}') ~ '^\d{4}-\d{2}-\d{2}T'
             THEN (cc.context_snapshot#>>'{assignment,accepted_at}')::TIMESTAMPTZ END
    )
FROM public.conversation_contexts cc
WHERE cc.conversation_id = c.id;

CREATE OR REPLACE FUNCTION public.touch_conversation_last_message()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    UPDATE public.conversations SET last_message_at = NEW.created_at WHERE id = NEW.conversation_id;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS trg_touch_conversation_last_message ON public.messages;
CREATE TRIGGER trg_touch_conversation_last_message
AFTER INSERT ON public.messages
FOR EACH ROW EXECUTE FUNCTION public.touch_conversation_last_message();

DROP TRIGGER IF EXISTS trg_handoffs_updated_at ON public.conversation_handoffs;
CREATE TRIGGER trg_handoffs_updated_at BEFORE UPDATE ON public.conversation_handoffs
FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();
DROP TRIGGER IF EXISTS trg_interviews_updated_at ON public.interview_appointments;
CREATE TRIGGER trg_interviews_updated_at BEFORE UPDATE ON public.interview_appointments
FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

ALTER TABLE public.conversation_handoffs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.interview_appointments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.message_attachments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.agent_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.agent_run_steps ENABLE ROW LEVEL SECURITY;

COMMIT;
