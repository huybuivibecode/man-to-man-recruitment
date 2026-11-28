-- Remove consultation flags that were global to a customer/conversation.
-- The canonical flags now live in conversation_job_contexts per job opening.

DROP VIEW IF EXISTS public.agent_conversation_context;

UPDATE public.conversation_contexts
SET context_snapshot = context_snapshot - 'consultation_flags_by_company'
WHERE context_snapshot ? 'consultation_flags_by_company';

ALTER TABLE public.customers
    DROP COLUMN IF EXISTS explained_salary,
    DROP COLUMN IF EXISTS explained_work_schedule,
    DROP COLUMN IF EXISTS explained_new_hire_bonus,
    DROP COLUMN IF EXISTS explained_minimum_requirements,
    DROP COLUMN IF EXISTS explained_required_documents;

ALTER TABLE public.conversation_contexts
    DROP COLUMN IF EXISTS explained_salary,
    DROP COLUMN IF EXISTS explained_work_schedule,
    DROP COLUMN IF EXISTS explained_new_hire_bonus,
    DROP COLUMN IF EXISTS explained_minimum_requirements,
    DROP COLUMN IF EXISTS explained_required_documents;

CREATE VIEW public.agent_conversation_context WITH (security_invoker=true) AS
SELECT c.id AS conversation_id, c.customer_id, c.platform, c.workflow_step,
       c.status AS conversation_status, cu.full_name, cu.preferred_company,
       cu.other_company_name, cu.date_of_birth, cu.birth_year, cu.education_level,
       cu.preferred_shift, cu.interview_available_at, cu.interview_availability_note,
       cc.confirmed_preferred_company, cc.confirmed_full_name, cc.confirmed_phone,
       cc.confirmed_date_of_birth, cc.confirmed_education_level,
       cc.confirmed_preferred_shift, cc.confirmed_interview_availability,
       cc.current_action, cc.missing_fields, cc.requested_rag_topics,
       cc.context_snapshot, cc.updated_at
FROM public.conversations c
JOIN public.customers cu ON cu.id=c.customer_id
JOIN public.conversation_contexts cc ON cc.conversation_id=c.id;
