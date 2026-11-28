-- Cho phép lưu cách gọi ca linh hoạt theo từng công ty/công việc.
-- Ví dụ: ca 1, ca 2, ca hành chính, ca ngày, ca đêm, xoay ca, 5 làm 1 nghỉ.
ALTER TABLE public.customers
    DROP CONSTRAINT IF EXISTS customers_preferred_shift_check;

COMMENT ON COLUMN public.customers.preferred_shift IS
    'Nguyện vọng ca làm dạng văn bản tự do, giữ đúng cách ứng viên mô tả; không giới hạn day/night/rotating.';
