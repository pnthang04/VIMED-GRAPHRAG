# ViMed-GraphRAG

Trợ lý hỏi đáp y khoa tiếng Việt, trả lời dựa trên các bài chủ đề sức khỏe của MedlinePlus và một knowledge graph trích từ chính các bài đó. Câu trả lời dẫn link về bài gốc.

**Thông tin chỉ để tham khảo, không thay thế bác sĩ. Khi có dấu hiệu cấp cứu, gọi 115.** Đây là dự án học tập, câu trả lời chưa được chuyên gia y tế kiểm định. Không nhập dữ liệu bệnh nhân.

## Kiến trúc

```mermaid
flowchart LR
    user([Người dùng]) --> chat[Trang chat<br/>Chainlit]
    chat -->|API key, SSE| api[Backend<br/>FastAPI]
    api --> search[Truy hồi<br/>vector + full-text + graph<br/>gộp hạng, rerank]
    search <--> db[(PostgreSQL + pgvector<br/>bài viết, graph, hội thoại)]
    api <--> llm[OpenRouter<br/>embedding, rerank, chat]
    medline[MedlinePlus XML] --> load[Trích graph<br/>và nạp dữ liệu] --> db
```

Với mỗi câu hỏi, backend tìm các đoạn văn gần nghĩa bằng vector, tìm theo từ khóa bằng full-text, rồi lấy các nút graph gần câu hỏi nhất cùng quan hệ cách chúng một bước. Ba nguồn được gộp hạng và rerank trước khi đưa vào mô hình.

## Tính năng

- Hỏi bằng tiếng Việt trên nguồn tiếng Anh, câu trả lời hiện dần và dẫn link MedlinePlus.
- Truy hồi kết hợp vector, full-text và knowledge graph. Tắt graph bằng `GRAPH_ENABLED=false`.
- Quản lý tài liệu và FAQ theo workspace qua API. Nhận TXT/CSV UTF-8, PDF có text, DOCX, XLSX.
- Đăng nhập trang chat, khóa API nội bộ, giới hạn số câu hỏi mỗi ngày và độ dài câu trả lời để chặn chi phí.
- Pipeline trích thực thể và quan hệ từ văn bản y khoa, có lọc theo bằng chứng nguyên văn, xem [docs/GRAPH.md](docs/GRAPH.md).

## Dữ liệu

Kho bài gồm 1.017 chủ đề sức khỏe tiếng Anh của MedlinePlus, lấy từ [tệp XML chính thức](https://medlineplus.gov/xml.html) ngày 23/12/2026. Knowledge graph hiện mới phủ 296 bài, 721 bài còn lại sẽ trích sau. Tệp dữ liệu không nằm trong repo.

> Source: MedlinePlus, National Library of Medicine. Thông tin lấy từ [MedlinePlus.gov](https://medlineplus.gov/).

Câu ghi nguồn trên theo [hướng dẫn sử dụng nội dung của MedlinePlus](https://medlineplus.gov/about/using/usingcontent/). Phần summary của các trang chủ đề thuộc phạm vi công cộng; bách khoa A.D.A.M., chuyên khảo thuốc và phần lớn hình ảnh trên MedlinePlus thì có bản quyền và không được dùng ở đây. Bản tiếng Việt do mô hình sinh ra, National Library of Medicine không kiểm tra hay bảo trợ dự án này.

## Chạy trên máy

Cần Docker và Docker Compose v2.

1. Sao chép `.env.example` thành `.env`. Điền `DB_PASSWORD` (chỉ dùng ký tự an toàn trong URL), `API_KEY` và `OPENROUTER_API_KEY`.
2. Chạy từ thư mục gốc repo:

       docker compose config --quiet
       docker compose up --build -d

3. Mở trang chat tại http://127.0.0.1:8510. Backend ở http://127.0.0.1:8508, Swagger ở http://127.0.0.1:8508/docs.
4. Dừng bằng `docker compose down`. Dữ liệu và tệp tải lên được giữ trong volume.

Không muốn build thì dùng image đã đóng gói: `docker compose pull` rồi `docker compose up -d --no-build`. Đặt `IMAGE_TAG=<mã commit>` để chạy một bản cụ thể. Nếu package trên GHCR ở chế độ riêng tư thì cần `docker login ghcr.io` trước.

Container chạy bằng tài khoản `app`, không phải root. Nếu volume `uploads` được tạo từ bản cũ, cấp lại quyền một lần: `docker compose run --rm --user root backend chown -R app /app/uploads`.

Compose không mở cổng PostgreSQL ra ngoài, nên `scripts/load_medline.py` dùng cho cơ sở dữ liệu truy cập được từ máy bạn như Neon. Với bản chạy trên máy, thêm tài liệu qua API.

## Đưa lên mạng

`render.yaml` khai báo sẵn hai dịch vụ miễn phí trên Render, cơ sở dữ liệu đặt ở Neon. Các bước, cách nạp dữ liệu, chi phí và lỗi thường gặp: [docs/DEPLOY.md](docs/DEPLOY.md).

## Cấu hình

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

## API

Các đường dẫn `/api/v1` yêu cầu header `X-API-Key` khi có `API_KEY`.

| Method và đường dẫn | Dữ liệu |
| --- | --- |
| GET `/health` | Kiểm tra tiến trình, không truy vấn cơ sở dữ liệu hay mô hình |
| POST `/api/v1/workspaces` | JSON `{"workspace_id":"demo"}` |
| GET `/api/v1/workspaces` | Danh sách workspace |
| POST `/api/v1/workspaces/demo/knowledge` | JSON `{"type":"text","title":"Ví dụ","content":"Tài liệu minh họa"}` hoặc multipart `type=document`, `title`, `file` |
| GET `/api/v1/workspaces/demo/knowledge` | Danh sách và trạng thái nạp |
| POST `/api/v1/chat` | JSON `{"workspace_id":"demo","message":"Tài liệu nói gì?","route":"knowledge"}` |
| POST `/api/v1/chat/stream` | Cùng JSON, trả về SSE |

Tệp tải lên được xử lý nền, đợi trạng thái `ready` rồi mới hỏi. Route mặc định là `hybrid`, kết hợp FAQ và tài liệu; có thể chọn `chat`, `faq`, `knowledge`, `hybrid` hoặc `web_search`. FAQ, cấu hình, hội thoại và câu hỏi gợi ý có API riêng, xem Swagger.

## Kiểm thử và CI

[CI](.github/workflows/ci.yml) chạy khi push mọi nhánh và khi mở pull request:

- `backend`: Ruff, test không cần cơ sở dữ liệu, test tích hợp với PostgreSQL 16 và pgvector 0.8.1, rồi toàn bộ test trong `tests/`.
- `smoke`: build hai image, chạy cả stack với giới hạn 512 MB mỗi dịch vụ như máy chủ miễn phí. `ci/smoke.py` kiểm tra khóa API, tải lên và truy xuất tài liệu, chat, stream và đăng nhập. Mô hình được giả lập bằng `ci/fake_openai.py`.
- `publish`: chỉ trên `main`, sau khi hai job trên xanh, đẩy image lên GHCR với tag `latest` và mã commit.

Chạy trên máy đã có thư viện:

    python -m pytest tests

Test của backend chạy từ thư mục `backend`: `python -m pytest tests -m "not integration"`. Test tích hợp cần PostgreSQL dùng riêng cho kiểm thử và biến `TEST_DATABASE_URL`.

CI không gọi mô hình thật, không thao tác trên trình duyệt và không đánh giá độ chính xác y khoa.

## Đánh giá

**Trích knowledge graph.** Trên 20 bài MedlinePlus chọn ngẫu nhiên với 338 quan hệ đáp án, Qwen3.5-35B-A3B đạt precision 0,86 và recall 0,568 (250 quan hệ trích được, gửi nguyên bài chưa cắt phần). Hai điều cần biết khi đọc số này:

- Đáp án và phán quyết do một mô hình AI gán nhãn, không có bác sĩ hay chuyên gia y tế kiểm tra.
- 20 bài này cũng được dùng để tìm và sửa lỗi trích xuất, nên kết quả lạc quan hơn so với bài mới.

Chi tiết ở [docs/GRAPH.md](docs/GRAPH.md).

**Chất lượng câu trả lời.** Chưa có số liệu, kể cả so sánh RAG với GraphRAG. Cách đo và kết quả khi có: [docs/EVAL.md](docs/EVAL.md).

## Giới hạn

- Chưa có đánh giá lâm sàng. Câu trả lời có thể sai dù có dẫn nguồn, cần đọc lại bài gốc.
- Graph mới phủ 296 trên 1.017 bài, và recall ở trên cho thấy nhiều quan hệ còn bị bỏ sót.
- Trang chat dùng một tài khoản chung, chưa phân quyền từng người. Workspace tách dữ liệu truy hồi nhưng một API key có quyền trên mọi workspace.
- Chưa đọc được PDF scan (không có OCR).
- Chưa build image hay chạy stack trên máy phát triển, chỉ chạy trong CI.

**Quyền riêng tư.** Câu hỏi và đoạn tài liệu được gửi tới nhà cung cấp mô hình đã cấu hình; route `web_search` gửi câu hỏi tới Tavily. Khi đặt `LANGSMITH_API_KEY`, câu hỏi, đoạn tài liệu và câu trả lời cũng được gửi tới LangSmith. Hội thoại được lưu trong cơ sở dữ liệu. Không nhập dữ liệu bệnh nhân. Trong Compose, hai cổng chỉ mở trên máy cục bộ; muốn mở công khai phải có `APP_PASSWORD`, `API_KEY` và HTTPS.

## Nguồn gốc mã

- Backend và frontend được chuyển từ APIChatbotLang, dự án chatbot của nhóm, và sửa cho miền y khoa. Mã và dữ liệu nguồn tại `_source/` được giữ ngoài Git.
- `graph/openie.py` chuyển thể từ GFM-RAG (Apache-2.0), danh sách tệp ở [NOTICE.md](NOTICE.md).
- [research/](research/README.md) lưu mã và notebook của giai đoạn nghiên cứu cũ, không nằm trong ứng dụng và chưa xác nhận chạy lại được. Các phần liên quan GFM-RAG trong đó cần xác nhận nguồn gốc và giấy phép trước khi phân phối lại.
- Repo chưa có tệp giấy phép cho phần mã còn lại.
