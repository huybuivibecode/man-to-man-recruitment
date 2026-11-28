# Man To Man Recruitment Agent

Ứng dụng hỗ trợ tư vấn tuyển dụng, quản lý hội thoại và hồ sơ ứng viên, xử lý CV gửi qua Gmail. FastAPI phục vụ cả giao diện web và API trên cùng một cổng.

## Yêu cầu

- Python 3.12 và Git.
- Một project Supabase đã có dữ liệu và vector của kho tri thức, cùng khóa Gemini để tạo embedding cho truy vấn RAG.
- Nếu dùng Gmail, cần thông tin OAuth, refresh token và một bucket Cloudflare R2 để lưu CV.

## Cài đặt

Từ thư mục bạn muốn lưu dự án, chạy các lệnh sau. Repository là private, vì vậy tài khoản GitHub của bạn cần quyền truy cập.

```powershell
git clone https://github.com/huybuivibecode/man-to-man-recruitment.git
cd man-to-man-recruitment\AI_service
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Trên Linux hoặc macOS, dùng `.venv/bin/python` và `cp .env.example .env`.

### Cấu hình

Điền các giá trị sau trong `AI_service/.env`. Khi triển khai trên máy chủ, lưu chúng trong mục quản lý biến môi trường của nền tảng.

| Biến | Giá trị |
| --- | --- |
| `APP_AUTH_SECRET` | Chuỗi ngẫu nhiên riêng của môi trường, ít nhất 32 ký tự. |
| `SUPABASE_URL` | URL project Supabase. |
| `SUPABASE_SERVICE_ROLE_KEY` | Khóa dành cho backend của project Supabase. |
| `GEMINI_API_KEY` | Khóa Gemini cho embedding và sinh phản hồi mặc định. |
| `APP_HOST`, `APP_PORT` | Dùng `127.0.0.1` và `8000` để thử cục bộ. Trên máy chủ, dùng `0.0.0.0` và cổng được cấp. |

Để tạo `APP_AUTH_SECRET`, chạy `python -c "import secrets; print(secrets.token_urlsafe(48))"` và lưu kết quả vào cấu hình môi trường.

### Chuẩn bị Supabase và tài khoản

1. Với project Supabase mới, chạy `AI_service/app/database/schema.sql` trong SQL Editor. Áp dụng các tệp SQL trong `AI_service/app/database/migrations/` theo thứ tự tên tệp. Với cơ sở dữ liệu đã triển khai, đối chiếu các migration đã áp dụng trước khi chạy thêm.
2. Tạo bản ghi trong bảng `public.employees` từ Supabase Table Editor. Điền `full_name`, `email`, `username`, `role`, `status=active`, `is_ai=false` và `password_hash`. Có thể tạo hash bằng lệnh dưới đây từ thư mục `AI_service`. Lệnh hỏi mật khẩu qua terminal.

```powershell
.\.venv\Scripts\python.exe -c "from getpass import getpass; from app.services.auth_service import hash_password; print(hash_password(getpass('Mat khau: ')))"
```

3. Kiểm tra project được cấu hình có các đoạn tri thức và vector trong `public.knowledge_chunks`. Khi chạy, app truy xuất dữ liệu trực tiếp từ Supabase. Bộ cài sử dụng kho tri thức đã được nạp sẵn.

### Chạy ứng dụng

```powershell
.\.venv\Scripts\python.exe -m app.cli serve
```

Mở [trang đăng nhập](http://127.0.0.1:8000/ui/login.html). Có thể kiểm tra máy chủ qua [Health](http://127.0.0.1:8000/health) và xem [tài liệu API](http://127.0.0.1:8000/docs). Khi triển khai, đặt thư mục làm việc là `AI_service` và dùng lệnh `python -m app.cli serve` sau khi cài dependencies.

## Sử dụng

- **recruiter** có thể vào Tin nhắn, Console tư vấn viên, Ứng viên và Email để theo dõi và xử lý hồ sơ.
- **tester** có thể vào Trace Lab để thử hội thoại và xem quá trình Agent xử lý, hoặc vào Knowledge để làm việc với kho tri thức.
- **admin** có quyền truy cập các màn hình của cả hai vai trò.

Nếu dùng Gmail, điền `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` và các biến `R2_*`. Chạy `python scripts/create_gmail_refresh_token.py <đường-dẫn-tệp-OAuth-JSON>` từ `AI_service` bằng Python của môi trường ảo để tạo token. Khi deploy, cấp token dưới dạng tệp bí mật và đặt `GMAIL_TOKEN_PATH` đến đường dẫn tệp đó. Sau khi đăng nhập, vào **Email → Đồng bộ CV mới** để xử lý thư chưa đọc có CV phù hợp.

Nếu kết nối Facebook Messenger, cấu hình các biến `FACEBOOK_*` và đăng ký endpoint webhook `/api/v1/webhooks/facebook` trên URL HTTPS của ứng dụng.
