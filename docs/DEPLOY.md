# Đưa ViMed lên Render

Hướng dẫn cho người chưa từng deploy. Kết quả là một trang chat có đăng nhập, chạy trên gói miễn phí của Render, dùng cơ sở dữ liệu Neon và mô hình qua OpenRouter.

Các bước dưới đây viết theo tài liệu Render, Neon và OpenRouter đọc ngày 24/12/2026, chưa chạy thử trên tài khoản thật. Nếu nút bấm đổi tên thì làm theo ý chính của bước đó.

`render.yaml` ở thư mục gốc là bản khai báo (Render gọi là Blueprint). Render đọc tệp này rồi tự tạo hai dịch vụ:

| Dịch vụ | Việc |
| --- | --- |
| `vimed-backend` | API, truy hồi tài liệu, gọi mô hình |
| `vimed-chat` | Trang chat để người dùng mở |

## 1. Chuẩn bị bốn giá trị

| Tên | Lấy ở đâu |
| --- | --- |
| `DATABASE_URL` | [Neon Console](https://console.neon.tech), mở project, bấm **Connect**. Để bật **Connection pooling**, copy cả dòng bắt đầu bằng `postgresql://`. Tên máy chủ trong dòng đó có `-pooler` và `us-east-2`. |
| `OPENROUTER_API_KEY` | [OpenRouter, mục Keys](https://openrouter.ai/settings/keys), tạo key mới. Nhớ đặt **credit limit** nhỏ, ví dụ vài đô la mỗi tháng: đây là chốt chặn chi phí cuối cùng. |
| `APP_USERNAME` | Bạn tự đặt, tên đăng nhập trang chat. Chọn tên khó đoán, không dùng `admin`: ai biết tên này có thể cố tình nhập sai mật khẩu 5 lần để khóa đăng nhập của bạn trong 5 phút. |
| `APP_PASSWORD` | Bạn tự đặt, dài ít nhất 16 ký tự, không dùng lại mật khẩu khác. Đây là mật khẩu vào trang chat. |

Giữ bốn giá trị này trong trình quản lý mật khẩu. Chỉ dán chúng vào Render và vào tệp `.env` trên máy bạn (tệp này đã được Git bỏ qua). Không dán vào chat, ảnh chụp màn hình, issue hay commit.

Nếu một giá trị đã từng lộ ra ở những chỗ đó, hãy đổi nó trước khi làm tiếp: xóa key cũ trên OpenRouter và tạo key mới; với Neon thì đặt lại mật khẩu của role trong project rồi copy lại chuỗi kết nối.

## 2. Tạo Blueprint

1. Mở [trang Actions của repo](https://github.com/pnthang04/VIMED-GRAPHRAG/actions), kiểm tra lần chạy CI mới nhất trên nhánh `main` có dấu xanh.
2. Vào [Render Dashboard](https://dashboard.render.com), bấm **New > Blueprint**.
3. Kết nối GitHub nếu được hỏi, chỉ cấp quyền cho repo này, rồi bấm **Connect** cạnh repo.
4. Đặt tên Blueprint, chọn nhánh `main`. Để nguyên đường dẫn `render.yaml`.
5. Dán bốn giá trị ở bước 1 vào bốn ô được hỏi. **Không để trống `APP_PASSWORD`**: để trống thì trang chat không có đăng nhập và ai cũng dùng được tiền của bạn.
6. Xem lại danh sách: hai dịch vụ, gói Free, vùng Ohio. Bấm **Deploy Blueprint**.

Vùng Ohio được chọn vì nằm cùng khu vực với Neon. Render không cho đổi vùng sau khi tạo, muốn đổi phải tạo dịch vụ mới.

Lần đầu mất vài phút để build. Xong khi cả hai dịch vụ hiện **Live**.

## 3. Kiểm tra

Làm lần lượt. Bước nào sai thì xem mục [Lỗi thường gặp](#8-lỗi-thường-gặp).

1. Mở `vimed-backend`, bấm địa chỉ `https://...onrender.com` ở đầu trang, thêm `/health` vào cuối. Phải thấy `{"status":"ok"}`. Bước này chỉ cho biết chương trình đang chạy, chưa kiểm tra cơ sở dữ liệu hay key.
2. Mở `vimed-chat`, vào mục **Environment**, xem `CHATBOT_API_URL`. Giá trị phải đúng bằng địa chỉ của `vimed-backend` ở trên.
3. Mở địa chỉ của `vimed-chat`. Phải thấy trang đăng nhập. Đăng nhập bằng `APP_USERNAME` và `APP_PASSWORD`.
4. Hỏi một câu. Có câu trả lời nghĩa là cơ sở dữ liệu và OpenRouter đều hoạt động. Câu hỏi này tốn một khoản rất nhỏ. Chưa nạp dữ liệu thì câu trả lời chưa có nguồn, xem bước 4.

## 4. Nạp dữ liệu

Chạy một lần trên máy bạn, không chạy trên Render. Cần Python 3.11 trở lên và các thư viện trong `backend/requirements.txt`.

Chuẩn bị hai tệp, cả hai không có sẵn trong repo:

- Tệp bài viết: phần summary của 1.017 chủ đề sức khỏe tiếng Anh, lấy từ [tệp XML chính thức của MedlinePlus](https://medlineplus.gov/xml.html) ngày 23/12/2026.
- Tệp graph: thực thể và quan hệ trích từ các bài đó, hiện mới có 296 bài, xem [GRAPH.md](GRAPH.md).

Cả hai là JSONL, mỗi dòng một bài. Tệp bài viết cần `id`, `title`, `summary`, `source_url`.

1. Sao chép `.env.example` thành `.env`, điền `DATABASE_URL` và `OPENROUTER_API_KEY` giống trên Render.
2. Từ thư mục gốc của repo, chạy:

       python scripts/load_medline.py --articles <tệp bài viết> --graph <tệp graph>

   Thêm `--dry-run` vào cuối để đếm trước khối lượng công việc mà không gọi mạng. Bị ngắt giữa chừng thì chạy lại lệnh cũ, script bỏ qua phần đã nạp.

3. Vào trang chat hỏi về một bệnh có trong dữ liệu, kiểm tra câu trả lời có kèm link MedlinePlus.

Bước này gọi mô hình embedding của OpenRouter. Các route nạp dữ liệu kiểm tra `DAILY_BUDGET_USD` trước khi nhận việc. Dữ liệu nằm ở Neon nên không mất khi Render khởi động lại. Đổi `EMBEDDING_MODEL_NAME` về sau thì phải nạp lại từ một cơ sở dữ liệu trống.

## 5. Cập nhật

- **Sửa code**: gộp vào `main`. Render đợi mọi job CI của commit đó xong và xanh rồi mới deploy, kể cả job `publish` đóng gói image, nên mất khoảng 2 phút trước khi bắt đầu build. Chỉ thay đổi trong `backend/` mới deploy lại backend, chỉ thay đổi trong `frontend/` mới deploy lại trang chat. Sửa tài liệu thì không deploy.
- **Deploy ngay, không đợi**: mở dịch vụ, chọn **Manual Deploy > Deploy latest commit**.
- **Đổi tên đăng nhập, mật khẩu hoặc key**: mở dịch vụ, vào **Environment > Edit**, sửa giá trị, chọn **Save and deploy**. `DATABASE_URL` và `OPENROUTER_API_KEY` ở `vimed-backend`, `APP_USERNAME` và `APP_PASSWORD` ở `vimed-chat`.
- **Bật trace LangSmith** (tùy chọn): tạo API key ở [smith.langchain.com](https://smith.langchain.com), mục Settings, rồi thêm biến `LANGSMITH_API_KEY` ở `vimed-backend`. Khi bật, nội dung câu hỏi và câu trả lời được gửi tới LangSmith.
- **Đổi mô hình hoặc giới hạn câu hỏi**: sửa trong `render.yaml` rồi gộp vào `main`. Sửa trên Dashboard sẽ bị ghi đè ở lần đồng bộ Blueprint sau.

Render chỉ hỏi các giá trị bí mật ở lần tạo đầu tiên. Nếu sau này `render.yaml` có thêm biến `sync: false`, bạn phải tự thêm biến đó ở mục **Environment**.

## 6. Quay lại bản cũ

1. Mở dịch vụ bị lỗi, vào trang **Deploys**, tìm lần deploy tốt gần nhất, bấm **Rollback** rồi xác nhận.
2. Rollback sẽ tắt tự động deploy của dịch vụ đó. Sửa xong lỗi trên `main`, vào **Settings > Auto-Deploy**, chọn lại **After CI Checks Pass**.

Rollback chỉ đổi chương trình, không hoàn tác dữ liệu trong Neon.

## 7. Chi phí và giới hạn

| Dịch vụ | Chi phí |
| --- | --- |
| Render, hai dịch vụ Free | 0 đồng, [không cần thanh toán để bắt đầu](https://render.com/docs/your-first-deploy). Nếu có thêm thẻ thì phần vượt băng thông hoặc phút build [bị tính tiền](https://render.com/docs/faq); không có thẻ thì Render tạm dừng dịch vụ hoặc ngừng build đến hết tháng. |
| Neon gói Free | 0 đồng trong hạn mức |
| OpenRouter | **Mất tiền theo từng câu hỏi** và theo lượng dữ liệu nạp. Trả trước bằng credit, có [phí mua credit](https://openrouter.ai/docs/faq). |

Render đặt `CHAT_PER_MINUTE=5` cho mỗi cửa sổ 60 giây và `DAILY_CHAT_LIMIT=20` mỗi ngày UTC. Cả hai dùng chung cho `/chat`, `/chat/stream` và `/retrieve`. Giữ backend chạy một tiến trình để dùng chung bộ đếm theo phút.

Render đặt `DAILY_BUDGET_USD=0.05`. Backend kiểm tra tổng chi phí đã ghi trong ngày UTC trước khi nhận việc ở mọi route gọi OpenRouter, kể cả tạo, nhập, sửa FAQ và tạo, sửa, tải lên tài liệu. Nếu không đọc được tổng chi phí, backend từ chối yêu cầu. Luồng trả lời đã được nhận sẽ tiếp tục. Khi thiếu số liệu cuối luồng, backend ghi ước tính cao để tính vào ngân sách.

Chủ key đặt giới hạn tín dụng trực tiếp trên key OpenRouter. Đây là lớp chặn cuối vì các yêu cầu đang chạy có thể làm tổng chi phí vượt ngưỡng trước khi chi phí của chúng được ghi lại.

Giới hạn của [gói Free trên Render](https://render.com/docs/free):

- Mỗi dịch vụ có 512 MB RAM và 0,1 CPU.
- Sau 15 phút không có truy cập, dịch vụ ngủ. Lần mở tiếp theo đợi khoảng một phút. Trang chat và backend ngủ riêng, nên câu hỏi đầu tiên có thể phải đợi thêm lần nữa.
- Cả tài khoản có 750 giờ chạy mỗi tháng, chia cho hai dịch vụ. Hết giờ thì cả hai bị dừng đến đầu tháng sau. Đóng tab chat khi không dùng, vì tab đang mở có thể giữ dịch vụ thức.
- Tệp trên ổ đĩa mất mỗi khi dịch vụ ngủ, khởi động lại hoặc deploy. Tài liệu tải lên qua API vẫn hỏi đáp được vì nội dung đã lưu vào Neon, chỉ tệp gốc bị mất. Tài liệu đang xử lý dở thì phải tải lên lại.
- Mỗi tháng có [500 phút build](https://render.com/docs/build-pipeline) và [5 GB băng thông](https://render.com/docs/outbound-bandwidth).
- Render có thể khởi động lại dịch vụ miễn phí bất cứ lúc nào.

Giới hạn của [gói Free trên Neon](https://neon.com/docs/introduction/plans), tính cho mỗi project: 1 GB dữ liệu, 100 CU-giờ và 5 GB truyền tải mỗi tháng. Cơ sở dữ liệu ngủ sau 5 phút không dùng và tự thức khi có truy vấn.

## 8. Lỗi thường gặp

Nơi xem lỗi: mở dịch vụ, vào **Logs**. Trước khi gửi log cho người khác, xóa mọi mật khẩu và key.

| Hiện tượng | Cách xử lý |
| --- | --- |
| Tạo Blueprint báo lỗi ngay | Kiểm tra đã chọn nhánh `main` và đường dẫn `render.yaml`. |
| Trang chat báo không kết nối được dịch vụ | Xem `CHATBOT_API_URL` của `vimed-chat`. Nếu trống hoặc sai, mở trang Blueprint và bấm **Manual sync**. Vẫn sai thì dán địa chỉ `https://...onrender.com` của `vimed-backend` vào biến đó, chọn **Save and deploy**. |
| Vào trang chat mà không thấy đăng nhập | `APP_PASSWORD` đang trống. Điền ngay ở **Environment** của `vimed-chat`, chọn **Save and deploy**. |
| Đăng nhập không được | Xem lại `APP_USERNAME` và `APP_PASSWORD` ở **Environment** của `vimed-chat`, không để dính dấu cách ở đầu hoặc cuối. Nhập sai mật khẩu 5 lần trong 5 phút thì đăng nhập mới bị tạm khóa, đợi hết 5 phút rồi thử lại. |
| `/health` chạy nhưng câu hỏi nào cũng lỗi | Xem log của `vimed-backend`. Lỗi kết nối cơ sở dữ liệu: copy lại `DATABASE_URL`, đủ từ `postgresql://` đến hết, không có dấu nháy. Lỗi 401 từ OpenRouter: key sai. Lỗi 402 hoặc 403: hết credit hoặc chạm giới hạn của key. |
| Báo hỏi quá nhanh | Đã đủ `CHAT_PER_MINUTE` trong 60 giây. Chờ một phút rồi hỏi tiếp. |
| Báo hết lượt hỏi hoặc hết ngân sách hôm nay | Đã chạm `DAILY_CHAT_LIMIT` hoặc `DAILY_BUDGET_USD`. Ngày mới bắt đầu lúc 0 giờ UTC, tức 7 giờ sáng Việt Nam. |
| Câu trả lời không có nguồn | Chưa nạp dữ liệu, hoặc câu hỏi nằm ngoài dữ liệu. |
| Deploy lỗi `Port scan timeout reached` | Ứng dụng không khởi động kịp. Xem dòng lỗi phía trên trong log, rồi thử **Manual Deploy** lại. |
| `Out of memory` | Vượt 512 MB, thường do tài liệu quá lớn. Chia nhỏ tài liệu trước khi tải lên. |
| Gộp code rồi mà không thấy deploy | CI chưa xong hoặc bị đỏ (kể cả job `publish`), thay đổi nằm ngoài `backend/` và `frontend/`, hoặc tự động deploy đang tắt sau khi rollback. |
| Cả hai dịch vụ bị **Suspended** | Hết 750 giờ hoặc hết băng thông của tháng, xem trang Billing. |
