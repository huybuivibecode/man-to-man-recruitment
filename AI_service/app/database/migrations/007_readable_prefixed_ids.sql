-- Chuyen toan bo khoa chinh/khoa ngoai UUID trong schema public sang TEXT.
-- Dinh dang: <TEN_BANG>_ID_<10 chu so>, vi du CUSTOMERS_ID_0000000001.
-- Chay trong mot transaction: neu bat ky buoc nao loi, PostgreSQL rollback toan bo.

BEGIN;

LOCK TABLE
    public.agent_run_steps, public.agent_runs, public.candidate,
    public.candidate_cv, public.candidate_education, public.candidate_experience,
    public.candidate_skill, public.conversation_contexts,
    public.conversation_handoffs, public.conversations, public.customers,
    public.employees, public.interview_appointments, public.job_applications,
    public.knowledge_chunks, public.knowledge_documents,
    public.message_attachments, public.messages
IN ACCESS EXCLUSIVE MODE;

DROP VIEW IF EXISTS public.agent_conversation_context;
DROP FUNCTION IF EXISTS public.match_knowledge_chunks(vector, double precision, integer, text);

-- Bang map chi ton tai trong transaction de doi dong bo PK va FK cu.
CREATE TEMP TABLE id_map(table_name text, old_id uuid, new_id text, PRIMARY KEY(table_name, old_id));

INSERT INTO id_map
SELECT 'agent_run_steps', id, 'AGENT_RUN_STEPS_ID_' || lpad(row_number() OVER (ORDER BY created_at, id)::text, 10, '0') FROM public.agent_run_steps
UNION ALL SELECT 'agent_runs', id, 'AGENT_RUNS_ID_' || lpad(row_number() OVER (ORDER BY created_at, id)::text, 10, '0') FROM public.agent_runs
UNION ALL SELECT 'candidate', candidate_id, 'CANDIDATE_ID_' || lpad(row_number() OVER (ORDER BY created_at, candidate_id)::text, 10, '0') FROM public.candidate
UNION ALL SELECT 'candidate_cv', id_cv, 'CANDIDATE_CV_ID_' || lpad(row_number() OVER (ORDER BY uploaded_at, id_cv)::text, 10, '0') FROM public.candidate_cv
UNION ALL SELECT 'candidate_education', id, 'CANDIDATE_EDUCATION_ID_' || lpad(row_number() OVER (ORDER BY id)::text, 10, '0') FROM public.candidate_education
UNION ALL SELECT 'candidate_experience', id, 'CANDIDATE_EXPERIENCE_ID_' || lpad(row_number() OVER (ORDER BY id)::text, 10, '0') FROM public.candidate_experience
UNION ALL SELECT 'candidate_skill', id, 'CANDIDATE_SKILL_ID_' || lpad(row_number() OVER (ORDER BY id)::text, 10, '0') FROM public.candidate_skill
UNION ALL SELECT 'conversation_handoffs', id, 'CONVERSATION_HANDOFFS_ID_' || lpad(row_number() OVER (ORDER BY created_at, id)::text, 10, '0') FROM public.conversation_handoffs
UNION ALL SELECT 'conversations', id, 'CONVERSATIONS_ID_' || lpad(row_number() OVER (ORDER BY created_at, id)::text, 10, '0') FROM public.conversations
UNION ALL SELECT 'customers', id, 'CUSTOMERS_ID_' || lpad(row_number() OVER (ORDER BY created_at, id)::text, 10, '0') FROM public.customers
UNION ALL SELECT 'employees', id, 'EMPLOYEES_ID_' || lpad(row_number() OVER (ORDER BY created_at, id)::text, 10, '0') FROM public.employees
UNION ALL SELECT 'interview_appointments', id, 'INTERVIEW_APPOINTMENTS_ID_' || lpad(row_number() OVER (ORDER BY created_at, id)::text, 10, '0') FROM public.interview_appointments
UNION ALL SELECT 'job_applications', id, 'JOB_APPLICATIONS_ID_' || lpad(row_number() OVER (ORDER BY created_at, id)::text, 10, '0') FROM public.job_applications
UNION ALL SELECT 'knowledge_chunks', id, 'KNOWLEDGE_CHUNKS_ID_' || lpad(row_number() OVER (ORDER BY created_at, id)::text, 10, '0') FROM public.knowledge_chunks
UNION ALL SELECT 'knowledge_documents', id, 'KNOWLEDGE_DOCUMENTS_ID_' || lpad(row_number() OVER (ORDER BY created_at, id)::text, 10, '0') FROM public.knowledge_documents
UNION ALL SELECT 'message_attachments', id, 'MESSAGE_ATTACHMENTS_ID_' || lpad(row_number() OVER (ORDER BY created_at, id)::text, 10, '0') FROM public.message_attachments
UNION ALL SELECT 'messages', id, 'MESSAGES_ID_' || lpad(row_number() OVER (ORDER BY created_at, id)::text, 10, '0') FROM public.messages;

-- Bo FK truoc khi doi kieu cot. Ten constraint duoc doc tu catalog de migration
-- khong phu thuoc vao ten mac dinh cua PostgreSQL.
DO $$
DECLARE r record;
BEGIN
  FOR r IN
    SELECT conrelid::regclass AS tbl, conname
    FROM pg_constraint
    WHERE contype = 'f' AND connamespace = 'public'::regnamespace
  LOOP
    EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', r.tbl, r.conname);
  END LOOP;
END $$;

-- Bo default UUID, sau do doi tat ca cot tham gia quan he sang TEXT.
ALTER TABLE public.agent_run_steps ALTER COLUMN id DROP DEFAULT;
ALTER TABLE public.agent_runs ALTER COLUMN id DROP DEFAULT;
ALTER TABLE public.candidate ALTER COLUMN candidate_id DROP DEFAULT;
ALTER TABLE public.candidate_cv ALTER COLUMN id_cv DROP DEFAULT;
ALTER TABLE public.candidate_education ALTER COLUMN id DROP DEFAULT;
ALTER TABLE public.candidate_experience ALTER COLUMN id DROP DEFAULT;
ALTER TABLE public.candidate_skill ALTER COLUMN id DROP DEFAULT;
ALTER TABLE public.conversation_handoffs ALTER COLUMN id DROP DEFAULT;
ALTER TABLE public.conversations ALTER COLUMN id DROP DEFAULT;
ALTER TABLE public.customers ALTER COLUMN id DROP DEFAULT;
ALTER TABLE public.employees ALTER COLUMN id DROP DEFAULT;
ALTER TABLE public.interview_appointments ALTER COLUMN id DROP DEFAULT;
ALTER TABLE public.job_applications ALTER COLUMN id DROP DEFAULT;
ALTER TABLE public.knowledge_chunks ALTER COLUMN id DROP DEFAULT;
ALTER TABLE public.knowledge_documents ALTER COLUMN id DROP DEFAULT;
ALTER TABLE public.message_attachments ALTER COLUMN id DROP DEFAULT;
ALTER TABLE public.messages ALTER COLUMN id DROP DEFAULT;

DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT * FROM (VALUES
    ('agent_run_steps','id'),('agent_run_steps','agent_run_id'),
    ('agent_runs','id'),('agent_runs','conversation_id'),('agent_runs','user_message_id'),('agent_runs','assistant_message_id'),
    ('candidate','candidate_id'),('candidate_cv','id_cv'),('candidate_cv','candidate_id'),
    ('candidate_education','id'),('candidate_education','id_cv'),
    ('candidate_experience','id'),('candidate_experience','id_cv'),
    ('candidate_skill','id'),('candidate_skill','id_cv'),
    ('conversation_contexts','conversation_id'),
    ('conversation_handoffs','id'),('conversation_handoffs','conversation_id'),('conversation_handoffs','claimed_by_employee_id'),
    ('conversations','id'),('conversations','customer_id'),('conversations','assigned_employee_id'),
    ('customers','id'),('employees','id'),
    ('interview_appointments','id'),('interview_appointments','customer_id'),('interview_appointments','conversation_id'),('interview_appointments','created_by_employee_id'),
    ('job_applications','id'),('job_applications','customer_id'),('job_applications','assigned_employee_id'),
    ('knowledge_chunks','id'),('knowledge_chunks','document_id'),('knowledge_documents','id'),
    ('message_attachments','id'),('message_attachments','message_id'),
    ('messages','id'),('messages','conversation_id')
  ) AS v(tbl,col)
  LOOP
    EXECUTE format('ALTER TABLE public.%I ALTER COLUMN %I TYPE text USING %I::text', r.tbl, r.col, r.col);
  END LOOP;
END $$;

-- Doi PK.
UPDATE public.agent_run_steps t SET id=m.new_id FROM id_map m WHERE m.table_name='agent_run_steps' AND t.id=m.old_id::text;
UPDATE public.agent_runs t SET id=m.new_id FROM id_map m WHERE m.table_name='agent_runs' AND t.id=m.old_id::text;
UPDATE public.candidate t SET candidate_id=m.new_id FROM id_map m WHERE m.table_name='candidate' AND t.candidate_id=m.old_id::text;
UPDATE public.candidate_cv t SET id_cv=m.new_id FROM id_map m WHERE m.table_name='candidate_cv' AND t.id_cv=m.old_id::text;
UPDATE public.candidate_education t SET id=m.new_id FROM id_map m WHERE m.table_name='candidate_education' AND t.id=m.old_id::text;
UPDATE public.candidate_experience t SET id=m.new_id FROM id_map m WHERE m.table_name='candidate_experience' AND t.id=m.old_id::text;
UPDATE public.candidate_skill t SET id=m.new_id FROM id_map m WHERE m.table_name='candidate_skill' AND t.id=m.old_id::text;
UPDATE public.conversation_handoffs t SET id=m.new_id FROM id_map m WHERE m.table_name='conversation_handoffs' AND t.id=m.old_id::text;
UPDATE public.conversations t SET id=m.new_id FROM id_map m WHERE m.table_name='conversations' AND t.id=m.old_id::text;
UPDATE public.customers t SET id=m.new_id FROM id_map m WHERE m.table_name='customers' AND t.id=m.old_id::text;
UPDATE public.employees t SET id=m.new_id FROM id_map m WHERE m.table_name='employees' AND t.id=m.old_id::text;
UPDATE public.interview_appointments t SET id=m.new_id FROM id_map m WHERE m.table_name='interview_appointments' AND t.id=m.old_id::text;
UPDATE public.job_applications t SET id=m.new_id FROM id_map m WHERE m.table_name='job_applications' AND t.id=m.old_id::text;
UPDATE public.knowledge_chunks t SET id=m.new_id FROM id_map m WHERE m.table_name='knowledge_chunks' AND t.id=m.old_id::text;
UPDATE public.knowledge_documents t SET id=m.new_id FROM id_map m WHERE m.table_name='knowledge_documents' AND t.id=m.old_id::text;
UPDATE public.message_attachments t SET id=m.new_id FROM id_map m WHERE m.table_name='message_attachments' AND t.id=m.old_id::text;
UPDATE public.messages t SET id=m.new_id FROM id_map m WHERE m.table_name='messages' AND t.id=m.old_id::text;

-- Doi FK dua tren map cua bang cha.
UPDATE public.agent_run_steps t SET agent_run_id=m.new_id FROM id_map m WHERE m.table_name='agent_runs' AND t.agent_run_id=m.old_id::text;
UPDATE public.agent_runs t SET conversation_id=m.new_id FROM id_map m WHERE m.table_name='conversations' AND t.conversation_id=m.old_id::text;
UPDATE public.agent_runs t SET user_message_id=m.new_id FROM id_map m WHERE m.table_name='messages' AND t.user_message_id=m.old_id::text;
UPDATE public.agent_runs t SET assistant_message_id=m.new_id FROM id_map m WHERE m.table_name='messages' AND t.assistant_message_id=m.old_id::text;
UPDATE public.candidate_cv t SET candidate_id=m.new_id FROM id_map m WHERE m.table_name='candidate' AND t.candidate_id=m.old_id::text;
UPDATE public.candidate_education t SET id_cv=m.new_id FROM id_map m WHERE m.table_name='candidate_cv' AND t.id_cv=m.old_id::text;
UPDATE public.candidate_experience t SET id_cv=m.new_id FROM id_map m WHERE m.table_name='candidate_cv' AND t.id_cv=m.old_id::text;
UPDATE public.candidate_skill t SET id_cv=m.new_id FROM id_map m WHERE m.table_name='candidate_cv' AND t.id_cv=m.old_id::text;
UPDATE public.conversation_contexts t SET conversation_id=m.new_id FROM id_map m WHERE m.table_name='conversations' AND t.conversation_id=m.old_id::text;
UPDATE public.conversation_handoffs t SET conversation_id=m.new_id FROM id_map m WHERE m.table_name='conversations' AND t.conversation_id=m.old_id::text;
UPDATE public.conversation_handoffs t SET claimed_by_employee_id=m.new_id FROM id_map m WHERE m.table_name='employees' AND t.claimed_by_employee_id=m.old_id::text;
UPDATE public.conversations t SET customer_id=m.new_id FROM id_map m WHERE m.table_name='customers' AND t.customer_id=m.old_id::text;
UPDATE public.conversations t SET assigned_employee_id=m.new_id FROM id_map m WHERE m.table_name='employees' AND t.assigned_employee_id=m.old_id::text;
UPDATE public.interview_appointments t SET customer_id=m.new_id FROM id_map m WHERE m.table_name='customers' AND t.customer_id=m.old_id::text;
UPDATE public.interview_appointments t SET conversation_id=m.new_id FROM id_map m WHERE m.table_name='conversations' AND t.conversation_id=m.old_id::text;
UPDATE public.interview_appointments t SET created_by_employee_id=m.new_id FROM id_map m WHERE m.table_name='employees' AND t.created_by_employee_id=m.old_id::text;
UPDATE public.job_applications t SET customer_id=m.new_id FROM id_map m WHERE m.table_name='customers' AND t.customer_id=m.old_id::text;
UPDATE public.job_applications t SET assigned_employee_id=m.new_id FROM id_map m WHERE m.table_name='employees' AND t.assigned_employee_id=m.old_id::text;
UPDATE public.knowledge_chunks t SET document_id=m.new_id FROM id_map m WHERE m.table_name='knowledge_documents' AND t.document_id=m.old_id::text;
UPDATE public.message_attachments t SET message_id=m.new_id FROM id_map m WHERE m.table_name='messages' AND t.message_id=m.old_id::text;
UPDATE public.messages t SET conversation_id=m.new_id FROM id_map m WHERE m.table_name='conversations' AND t.conversation_id=m.old_id::text;

CREATE OR REPLACE FUNCTION public.next_readable_id(prefix text, seq regclass)
RETURNS text LANGUAGE sql VOLATILE AS $$
  SELECT upper(prefix) || '_ID_' || lpad(nextval(seq)::text, 10, '0')
$$;

-- RPC hep de service co the dat truoc ID CV truoc khi upload file len R2.
-- Chi service_role duoc phep goi; frontend khong duoc cap quyen.
CREATE OR REPLACE FUNCTION public.reserve_readable_id(table_key text)
RETURNS text LANGUAGE plpgsql VOLATILE AS $$
BEGIN
  IF table_key = 'candidate_cv' THEN
    RETURN public.next_readable_id('CANDIDATE_CV', 'public.candidate_cv_id_seq');
  END IF;
  RAISE EXCEPTION 'Unsupported table_key: %', table_key;
END $$;
REVOKE ALL ON FUNCTION public.reserve_readable_id(text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.reserve_readable_id(text) TO service_role;

-- Sequence cua moi bang tiep tuc sau ID lon nhat da migrate.
CREATE SEQUENCE public.agent_run_steps_id_seq; SELECT setval('public.agent_run_steps_id_seq', greatest((SELECT count(*) FROM public.agent_run_steps),1), (SELECT count(*)>0 FROM public.agent_run_steps));
CREATE SEQUENCE public.agent_runs_id_seq; SELECT setval('public.agent_runs_id_seq', greatest((SELECT count(*) FROM public.agent_runs),1), (SELECT count(*)>0 FROM public.agent_runs));
CREATE SEQUENCE public.candidate_id_seq; SELECT setval('public.candidate_id_seq', greatest((SELECT count(*) FROM public.candidate),1), (SELECT count(*)>0 FROM public.candidate));
CREATE SEQUENCE public.candidate_cv_id_seq; SELECT setval('public.candidate_cv_id_seq', greatest((SELECT count(*) FROM public.candidate_cv),1), (SELECT count(*)>0 FROM public.candidate_cv));
CREATE SEQUENCE public.candidate_education_id_seq; SELECT setval('public.candidate_education_id_seq', greatest((SELECT count(*) FROM public.candidate_education),1), (SELECT count(*)>0 FROM public.candidate_education));
CREATE SEQUENCE public.candidate_experience_id_seq; SELECT setval('public.candidate_experience_id_seq', greatest((SELECT count(*) FROM public.candidate_experience),1), (SELECT count(*)>0 FROM public.candidate_experience));
CREATE SEQUENCE public.candidate_skill_id_seq; SELECT setval('public.candidate_skill_id_seq', greatest((SELECT count(*) FROM public.candidate_skill),1), (SELECT count(*)>0 FROM public.candidate_skill));
CREATE SEQUENCE public.conversation_handoffs_id_seq; SELECT setval('public.conversation_handoffs_id_seq', greatest((SELECT count(*) FROM public.conversation_handoffs),1), (SELECT count(*)>0 FROM public.conversation_handoffs));
CREATE SEQUENCE public.conversations_id_seq; SELECT setval('public.conversations_id_seq', greatest((SELECT count(*) FROM public.conversations),1), (SELECT count(*)>0 FROM public.conversations));
CREATE SEQUENCE public.customers_id_seq; SELECT setval('public.customers_id_seq', greatest((SELECT count(*) FROM public.customers),1), (SELECT count(*)>0 FROM public.customers));
CREATE SEQUENCE public.employees_id_seq; SELECT setval('public.employees_id_seq', greatest((SELECT count(*) FROM public.employees),1), (SELECT count(*)>0 FROM public.employees));
CREATE SEQUENCE public.interview_appointments_id_seq; SELECT setval('public.interview_appointments_id_seq', greatest((SELECT count(*) FROM public.interview_appointments),1), (SELECT count(*)>0 FROM public.interview_appointments));
CREATE SEQUENCE public.job_applications_id_seq; SELECT setval('public.job_applications_id_seq', greatest((SELECT count(*) FROM public.job_applications),1), (SELECT count(*)>0 FROM public.job_applications));
CREATE SEQUENCE public.knowledge_chunks_id_seq; SELECT setval('public.knowledge_chunks_id_seq', greatest((SELECT count(*) FROM public.knowledge_chunks),1), (SELECT count(*)>0 FROM public.knowledge_chunks));
CREATE SEQUENCE public.knowledge_documents_id_seq; SELECT setval('public.knowledge_documents_id_seq', greatest((SELECT count(*) FROM public.knowledge_documents),1), (SELECT count(*)>0 FROM public.knowledge_documents));
CREATE SEQUENCE public.message_attachments_id_seq; SELECT setval('public.message_attachments_id_seq', greatest((SELECT count(*) FROM public.message_attachments),1), (SELECT count(*)>0 FROM public.message_attachments));
CREATE SEQUENCE public.messages_id_seq; SELECT setval('public.messages_id_seq', greatest((SELECT count(*) FROM public.messages),1), (SELECT count(*)>0 FROM public.messages));

REVOKE ALL ON FUNCTION public.next_readable_id(text, regclass) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.next_readable_id(text, regclass) TO service_role;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO service_role;

ALTER TABLE public.agent_run_steps ALTER COLUMN id SET DEFAULT public.next_readable_id('AGENT_RUN_STEPS','public.agent_run_steps_id_seq');
ALTER TABLE public.agent_runs ALTER COLUMN id SET DEFAULT public.next_readable_id('AGENT_RUNS','public.agent_runs_id_seq');
ALTER TABLE public.candidate ALTER COLUMN candidate_id SET DEFAULT public.next_readable_id('CANDIDATE','public.candidate_id_seq');
ALTER TABLE public.candidate_cv ALTER COLUMN id_cv SET DEFAULT public.next_readable_id('CANDIDATE_CV','public.candidate_cv_id_seq');
ALTER TABLE public.candidate_education ALTER COLUMN id SET DEFAULT public.next_readable_id('CANDIDATE_EDUCATION','public.candidate_education_id_seq');
ALTER TABLE public.candidate_experience ALTER COLUMN id SET DEFAULT public.next_readable_id('CANDIDATE_EXPERIENCE','public.candidate_experience_id_seq');
ALTER TABLE public.candidate_skill ALTER COLUMN id SET DEFAULT public.next_readable_id('CANDIDATE_SKILL','public.candidate_skill_id_seq');
ALTER TABLE public.conversation_handoffs ALTER COLUMN id SET DEFAULT public.next_readable_id('CONVERSATION_HANDOFFS','public.conversation_handoffs_id_seq');
ALTER TABLE public.conversations ALTER COLUMN id SET DEFAULT public.next_readable_id('CONVERSATIONS','public.conversations_id_seq');
ALTER TABLE public.customers ALTER COLUMN id SET DEFAULT public.next_readable_id('CUSTOMERS','public.customers_id_seq');
ALTER TABLE public.employees ALTER COLUMN id SET DEFAULT public.next_readable_id('EMPLOYEES','public.employees_id_seq');
ALTER TABLE public.interview_appointments ALTER COLUMN id SET DEFAULT public.next_readable_id('INTERVIEW_APPOINTMENTS','public.interview_appointments_id_seq');
ALTER TABLE public.job_applications ALTER COLUMN id SET DEFAULT public.next_readable_id('JOB_APPLICATIONS','public.job_applications_id_seq');
ALTER TABLE public.knowledge_chunks ALTER COLUMN id SET DEFAULT public.next_readable_id('KNOWLEDGE_CHUNKS','public.knowledge_chunks_id_seq');
ALTER TABLE public.knowledge_documents ALTER COLUMN id SET DEFAULT public.next_readable_id('KNOWLEDGE_DOCUMENTS','public.knowledge_documents_id_seq');
ALTER TABLE public.message_attachments ALTER COLUMN id SET DEFAULT public.next_readable_id('MESSAGE_ATTACHMENTS','public.message_attachments_id_seq');
ALTER TABLE public.messages ALTER COLUMN id SET DEFAULT public.next_readable_id('MESSAGES','public.messages_id_seq');

-- Khoi phuc FK voi dung quy tac xoa cu.
ALTER TABLE public.agent_run_steps ADD CONSTRAINT agent_run_steps_agent_run_id_fkey FOREIGN KEY(agent_run_id) REFERENCES public.agent_runs(id) ON DELETE CASCADE;
ALTER TABLE public.agent_runs ADD CONSTRAINT agent_runs_conversation_id_fkey FOREIGN KEY(conversation_id) REFERENCES public.conversations(id) ON DELETE CASCADE;
ALTER TABLE public.agent_runs ADD CONSTRAINT agent_runs_user_message_id_fkey FOREIGN KEY(user_message_id) REFERENCES public.messages(id) ON DELETE SET NULL;
ALTER TABLE public.agent_runs ADD CONSTRAINT agent_runs_assistant_message_id_fkey FOREIGN KEY(assistant_message_id) REFERENCES public.messages(id) ON DELETE SET NULL;
ALTER TABLE public.candidate_cv ADD CONSTRAINT candidate_cv_candidate_id_fkey FOREIGN KEY(candidate_id) REFERENCES public.candidate(candidate_id) ON DELETE CASCADE;
ALTER TABLE public.candidate_education ADD CONSTRAINT candidate_education_id_cv_fkey FOREIGN KEY(id_cv) REFERENCES public.candidate_cv(id_cv) ON DELETE CASCADE;
ALTER TABLE public.candidate_experience ADD CONSTRAINT candidate_experience_id_cv_fkey FOREIGN KEY(id_cv) REFERENCES public.candidate_cv(id_cv) ON DELETE CASCADE;
ALTER TABLE public.candidate_skill ADD CONSTRAINT candidate_skill_id_cv_fkey FOREIGN KEY(id_cv) REFERENCES public.candidate_cv(id_cv) ON DELETE CASCADE;
ALTER TABLE public.conversation_contexts ADD CONSTRAINT conversation_contexts_conversation_id_fkey FOREIGN KEY(conversation_id) REFERENCES public.conversations(id) ON DELETE CASCADE;
ALTER TABLE public.conversation_handoffs ADD CONSTRAINT conversation_handoffs_conversation_id_fkey FOREIGN KEY(conversation_id) REFERENCES public.conversations(id) ON DELETE CASCADE;
ALTER TABLE public.conversation_handoffs ADD CONSTRAINT conversation_handoffs_claimed_by_employee_id_fkey FOREIGN KEY(claimed_by_employee_id) REFERENCES public.employees(id) ON DELETE SET NULL;
ALTER TABLE public.conversations ADD CONSTRAINT conversations_customer_id_fkey FOREIGN KEY(customer_id) REFERENCES public.customers(id) ON DELETE CASCADE;
ALTER TABLE public.conversations ADD CONSTRAINT conversations_assigned_employee_id_fkey FOREIGN KEY(assigned_employee_id) REFERENCES public.employees(id) ON DELETE SET NULL;
ALTER TABLE public.interview_appointments ADD CONSTRAINT interview_appointments_customer_id_fkey FOREIGN KEY(customer_id) REFERENCES public.customers(id) ON DELETE CASCADE;
ALTER TABLE public.interview_appointments ADD CONSTRAINT interview_appointments_conversation_id_fkey FOREIGN KEY(conversation_id) REFERENCES public.conversations(id) ON DELETE SET NULL;
ALTER TABLE public.interview_appointments ADD CONSTRAINT interview_appointments_created_by_employee_id_fkey FOREIGN KEY(created_by_employee_id) REFERENCES public.employees(id) ON DELETE SET NULL;
ALTER TABLE public.job_applications ADD CONSTRAINT job_applications_customer_id_fkey FOREIGN KEY(customer_id) REFERENCES public.customers(id) ON DELETE SET NULL;
ALTER TABLE public.job_applications ADD CONSTRAINT job_applications_assigned_employee_id_fkey FOREIGN KEY(assigned_employee_id) REFERENCES public.employees(id) ON DELETE SET NULL;
ALTER TABLE public.knowledge_chunks ADD CONSTRAINT knowledge_chunks_document_id_fkey FOREIGN KEY(document_id) REFERENCES public.knowledge_documents(id) ON DELETE CASCADE;
ALTER TABLE public.message_attachments ADD CONSTRAINT message_attachments_message_id_fkey FOREIGN KEY(message_id) REFERENCES public.messages(id) ON DELETE CASCADE;
ALTER TABLE public.messages ADD CONSTRAINT messages_conversation_id_fkey FOREIGN KEY(conversation_id) REFERENCES public.conversations(id) ON DELETE CASCADE;

CREATE VIEW public.agent_conversation_context WITH (security_invoker=true) AS
SELECT c.id AS conversation_id, c.customer_id, c.platform, c.workflow_step,
       c.status AS conversation_status, cu.full_name, cu.preferred_company,
       cu.other_company_name, cu.date_of_birth, cu.birth_year, cu.education_level,
       cu.preferred_shift, cu.interview_available_at, cu.interview_availability_note,
       cc.confirmed_preferred_company, cc.confirmed_full_name,
       cc.confirmed_date_of_birth, cc.confirmed_education_level,
       cc.confirmed_preferred_shift, cc.confirmed_interview_availability,
       cc.explained_salary, cc.explained_work_schedule,
       cc.explained_new_hire_bonus, cc.explained_minimum_requirements,
       cc.explained_required_documents, cc.current_action, cc.missing_fields,
       cc.requested_rag_topics, cc.context_snapshot, cc.updated_at
FROM public.conversations c
JOIN public.customers cu ON cu.id=c.customer_id
JOIN public.conversation_contexts cc ON cc.conversation_id=c.id;

CREATE OR REPLACE FUNCTION public.match_knowledge_chunks(
    query_embedding vector(768), match_threshold double precision DEFAULT 0.2,
    match_count integer DEFAULT 5, filter_company text DEFAULT 'all')
RETURNS TABLE(id text, document_id text, chunk_id varchar, chunk_content text, metadata jsonb, similarity double precision)
LANGUAGE sql STABLE AS $$
  SELECT kc.id, kc.document_id, kc.chunk_id, kc.chunk_content, kc.metadata,
         (1-(kc.embedding <=> query_embedding))::double precision
  FROM public.knowledge_chunks kc
  JOIN public.knowledge_documents kd ON kd.id=kc.document_id
  WHERE kc.embedding IS NOT NULL
    AND (filter_company='all' OR kd.company=filter_company OR kd.company='all')
    AND 1-(kc.embedding <=> query_embedding) >= match_threshold
  ORDER BY kc.embedding <=> query_embedding
  LIMIT greatest(match_count,0)
$$;

COMMIT;
