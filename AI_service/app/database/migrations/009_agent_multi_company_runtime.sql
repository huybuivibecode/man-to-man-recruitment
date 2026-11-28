-- Runtime integration for the multi-company recruitment agent.

ALTER TABLE public.customers
    DROP CONSTRAINT IF EXISTS customers_preferred_company_check;

INSERT INTO public.recruitment_locations (
    location_code, city, province, district, industrial_zone, address
)
VALUES ('da-nang-hoa-khanh', 'Đà Nẵng', 'Đà Nẵng', 'Liên Chiểu', 'KCN Hòa Khánh', 'KCN Hòa Khánh, Đà Nẵng')
ON CONFLICT (location_code) DO UPDATE SET
    city = EXCLUDED.city,
    province = EXCLUDED.province,
    district = EXCLUDED.district,
    industrial_zone = EXCLUDED.industrial_zone,
    address = EXCLUDED.address,
    updated_at = NOW();

INSERT INTO public.job_openings (company_id, location_id, job_code, job_title, description, status, opened_at)
SELECT c.id, l.id, c.company_code || '-production-da-nang', 'Nhân viên sản xuất',
       'Tuyển dụng nhân viên sản xuất tại KCN Hòa Khánh', 'open', NOW()
FROM public.companies c
CROSS JOIN public.recruitment_locations l
WHERE c.company_code IN ('murata', 'daiwa')
  AND l.location_code = 'da-nang-hoa-khanh'
ON CONFLICT (job_code) DO UPDATE SET
    company_id = EXCLUDED.company_id,
    location_id = EXCLUDED.location_id,
    job_title = EXCLUDED.job_title,
    status = 'open',
    updated_at = NOW();

DROP FUNCTION IF EXISTS public.match_knowledge_chunks(vector, double precision, integer, text);

CREATE FUNCTION public.match_knowledge_chunks(
    query_embedding vector(768),
    match_threshold double precision DEFAULT 0.2,
    match_count integer DEFAULT 5,
    filter_company text DEFAULT 'all',
    filter_company_id text DEFAULT NULL,
    filter_job_opening_id text DEFAULT NULL
)
RETURNS TABLE(
    id text, document_id text, chunk_id varchar, chunk_content text,
    metadata jsonb, similarity double precision, company text,
    company_id text, job_opening_id text
)
LANGUAGE sql STABLE AS $$
  SELECT kc.id, kc.document_id, kc.chunk_id, kc.chunk_content, kc.metadata,
         (1-(kc.embedding <=> query_embedding))::double precision,
         kd.company, kd.company_id, kd.job_opening_id
  FROM public.knowledge_chunks kc
  JOIN public.knowledge_documents kd ON kd.id=kc.document_id
  WHERE kc.embedding IS NOT NULL
    AND (
      kd.scope_type = 'global'
      OR (filter_job_opening_id IS NOT NULL AND kd.job_opening_id = filter_job_opening_id)
      OR (filter_company_id IS NOT NULL AND kd.company_id = filter_company_id AND kd.job_opening_id IS NULL)
      OR (filter_company <> 'all' AND (kd.company = filter_company OR kd.company = 'all'))
      OR (filter_company = 'all' AND filter_company_id IS NULL AND filter_job_opening_id IS NULL)
    )
    AND 1-(kc.embedding <=> query_embedding) >= match_threshold
  ORDER BY kc.embedding <=> query_embedding
  LIMIT greatest(match_count,0)
$$;
