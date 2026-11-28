BEGIN;

ALTER TABLE public.job_applications
    ADD COLUMN IF NOT EXISTS email_metadata JSONB NOT NULL DEFAULT '{}'::JSONB,
    ADD COLUMN IF NOT EXISTS cv_r2_etag TEXT,
    ADD COLUMN IF NOT EXISTS response_gmail_message_id TEXT,
    ADD COLUMN IF NOT EXISTS processed_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_applications_processed_at
    ON public.job_applications(processed_at DESC)
    WHERE processed_at IS NOT NULL;

COMMIT;
