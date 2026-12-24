# ViMed frontend

Giao diện hỏi đáp y khoa tiếng Việt bằng Chainlit. Nội dung chỉ để tham khảo, không thay thế bác sĩ. Cấp cứu gọi 115.

Docker Compose khởi động frontend tại http://127.0.0.1:8510.
Nếu chạy độc lập khi đã có thư viện, sao chép `.env.example` thành `.env`, vào thư mục frontend và chạy `chainlit run app.py --host 127.0.0.1 --port 8510`.

| Biến | Ý nghĩa |
|---|---|
| `CHATBOT_API_URL` | Địa chỉ backend |
| `API_KEY` | Được gửi từ server qua header `X-API-Key`, trình duyệt không thấy |
| `WORKSPACE_ID` | Workspace dùng để trả lời |
| `APP_USERNAME`, `APP_PASSWORD` | Tài khoản dùng chung. Để trống `APP_PASSWORD` thì không cần đăng nhập, chỉ dùng trên máy cá nhân |
| `CHAINLIT_AUTH_SECRET` | Bắt buộc khi có `APP_PASSWORD`, tạo bằng `chainlit create-secret` |

- `app.py`: các hàm Chainlit gọi khi mở trang, gửi câu hỏi, dừng và đăng nhập.
- `chat_client.py`: gọi backend, đọc luồng SSE, định dạng nguồn, giới hạn đăng nhập sai. Không phụ thuộc Chainlit, được kiểm tra bằng `python -m pytest tests/frontend` từ thư mục gốc.
- `chainlit.md`: nội dung nút "Giới thiệu". `.chainlit/translations/vi.json`: chữ tiếng Việt của giao diện, vì Chainlit 2.11.1 không có sẵn tiếng Việt.

Khi backend đang ngủ, giao diện gọi `/health` cho đến khi backend sẵn sàng (tối đa khoảng 2 phút) rồi mới gửi câu hỏi. Mỗi câu hỏi chỉ được gửi một lần.

Nhập sai mật khẩu 5 lần trong 5 phút thì mọi lượt đăng nhập mới bị từ chối cho đến khi hết 5 phút. Trình duyệt đã đăng nhập không bị ảnh hưởng. Nên đặt mật khẩu dài, ngẫu nhiên và `APP_USERNAME` khó đoán.
