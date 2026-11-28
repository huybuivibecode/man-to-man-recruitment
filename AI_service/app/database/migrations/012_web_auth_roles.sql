BEGIN;

ALTER TYPE public.employee_role ADD VALUE IF NOT EXISTS 'tester';

ALTER TABLE public.employees
    ADD COLUMN IF NOT EXISTS username VARCHAR(100);

CREATE UNIQUE INDEX IF NOT EXISTS uq_employees_username_normalized
    ON public.employees (LOWER(username))
    WHERE username IS NOT NULL;

COMMIT;
