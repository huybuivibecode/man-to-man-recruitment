BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS public.candidate (
    candidate_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email VARCHAR(255) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_candidate_email_normalized
    ON public.candidate (LOWER(email));

CREATE TABLE IF NOT EXISTS public.candidate_cv (
    id_cv UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    candidate_id UUID NOT NULL REFERENCES public.candidate(candidate_id) ON DELETE CASCADE,
    version INT NOT NULL CHECK (version > 0),
    file_name VARCHAR(255) NOT NULL,
    file_url TEXT NOT NULL,
    file_hash VARCHAR(64) NOT NULL,
    content_raw TEXT,
    upload_source VARCHAR(50) NOT NULL DEFAULT 'Email',
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_candidate_cv_version UNIQUE (candidate_id, version),
    CONSTRAINT uq_candidate_cv_hash UNIQUE (file_hash)
);

CREATE TABLE IF NOT EXISTS public.candidate_skill (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    id_cv UUID NOT NULL REFERENCES public.candidate_cv(id_cv) ON DELETE CASCADE,
    skill_name VARCHAR(255) NOT NULL,
    category VARCHAR(100),
    description_sk TEXT
);

CREATE TABLE IF NOT EXISTS public.candidate_education (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    id_cv UUID NOT NULL REFERENCES public.candidate_cv(id_cv) ON DELETE CASCADE,
    school_name VARCHAR(255),
    major VARCHAR(255),
    degree VARCHAR(100),
    period VARCHAR(100),
    description_ed TEXT
);

CREATE TABLE IF NOT EXISTS public.candidate_experience (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    id_cv UUID NOT NULL REFERENCES public.candidate_cv(id_cv) ON DELETE CASCADE,
    company_name VARCHAR(255),
    position VARCHAR(255),
    period VARCHAR(100),
    description_ex TEXT
);

CREATE INDEX IF NOT EXISTS idx_candidate_cv_candidate_uploaded
    ON public.candidate_cv(candidate_id, uploaded_at DESC);
CREATE INDEX IF NOT EXISTS idx_candidate_skill_cv ON public.candidate_skill(id_cv);
CREATE INDEX IF NOT EXISTS idx_candidate_education_cv ON public.candidate_education(id_cv);
CREATE INDEX IF NOT EXISTS idx_candidate_experience_cv ON public.candidate_experience(id_cv);

DROP TRIGGER IF EXISTS trg_candidate_updated_at ON public.candidate;
CREATE TRIGGER trg_candidate_updated_at BEFORE UPDATE ON public.candidate
FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

ALTER TABLE public.candidate ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.candidate_cv ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.candidate_skill ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.candidate_education ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.candidate_experience ENABLE ROW LEVEL SECURITY;

COMMIT;
