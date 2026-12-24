# API

Swagger có tại `/docs` của backend.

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
