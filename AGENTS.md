# Hướng dẫn làm việc

## Nguyên tắc: làm kỹ và giải thích được

Không chạy theo tốc độ. Mỗi thay đổi về dữ liệu, truy xuất, graph, mô hình hay cách đo đi qua năm bước:

1. **Nêu vấn đề** bằng số đo hoặc ví dụ thật, không bằng cảm giác.
2. **Nêu lý do chọn.** So với ít nhất một cách khác, kể cả cách không làm gì, và nói rõ mất gì khi chọn.
3. **Chốt thước đo trước khi chạy:** bộ câu hỏi, chỉ số, và kết quả thế nào thì dùng, thế nào thì bỏ.
4. **Đo rồi quyết.** Chỉ đưa lên app khi thước đo tốt lên, hoặc khi sửa một lỗi có thật mà không làm số nào kém đi. Không tốt hơn thì gỡ ra và ghi lại.
5. **Ghi vào [docs/DECISIONS.md](docs/DECISIONS.md)**, kể cả thử nghiệm thất bại. Không viết được lý do thì chưa làm.

Về cách đo:

- Ưu tiên bộ dữ liệu công khai, có người hoặc chuyên gia gán nhãn. Câu hỏi do AI tự soạn chỉ dùng để tìm lỗi.
- Bộ dùng để chỉnh và bộ dùng để báo cáo phải tách nhau. Đã chỉnh theo bộ nào thì không lấy bộ đó làm bằng chứng.
- Chấm cả câu trả lời, không chỉ khâu tìm bài. Nêu số câu, ai chấm, và chênh lệch có đủ lớn để kết luận không.

## Quy định

- Claude điều phối công việc, phản biện, kiểm tra pipeline và quản lý Git. Codex triển khai code, test và tài liệu, tự kiểm tra và báo cáo hạn chế.
- Nhánh làm việc theo dạng `thang/dev/<việc>`. Commit theo Conventional Commits, tiếng Anh, đúng một dòng, không mô tả và không co-author. Chỉ gộp vào main khi CI xanh và đã qua phản biện. Không force push.
- Không đưa dữ liệu bệnh nhân vào repo hoặc gửi ra dịch vụ bên ngoài. Dùng dữ liệu minh họa tự tạo.
- Không commit hoặc in API key, token, mật khẩu. Không đọc file đăng nhập hay file chứa bí mật.
- Máy thiếu RAM và dung lượng đĩa. Hỏi trước khi cài đặt bất cứ thứ gì. Đưa công việc nặng lên CI.
- Ghi rõ nguồn khi sử dụng mã của người khác. Không bịa số liệu, kết quả chạy hoặc đánh giá.
- Giữ `_source/` chỉ đọc, không commit. Không sửa/xóa `.codex/` và bỏ qua cache không có quyền truy cập.
