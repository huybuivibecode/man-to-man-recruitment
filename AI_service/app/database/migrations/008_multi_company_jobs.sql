-- Multi-company, multi-location recruitment model.
-- A job opening is the canonical recruitment context:
-- company + position + location + recruitment round.

CREATE SEQUENCE IF NOT EXISTS public.companies_id_seq;
CREATE SEQUENCE IF NOT EXISTS public.recruitment_locations_id_seq;
CREATE SEQUENCE IF NOT EXISTS public.job_openings_id_seq;
CREATE SEQUENCE IF NOT EXISTS public.candidate_job_interests_id_seq;
CREATE SEQUENCE IF NOT EXISTS public.conversation_job_contexts_id_seq;

CREATE TABLE IF NOT EXISTS public.companies (
    id TEXT PRIMARY KEY DEFAULT public.next_readable_id('COMPANIES', 'public.companies_id_seq'),
    company_code TEXT NOT NULL UNIQUE,
    company_name TEXT NOT NULL,
    short_name TEXT,
    description TEXT,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'inactive')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.recruitment_locations (
    id TEXT PRIMARY KEY DEFAULT public.next_readable_id('RECRUITMENT_LOCATIONS', 'public.recruitment_locations_id_seq'),
    location_code TEXT NOT NULL UNIQUE,
    city TEXT NOT NULL,
    province TEXT,
    district TEXT,
    industrial_zone TEXT,
    address TEXT,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'inactive')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.job_openings (
    id TEXT PRIMARY KEY DEFAULT public.next_readable_id('JOB_OPENINGS', 'public.job_openings_id_seq'),
    company_id TEXT NOT NULL REFERENCES public.companies(id) ON DELETE RESTRICT,
    location_id TEXT NOT NULL REFERENCES public.recruitment_locations(id) ON DELETE RESTRICT,
    job_code TEXT NOT NULL UNIQUE,
    job_title TEXT NOT NULL,
    description TEXT,
    recruitment_round TEXT,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('draft', 'open', 'paused', 'closed')),
    opened_at TIMESTAMPTZ,
    closed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (closed_at IS NULL OR opened_at IS NULL OR closed_at >= opened_at)
);

-- Long-lived candidate state. This survives across multiple conversations.
CREATE TABLE IF NOT EXISTS public.candidate_job_interests (
    id TEXT PRIMARY KEY DEFAULT public.next_readable_id('CANDIDATE_JOB_INTERESTS', 'public.candidate_job_interests_id_seq'),
    customer_id TEXT NOT NULL REFERENCES public.customers(id) ON DELETE CASCADE,
    job_opening_id TEXT NOT NULL REFERENCES public.job_openings(id) ON DELETE RESTRICT,
    interest_status TEXT NOT NULL DEFAULT 'asking'
        CHECK (interest_status IN (
            'asking', 'considering', 'interested', 'applying',
            'interview_scheduled', 'interviewed', 'hired',
            'rejected_by_candidate', 'rejected_by_company',
            'not_interested', 'closed'
        )),
    first_interested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_interested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    rejected_at TIMESTAMPTZ,
    rejection_reason TEXT,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (customer_id, job_opening_id),
    CHECK (
        interest_status NOT IN ('rejected_by_candidate', 'rejected_by_company', 'not_interested')
        OR rejected_at IS NOT NULL
    )
);

-- Per-conversation context. One conversation can mention many job openings,
-- but only one opening may be the active context at a time.
CREATE TABLE IF NOT EXISTS public.conversation_job_contexts (
    id TEXT PRIMARY KEY DEFAULT public.next_readable_id('CONVERSATION_JOB_CONTEXTS', 'public.conversation_job_contexts_id_seq'),
    conversation_id TEXT NOT NULL REFERENCES public.conversations(id) ON DELETE CASCADE,
    job_opening_id TEXT NOT NULL REFERENCES public.job_openings(id) ON DELETE RESTRICT,
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    explained_salary BOOLEAN NOT NULL DEFAULT FALSE,
    explained_work_schedule BOOLEAN NOT NULL DEFAULT FALSE,
    explained_new_hire_bonus BOOLEAN NOT NULL DEFAULT FALSE,
    explained_minimum_requirements BOOLEAN NOT NULL DEFAULT FALSE,
    explained_required_documents BOOLEAN NOT NULL DEFAULT FALSE,
    first_mentioned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_mentioned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    mention_count INTEGER NOT NULL DEFAULT 1 CHECK (mention_count >= 1),
    context_summary TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (conversation_id, job_opening_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_conversation_active_job
    ON public.conversation_job_contexts(conversation_id)
    WHERE is_active = TRUE;

CREATE INDEX IF NOT EXISTS idx_job_openings_company_location_status
    ON public.job_openings(company_id, location_id, status);
CREATE INDEX IF NOT EXISTS idx_candidate_job_interests_customer_status
    ON public.candidate_job_interests(customer_id, interest_status, last_interested_at DESC);
CREATE INDEX IF NOT EXISTS idx_candidate_job_interests_job_status
    ON public.candidate_job_interests(job_opening_id, interest_status);
CREATE INDEX IF NOT EXISTS idx_conversation_job_contexts_conversation
    ON public.conversation_job_contexts(conversation_id, last_mentioned_at DESC);
CREATE INDEX IF NOT EXISTS idx_conversation_job_contexts_job
    ON public.conversation_job_contexts(job_opening_id);

-- Link RAG documents to an exact scope while retaining the legacy company text
-- column until application code and existing documents are migrated.
ALTER TABLE public.knowledge_documents
    ADD COLUMN IF NOT EXISTS scope_type TEXT NOT NULL DEFAULT 'company',
    ADD COLUMN IF NOT EXISTS company_id TEXT,
    ADD COLUMN IF NOT EXISTS location_id TEXT,
    ADD COLUMN IF NOT EXISTS job_opening_id TEXT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.knowledge_documents'::regclass
          AND conname = 'knowledge_documents_scope_type_check'
    ) THEN
        ALTER TABLE public.knowledge_documents
            ADD CONSTRAINT knowledge_documents_scope_type_check
            CHECK (scope_type IN ('global', 'company', 'location', 'company_location', 'job'));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.knowledge_documents'::regclass
          AND conname = 'knowledge_documents_company_id_fkey'
    ) THEN
        ALTER TABLE public.knowledge_documents
            ADD CONSTRAINT knowledge_documents_company_id_fkey
            FOREIGN KEY (company_id) REFERENCES public.companies(id) ON DELETE SET NULL;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.knowledge_documents'::regclass
          AND conname = 'knowledge_documents_location_id_fkey'
    ) THEN
        ALTER TABLE public.knowledge_documents
            ADD CONSTRAINT knowledge_documents_location_id_fkey
            FOREIGN KEY (location_id) REFERENCES public.recruitment_locations(id) ON DELETE SET NULL;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.knowledge_documents'::regclass
          AND conname = 'knowledge_documents_job_opening_id_fkey'
    ) THEN
        ALTER TABLE public.knowledge_documents
            ADD CONSTRAINT knowledge_documents_job_opening_id_fkey
            FOREIGN KEY (job_opening_id) REFERENCES public.job_openings(id) ON DELETE SET NULL;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_knowledge_documents_recruitment_scope
    ON public.knowledge_documents(scope_type, company_id, location_id, job_opening_id);

-- Preserve current companies as normalized records. Adding the next 20
-- companies only requires INSERT rows; no schema or Python enum change.
INSERT INTO public.companies (company_code, company_name, short_name)
VALUES
    ('murata', 'Murata Manufacturing', 'Murata'),
    ('daiwa', 'Daiwa', 'Daiwa')
ON CONFLICT (company_code) DO UPDATE
SET company_name = EXCLUDED.company_name,
    short_name = EXCLUDED.short_name,
    updated_at = NOW();

ALTER TABLE public.companies ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.recruitment_locations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.job_openings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.candidate_job_interests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.conversation_job_contexts ENABLE ROW LEVEL SECURITY;
