# Đánh giá truy xuất: RAG thường và GraphRAG

Đo xem backend có tìm đúng bài viết cho câu hỏi hay không, khi tắt và khi bật graph. Phép đo này không chấm câu trả lời của mô hình chat.

## Kết quả

Ngày 24/12/2026, kho 1.017 bài, graph phủ 296 bài. 60 câu có đáp án:

| Luồng | Chế độ | hit@1 | hit@3 | hit@6 | mrr | all@6 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Tìm bằng câu hỏi gốc | RAG | 0,900 | 0,967 | 0,967 | 0,933 | 0,883 |
| | GraphRAG | 0,917 | 0,967 | 0,967 | 0,942 | 0,850 |
| **Viết lại câu hỏi (hiện tại)** | RAG | 0,967 | 0,983 | 1,000 | 0,978 | 0,917 |
| | GraphRAG | 0,983 | 1,000 | 1,000 | 0,992 | 0,950 |
| Hiện tại, câu gõ không dấu | RAG | 0,917 | 0,950 | 0,967 | 0,937 | 0,817 |
| | GraphRAG | 0,917 | 0,967 | 0,983 | 0,942 | 0,800 |

- **Viết lại câu hỏi là thay đổi có tác dụng rõ nhất.** Khi chỉ tìm bằng vector, câu gõ không dấu tăng từ 0,267 lên 0,900 hit@1. Trên 12 cặp câu hỏi nối tiếp thử riêng, hit@1 tăng từ 0,083 lên 0,833.
- **Graph chưa chứng minh được là có ích.** Bật graph chỉ đổi thứ hạng của một câu ở luồng hiện tại, và graph mới phủ 296 trên 1.017 bài.
- Trước khi có bước viết lại, full-text không khớp câu nào trong 66 câu, vì câu hỏi là tiếng Việt còn bài là tiếng Anh. Full-text được giữ cho tài liệu và FAQ tiếng Việt.
- Bộ câu hỏi này cũng được dùng để chọn thiết kế, nên số đo lạc quan hơn so với câu hỏi mới.
- Lượt đo chạy mã backend trên máy cá nhân với cơ sở dữ liệu thật, không đi qua máy chủ Render.

## Bộ câu hỏi

`eval/qa/questions.jsonl` có 66 câu hỏi tiếng Việt, trong đó 10 câu viết không dấu. Mỗi dòng gồm `id`, `type`, `question` và `expected` (ID các bài trả lời được câu hỏi).

| `type` | Số câu | Ý nghĩa |
| --- | --- | --- |
| `single` | 40 | Một bài là đủ. Nếu nhiều bài cùng trả lời được thì ghi hết |
| `relation` | 20 | Cần một quan hệ hoặc nhiều bài, ví dụ bệnh này dẫn đến bệnh kia |
| `none` | 6 | Kho bài viết không có câu trả lời, `expected` rỗng |

Câu hỏi và nhãn do một mô hình AI (Claude) viết, **không có chuyên gia y tế kiểm tra**. Mỗi nhãn được đối chiếu với một câu trích nguyên văn trong bài gốc.

## Nạp dữ liệu

    python scripts/load_medline.py --articles BAI_VIET.jsonl --graph GRAPH.jsonl --dry-run

`--dry-run` chỉ đếm, không dùng mạng hay cơ sở dữ liệu. Bỏ tham số này để nạp thật vào workspace `default`. Script lấy `DATABASE_URL` và `OPENROUTER_API_KEY` từ biến môi trường hoặc file `.env`. Có thể chạy lại khi bị ngắt giữa chừng: bài không đổi được bỏ qua và không tốn lượt embedding.

## Chạy đánh giá

Đặt `CHATBOT_API_URL` là địa chỉ backend và `API_KEY` là khóa của backend trong biến môi trường, rồi chạy:

    python -m eval.qa.run ket_qua.jsonl

Script gọi `/retrieve` hai lần cho mỗi câu, tổng cộng 132 lượt. Mỗi lượt gọi mô hình chat một lần để viết lại câu hỏi, cộng một lần embedding và một lần rerank. Thêm `--no-diacritics` để đo với câu hỏi bỏ dấu. Lượt đầu có thể chờ khoảng một phút để máy chủ miễn phí khởi động. Kết quả từng câu được ghi vào file đã cho.

## Chỉ số

Mỗi lượt lấy 6 đoạn, bằng số đoạn mô hình chat được đọc.

- `hit@1`, `hit@3`, `hit@6`: tỷ lệ câu có ít nhất một bài đúng trong 1, 3 hoặc 6 đoạn đầu.
- `mrr`: trung bình của 1/hạng của đoạn đúng đầu tiên, tính 0 nếu không có trong 6 đoạn.
- `all@6`: tỷ lệ câu có đủ mọi bài trong `expected`. Nên xem ở nhóm `relation`; ở nhóm `single` các bài có thể thay thế nhau.
- `improved`, `worse`: số câu có hạng tốt lên hoặc kém đi khi bật graph.
- `top_score`: điểm rerank trung bình của đoạn đầu. Nhóm `none` chỉ có chỉ số này và không tính vào các tỷ lệ trên.

## Hạn chế

- Bộ câu hỏi nhỏ: ở nhóm `relation`, một câu đã là 5 điểm phần trăm. Chênh lệch vài câu chưa đủ để kết luận.
- Câu hỏi do AI viết sau khi đọc bài, nên có thể dễ hơn câu hỏi của người dùng thật.
- Nhãn có thể thiếu bài đúng mà người gán không thấy, khi đó kết quả bị tính thấp hơn thực tế.
- Câu có bài chưa được trích graph thì graph khó giúp được. Cần nạp graph của mọi bài trước khi so sánh.
- Tìm đúng bài chưa có nghĩa là câu trả lời đúng.
