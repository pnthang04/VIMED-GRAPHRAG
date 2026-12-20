# ViMed frontend

Giao diện hỏi đáp y khoa tiếng Việt bằng Chainlit. Nội dung chỉ để tham khảo, không thay thế bác sĩ. Cấp cứu gọi 115.

Docker Compose khởi động frontend tại http://127.0.0.1:8510.
Nếu chạy độc lập khi đã có thư viện, đặt biến môi trường theo `.env.example`, vào thư mục frontend và chạy `chainlit run app.py --host 127.0.0.1 --port 8510`.

`CHATBOT_API_URL` trỏ đến backend; `WORKSPACE_ID` chọn workspace mặc định. `API_KEY` được gửi từ server qua header `X-API-Key`. Tài liệu, FAQ và cấu hình workspace được quản lý qua API backend.
