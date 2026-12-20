# Tài liệu nghiên cứu lưu trữ

Thư mục này lưu các mã nguồn, notebook, script, trainer và kiểm thử thử nghiệm được chuyển khỏi vị trí cũ trong `backend/app/...`, `trainers/`, `notebooks/`, `scripts/` và `test/`. Đây là tư liệu lưu trữ; không được tích hợp hay dùng làm đường chạy của ứng dụng hiện tại.

## Trạng thái

- Mã trong `backend/` là bản lưu của các thử nghiệm GraphRAG, đồ thị, truy hồi, xác minh và xử lý văn bản. Các cấu hình/phụ thuộc cũ có thể không còn khớp môi trường hiện tại.
- Notebook và script có thể yêu cầu dữ liệu, dịch vụ hoặc thư viện ngoài. Không có dữ liệu nghiên cứu kèm theo đây và chưa xác nhận các quy trình có thể chạy lại.
- Các phần mang tên GFM-RAG/GFM reasoner được giữ lại như nội dung nghiên cứu đã có trong kho. Nguồn gốc, giấy phép và quan hệ với một triển khai GFM-RAG bên ngoài chưa được xác minh; không nên xem đây là bản upstream đã xác thực.
- `lib/` không còn là thành phần được ứng dụng sử dụng; tài sản tự sinh trong đó đã được loại khỏi cây mã nguồn.

## Chạy lại

Không có hướng dẫn chạy lại được xác nhận. Cần xác định phiên bản phụ thuộc, dữ liệu đầu vào, cấu hình bí mật qua biến môi trường và nguồn gốc/giấy phép trước khi thực thi hoặc phân phối bất kỳ phần nào. Không đưa khóa API hay dữ liệu nhận dạng bệnh nhân vào notebook hoặc kho mã.

Các import `gfmrag` cần thư viện ngoài hiện không có trong repo. Phần mã có dấu hiệu lấy từ GFM-RAG cần xác nhận nguồn.
