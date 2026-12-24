# ViMed-GraphRAG

ViMed là trợ lý hỏi đáp y khoa tiếng Việt đang phát triển. Người dùng có thể hỏi thông tin sức khỏe, quản lý nguồn tham khảo theo workspace và tra cứu tài liệu bằng PostgreSQL/pgvector.

Thông tin chỉ để tham khảo, không thay thế bác sĩ. Khi có dấu hiệu cấp cứu, gọi 115.

## Chạy ứng dụng

Yêu cầu Docker và Docker Compose v2. Trên máy thiếu tài nguyên, thực hiện build và test trong CI.

1. Sao chép `.env.example` thành `.env` và điền mật khẩu cơ sở dữ liệu, API key nội bộ và API key nhà cung cấp mô hình. Mật khẩu DB dùng ký tự an toàn trong URL.
2. Chạy `docker compose config --quiet` để kiểm tra cấu hình, sau đó chạy `docker compose up --build -d` từ thư mục gốc repo.
3. Mở giao diện Chainlit tại http://127.0.0.1:8510. Backend tại http://127.0.0.1:8508, Swagger tại http://127.0.0.1:8508/docs.
4. Dừng bằng `docker compose down`. Dữ liệu DB và tệp upload được lưu trong volume.

## Cấu hình

| Biến | Ý nghĩa |
| --- | --- |
| `DB_PASSWORD` | Mật khẩu PostgreSQL bắt buộc trong Compose |
| `DATABASE_URL` | URL PostgreSQL khi chạy backend độc lập |
| `API_KEY` | Khóa API nội bộ, truyền qua header `X-API-Key`; bỏ trống chỉ dùng cá nhân |
| `WORKSPACE_ID` | Workspace mặc định của giao diện |
| `CHATBOT_API_URL` | URL backend từ server Chainlit |
| `OPENROUTER_BASE_URL`, `OPENROUTER_API_KEY` | Nhà cung cấp có API chat completions, embedding và rerank tương thích với các request của backend |
| `CHAT_AGENT_MODEL_NAME`, `EMBEDDING_MODEL_NAME`, `RERANK_MODEL_NAME` | Tên mô hình chat, embedding 1536 chiều và reranker |
| `TAVILY_API_KEY` | Tìm kiếm web y khoa tùy chọn khi route là `web_search` |
| `CORS_ORIGINS` | Danh sách origin phân cách dấu phẩy, mặc định rỗng, bỏ qua `*` |
| `MAX_UPLOAD_BYTES` | Giới hạn kích thước tệp, mặc định 10 MiB |
| `UPLOAD_DIR` | Đọc ở `workspace_service.py`, Compose đặt `/app/uploads` |
| `TEMPERATURE` | Nhiệt độ mô hình chat, mặc định `0.2` khi chạy backend độc lập |

`backend/app/config.py` đọc biến môi trường tiến trình. Compose truyền các biến được khai báo trong `docker-compose.yml`, sử dụng URL nội bộ `http://backend:8508` cho frontend và cố định cổng container qua lệnh khởi động. `HOST` và `PORT` có trong Settings nhưng lệnh Uvicorn trong Dockerfile dùng tham số cổng và địa chỉ riêng. `FRONTEND_HOST` và `FRONTEND_PORT` được đọc khi chạy `frontend/run.py` độc lập. `TEMPERATURE` dùng mặc định trong Compose hiện tại. Khi chạy backend độc lập, cần xuất biến môi trường trước khi khởi động.

Chainlit gửi API key từ server đến backend. Hai cổng host chỉ bind loopback. Đặt `APP_PASSWORD` và `CHAINLIT_AUTH_SECRET` để bật đăng nhập (một tài khoản dùng chung); để trống thì giao diện không có đăng nhập, không được mở công khai. Khi mở công khai cần thêm HTTPS. Không nhập dữ liệu bệnh nhân. Nội dung câu hỏi và đoạn tài liệu dùng để embedding/rerank/chat có thể được gửi tới nhà cung cấp đã cấu hình. Route `web_search` gửi câu hỏi tới Tavily khi có khóa.

## API

Các API phiên bản 1 yêu cầu header `X-API-Key` khi cấu hình `API_KEY`.

| Method và đường dẫn | Dữ liệu |
| --- | --- |
| GET `/health` | Kiểm tra tiến trình, không truy vấn DB hoặc mô hình |
| POST `/api/v1/workspaces` | JSON `{"workspace_id":"demo"}` |
| GET `/api/v1/workspaces` | Danh sách workspace |
| POST `/api/v1/workspaces/demo/knowledge` | JSON `{"type":"text","title":"Ví dụ","content":"Tài liệu minh họa"}` hoặc multipart `type=document`, `title`, `file` |
| GET `/api/v1/workspaces/demo/knowledge` | Danh sách và trạng thái nạp |
| POST `/api/v1/chat` | JSON `{"workspace_id":"demo","message":"Tài liệu nói gì?","route":"knowledge"}` |
| POST `/api/v1/chat/stream` | Cùng JSON, trả SSE gồm `purpose`, `route`, `token`, `done` hoặc `error` |

Router còn cung cấp API FAQ (`/api/v1/workspaces/{workspace_id}/faqs`), cấu hình (`/config`), hội thoại (`/conversations`) và câu hỏi gợi ý (`/recommend-keywords`) dưới cùng đường dẫn workspace. Xem Swagger để biết các method và schema. Tệp hỗ trợ gồm TXT/CSV UTF-8, PDF có text, DOCX, XLSX. Tệp tài liệu được xử lý nền, kiểm tra trạng thái `ready` trước khi hỏi. Route `auto` mặc định dùng `hybrid`, kết hợp FAQ và tài liệu. Có thể chọn `chat`, `faq`, `knowledge`, `hybrid` hoặc `web_search`. Giao diện Chainlit hiện gửi tin nhắn tới `/api/v1/chat`; quản lý dữ liệu workspace qua API.

## Kiểm thử

Workflow [CI](.github/workflows/ci.yml) chạy trên push mọi nhánh và pull request, gồm các job trên Ubuntu. Push mới trên một nhánh sẽ hủy lần chạy cũ của nhánh đó, trừ main:

- `backend` cài phụ thuộc backend trên Python 3.11, chạy Ruff cho `backend`, `frontend`, `ci`, chạy pytest offline kiểm tra bảo vệ API, CORS và upload, rồi chạy integration với PostgreSQL 16/pgvector 0.8.1 để kiểm tra nạp văn bản, truy xuất vector và cách ly dữ liệu giữa workspace. Job này cũng chạy `tests/graph` với PostgreSQL.
- `smoke` build hai image Dockerfile (có cache), khởi động stack với `compose.smoke.yml` và chạy `ci/smoke.py`. Script kiểm tra từ chối request thiếu API key, tạo workspace, upload TXT tự tạo, chờ `ready`, truy xuất tài liệu, chat thường, các token SSE và HTTP trang chủ Chainlit. `ci/fake_openai.py` mô phỏng embedding, rerank và chat, kiểm tra dấu nhận biết của tài liệu trong ngữ cảnh. Smoke sử dụng dữ liệu giả lập và khóa dành riêng cho CI.
- `publish` chỉ chạy trên main sau khi hai job trên thành công: đẩy image backend và frontend lên GHCR với tag `latest` và mã commit.

Chưa có bước tự triển khai lên máy chủ. Trên máy có Docker, cập nhật bằng image đã đóng gói thay vì build:

    docker compose pull
    docker compose up -d --no-build

Đặt `IMAGE_TAG=<mã commit>` để chạy hoặc quay lại một bản cụ thể. Nếu package trên GHCR ở chế độ riêng tư thì cần `docker login ghcr.io` trước.

Kiểm tra HTTP frontend chưa bao gồm thao tác hội thoại trên trình duyệt. CI hiện chưa đánh giá độ chính xác y khoa hoặc chạy với nhà cung cấp mô hình thật.

Trên môi trường đã có thư viện, chạy `python -m pytest tests -m "not integration"` từ thư mục backend. Test integration yêu cầu PostgreSQL dùng cho kiểm thử và biến `TEST_DATABASE_URL`; chạy `python -m pytest tests -m integration`. CI smoke sử dụng `compose.smoke.yml` và `ci/smoke.py`.

## Hiện trạng và hạn chế

- Chưa xác nhận chất lượng câu trả lời y khoa, độ chính xác nguồn hoặc đánh giá lâm sàng. Dữ liệu smoke là ví dụ minh họa kỹ thuật.
- Đã có trích xuất và nạp knowledge graph ([docs/GRAPH.md](docs/GRAPH.md)) nhưng backend chưa dùng graph để trả lời. Kiểm chứng, huấn luyện và đánh giá câu trả lời ở đợt sau. Mã nghiên cứu lưu tại [research/](research/README.md), chưa chạy được độc lập.
- Chưa có OCR cho PDF scan, phân quyền từng người dùng, hay kiểm chứng nguồn tự động. Workspace tách dữ liệu truy xuất nhưng một API key có quyền toàn bộ workspace.
- Docker build, test tích hợp và smoke chỉ chạy trong CI, chưa chạy trên máy phát triển.

## Nguồn gốc mã

Backend và frontend được chuyển từ dự án chatbot APIChatbotLang của nhóm, sửa cho miền y khoa. Mã và dữ liệu nguồn tại `_source/` được giữ ngoài Git. `research/` lưu mã, notebook, script và trainer từ giai đoạn nghiên cứu cũ, chưa tích hợp vào ứng dụng và chưa xác nhận chạy lại được. Các thành phần liên quan GFM-RAG cần xác nhận nguồn gốc và giấy phép trước khi phân phối lại.
