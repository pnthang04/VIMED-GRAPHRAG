# Cấu hình

Mẫu đầy đủ nằm ở [`.env.example`](../.env.example).

| Biến | Ý nghĩa |
| --- | --- |
| `DB_PASSWORD` | Mật khẩu PostgreSQL, bắt buộc trong Compose |
| `DATABASE_URL` | URL PostgreSQL khi chạy backend hoặc script ngoài Compose |
| `API_KEY` | Khóa API nội bộ, gửi qua header `X-API-Key`. Chỉ bỏ trống khi dùng cá nhân |
| `APP_USERNAME`, `APP_PASSWORD` | Tài khoản vào trang chat, tên mặc định `admin`. Mật khẩu trống nghĩa là không có đăng nhập. Khi mở công khai nên chọn tên khó đoán |
| `CHAINLIT_AUTH_SECRET` | Bắt buộc khi có `APP_PASSWORD`, tạo bằng `chainlit create-secret` |
| `WORKSPACE_ID` | Workspace mặc định của trang chat |
| `CHATBOT_API_URL` | URL backend mà trang chat gọi, Compose và Render tự đặt |
| `OPENROUTER_BASE_URL`, `OPENROUTER_API_KEY` | Nhà cung cấp mô hình, cần có API chat completions, embedding và rerank |
| `CHAT_AGENT_MODEL_NAME`, `EMBEDDING_MODEL_NAME`, `RERANK_MODEL_NAME` | Tên mô hình chat, embedding 1536 chiều và rerank. Đổi embedding thì phải nạp lại dữ liệu |
| `TEMPERATURE` | Nhiệt độ mô hình chat, mặc định `0.2` |
| `CHAT_MAX_TOKENS` | Độ dài tối đa mỗi câu trả lời, mặc định 800 token |
| `DAILY_CHAT_LIMIT` | Số câu hỏi mỗi ngày (UTC) cho cả ứng dụng, mặc định 100, `0` là không giới hạn. Render đặt 50 |
| `GRAPH_ENABLED` | Dùng knowledge graph khi truy hồi, mặc định `true` |
| `TAVILY_API_KEY` | Tìm kiếm web y khoa, chỉ dùng khi route là `web_search` |
| `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | Gửi trace của mỗi câu hỏi lên LangSmith (tìm bài, rerank, gọi mô hình, token, chi phí). Trống là tắt, tên project mặc định `vimed` |
| `CORS_ORIGINS` | Danh sách origin phân cách bằng dấu phẩy, mặc định rỗng, bỏ qua `*` |
| `MAX_UPLOAD_BYTES` | Kích thước tệp tối đa, mặc định 10 MiB |
| `UPLOAD_DIR` | Thư mục lưu tệp tải lên, mặc định `uploads` cạnh ứng dụng |
| `PORT` | Cổng trong container, mặc định 8508 cho backend và 8510 cho trang chat. Compose không đặt biến này |

Backend đọc biến môi trường của tiến trình, không tự đọc `.env`. Compose lấy giá trị từ `.env` và truyền vào.
