# Đánh giá truy xuất: RAG thường và GraphRAG

Đo xem backend có tìm đúng bài viết cho câu hỏi hay không, khi tắt và khi bật graph. Chưa có số liệu vì chưa chạy lần nào. Phép đo này không chấm câu trả lời của mô hình chat.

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

Script gọi `/retrieve` hai lần cho mỗi câu, tổng cộng 132 lượt. Mỗi lượt tốn một lần embedding và một lần rerank, không gọi mô hình chat. Lượt đầu có thể chờ khoảng một phút để máy chủ miễn phí khởi động. Kết quả từng câu được ghi vào file đã cho.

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
