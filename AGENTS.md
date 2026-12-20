# Hướng dẫn làm việc

- Claude điều phối công việc, phản biện, kiểm tra pipeline và quản lý Git. Codex triển khai code, test và tài liệu, tự kiểm tra và báo cáo hạn chế.
- Nhánh làm việc theo dạng `thang/dev/<việc>`. Commit theo Conventional Commits, tiếng Anh, đúng một dòng, không mô tả và không co-author. Chỉ gộp vào main khi CI xanh và đã qua phản biện. Không force push.
- Không đưa dữ liệu bệnh nhân vào repo hoặc gửi ra dịch vụ bên ngoài. Dùng dữ liệu minh họa tự tạo.
- Không commit hoặc in API key, token, mật khẩu. Không đọc file đăng nhập hay file chứa bí mật.
- Máy thiếu RAM và dung lượng đĩa. Hỏi trước khi cài đặt bất cứ thứ gì. Đưa công việc nặng lên CI.
- Ghi rõ nguồn khi sử dụng mã của người khác. Không bịa số liệu, kết quả chạy hoặc đánh giá.
- Giữ `_source/` chỉ đọc, không commit. Không sửa/xóa `.codex/` và bỏ qua cache không có quyền truy cập.
