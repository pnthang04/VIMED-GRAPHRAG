# ViMed-GraphRAG

ViMed là trợ lý hỏi đáp y khoa tiếng Việt đang phát triển. Người dùng có thể hỏi thông tin sức khỏe, quản lý nguồn tham khảo theo workspace và tra cứu tài liệu bằng PostgreSQL/pgvector.

Thông tin chỉ để tham khảo, không thay thế bác sĩ. Khi có dấu hiệu cấp cứu, gọi 115.

## Chạy ứng dụng

Yêu cầu Docker và Docker Compose v2. Trên máy thiếu tài nguyên, thực hiện build và test trong CI.

1. Sao chép `.env.example` thành `.env` và điền mật khẩu cơ sở dữ liệu, API key nội bộ và API key nhà cung cấp mô hình. Mật khẩu DB dùng ký tự an toàn trong URL.
2. Chạy `docker compose up --build -d`.
3. Mở giao diện Chainlit tại http://127.0.0.1:8510. API và Swagger tại http://127.0.0.1:8508/docs.
4. Dừng bằng `docker compose down`. Dữ liệu DB và tệp upload được lưu trong volume.

## Cấu hình

| Biến | Ý nghĩa |
| --- | --- |
| `DB_PASSWORD` | Mật khẩu PostgreSQL bắt buộc trong Compose |
| `DATABASE_URL` | URL PostgreSQL khi chạy backend độc lập |
| `API_KEY` | Khóa API nội bộ, truyền qua header `X-API-Key`; bỏ trống chỉ dùng cá nhân |
| `WORKSPACE_ID` | Workspace mặc định của giao diện |
| `CHATBOT_API_URL` | URL backend từ server Chainlit |
| `OPENROUTER_BASE_URL`, `OPENROUTER_API_KEY` | Nhà cung cấp tương thích OpenAI |
| `CHAT_AGENT_MODEL_NAME`, `EMBEDDING_MODEL_NAME`, `RERANK_MODEL_NAME` | Tên mô hình chat, embedding 1536 chiều và reranker |
| `TAVILY_API_KEY` | Tìm kiếm web y khoa tùy chọn |
| `CORS_ORIGINS` | Danh sách origin phân cách dấu phẩy |
| `MAX_UPLOAD_BYTES` | Giới hạn kích thước tệp, mặc định 10 MiB |
| `UPLOAD_DIR` | Đường dẫn lưu tệp trên backend |

Chainlit gửi API key từ server đến backend. Hai cổng host chỉ bind loopback; không triển khai công khai giao diện khi chưa có xác thực người dùng. Không nhập dữ liệu bệnh nhân. Nội dung câu hỏi và đoạn tài liệu dùng để embedding/rerank/chat có thể được gửi tới nhà cung cấp đã cấu hình.

## API

Các API phiên bản 1 yêu cầu header `X-API-Key` khi cấu hình `API_KEY`.

| Method và đường dẫn | Dữ liệu |
| --- | --- |
| GET `/health` | Kiểm tra tiến trình |
| POST `/api/v1/workspaces` | JSON `{"workspace_id":"demo"}` |
| GET `/api/v1/workspaces` | Danh sách workspace |
| POST `/api/v1/workspaces/demo/knowledge` | JSON `{"type":"text","title":"Ví dụ","content":"Tài liệu minh họa"}` hoặc multipart `type=document`, `title`, `file` |
| GET `/api/v1/workspaces/demo/knowledge` | Danh sách và trạng thái nạp |
| POST `/api/v1/chat` | JSON `{"workspace_id":"demo","message":"Tài liệu nói gì?","route":"knowledge"}` |
| POST `/api/v1/chat/stream` | Cùng JSON, trả SSE gồm token, done hoặc error |

Swagger mô tả thêm API FAQ, cấu hình, hội thoại và câu hỏi gợi ý. Tệp hỗ trợ gồm TXT/CSV UTF-8, PDF có text, DOCX, XLSX. Tệp tài liệu được xử lý nền; kiểm tra trạng thái ready trước khi hỏi. Route auto sử dụng kết hợp FAQ và tài liệu. Có thể chọn chat, faq, knowledge, hybrid hoặc web_search.

## Kiểm thử

Workflow CI chạy trên push mọi nhánh và pull request, gồm Ruff, pytest offline, kiểm tra PostgreSQL/pgvector và smoke Docker Compose với mô hình giả lập. Smoke kiểm tra workspace, nạp nội dung, truy xuất, chat thường, streaming và HTTP giao diện; dùng nội dung tự tạo, không cần khóa thật.

Trên môi trường đã có thư viện, chạy `python -m pytest tests -m "not integration"` từ thư mục backend. Test integration yêu cầu PostgreSQL dùng cho kiểm thử và biến `TEST_DATABASE_URL`; chạy `python -m pytest tests -m integration`. CI smoke sử dụng `compose.smoke.yml` và `ci/smoke.py`.

## Hiện trạng và hạn chế

- Chưa xác nhận chất lượng câu trả lời y khoa, độ chính xác nguồn hoặc đánh giá lâm sàng. Dữ liệu smoke là ví dụ minh họa kỹ thuật.
- GraphRAG, trích thực thể, kiểm chứng, huấn luyện và đánh giá ở đợt sau. Mã nghiên cứu lưu tại [research/](research/README.md), chưa chạy được độc lập.
- Chưa có OCR cho PDF scan, phân quyền từng người dùng, hay kiểm chứng nguồn tự động. Workspace tách dữ liệu truy xuất nhưng một API key có quyền toàn bộ workspace.
- Docker build, test tích hợp và smoke chưa được chạy trên máy hiện tại; chờ CI xác nhận.

## Nguồn gốc mã

Backend và frontend được chuyển từ dự án chatbot APIChatbotLang của nhóm, sửa cho miền y khoa. Mã và dữ liệu nguồn tại `_source/` được giữ ngoài Git. Phần nghiên cứu có các thành phần liên quan GFM-RAG cần xác nhận nguồn và giấy phép.
