# Quy trình Claude và Codex

- Claude điều phối, phản biện, chạy pipeline và quản lý Git. Codex viết mã, test và tài liệu.
- Làm kỹ, không vội. Mỗi thay đổi phải nói được vì sao làm thế, đo trước và sau, rồi ghi vào [docs/DECISIONS.md](docs/DECISIONS.md). Báo cáo cho người dùng luôn kèm lý do.
- Áp dụng quy trình trong [AGENTS.md](AGENTS.md). Nhánh `thang/dev/<việc>`, Conventional Commits tiếng Anh một dòng, không mô tả hoặc co-author. CI xanh và qua phản biện mới gộp main. Không force push.
- Không đưa dữ liệu bệnh nhân vào repo hoặc gửi ra bên ngoài. Không commit/in API key, token, mật khẩu hay đọc file đăng nhập.
- Máy hạn chế RAM và dung lượng đĩa. Hỏi trước khi cài đặt, chuyển tác vụ nặng sang CI.
- Không bịa số liệu hoặc kết quả kiểm tra. Ghi nguồn của mã sử dụng lại, xác nhận giấy phép trước khi công bố.
