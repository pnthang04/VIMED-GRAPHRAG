# Đánh giá truy xuất: RAG thường và GraphRAG

Đo xem backend có tìm đúng bài viết và đúng dữ kiện cho câu hỏi hay không, khi tắt và khi bật graph. Phép đo này không chấm câu trả lời của mô hình chat. Các số dưới đây đo ngày 24 và 25/12/2026. Lý do của từng thay đổi ghi ở [DECISIONS.md](DECISIONS.md).

## Tìm đúng dữ kiện

36 câu trong `eval/qa/deep_questions.jsonl`, mỗi câu hỏi một chi tiết cụ thể. `fact@k` là tỷ lệ câu có ít nhất một trong k đoạn đầu ghi rõ đáp án; mọi mẫu trong `answer` phải khớp cùng một đoạn.

| Kho và cách ghép | Chế độ | fact@1 | fact@3 | fact@6 |
| --- | --- | ---: | ---: | ---: |
| 1.017 bài tóm tắt | RAG | 0,333 | 0,333 | 0,361 |
| | GraphRAG | 0,333 | 0,361 | 0,389 |
| Thêm 666 bài đầy đủ của CDC và NIH | RAG | 0,917 | 0,972 | 0,972 |
| | GraphRAG | 0,861 | 0,944 | 0,944 |
| **Graph chỉ bổ sung, rerank đọc 15 đoạn (hiện tại)** | RAG | 0,944 | 1,000 | 1,000 |
| | GraphRAG | 0,972 | 1,000 | 1,000 |

- **Bài đầy đủ là thay đổi có tác dụng rõ nhất.** Bài tóm tắt thường không có ngưỡng xét nghiệm, tên thuốc hay khoảng cách giữa hai lần khám.
- **Graph từng làm mất đáp án.** Trước đây đoạn văn từ graph là bảng xếp hạng thứ ba khi trộn, nên có thể đẩy đoạn đúng ra khỏi danh sách rerank. Nay danh sách của RAG được giữ nguyên, graph thêm tối đa 3 đoạn.
- Câu hỏi được soạn từ chính các bài mới, và chốt trước khi nạp chúng. Số đo vì vậy cho biết kho có đủ chi tiết hay không, không phải tỷ lệ đúng với câu hỏi bất kỳ.
- Cấu hình hiện tại được chọn sau khi xem các câu còn trượt của bộ này, nên dòng cuối lạc quan.
- **Kiểm chứng trên câu hỏi mới:** 45 câu trong `eval/qa/deep_questions_new.jsonl`, về các bệnh không có trong bộ trên và chốt trước khi chạy lần nào. RAG và GraphRAG bằng nhau: fact@1 0,889, fact@3 1,000, fact@6 1,000. Bật graph không đổi hạng câu nào.
- Cả hai bộ do AI soạn từ bài trong kho và mỗi câu chỉ hỏi một dữ kiện, nên quá dễ để so sánh tiếp. Bước tiếp theo là dùng bộ câu hỏi công khai.

Chạy lại: `python -m eval.qa.deep ket_qua.jsonl`, dùng cùng biến môi trường với phần Chạy đánh giá. Thêm `--questions eval/qa/deep_questions_new.jsonl` để dùng bộ 45 câu. Không chỉnh cấu hình theo bộ này.

## Tìm đúng bài

60 câu có đáp án trong `eval/qa/questions.jsonl`, kho 1.017 bài tóm tắt, graph phủ 296 bài:

| Luồng | Chế độ | hit@1 | hit@3 | hit@6 | mrr | all@6 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Tìm bằng câu hỏi gốc | RAG | 0,900 | 0,967 | 0,967 | 0,933 | 0,883 |
| | GraphRAG | 0,917 | 0,967 | 0,967 | 0,942 | 0,850 |
| **Viết lại câu hỏi** | RAG | 0,967 | 0,983 | 1,000 | 0,978 | 0,917 |
| | GraphRAG | 0,983 | 1,000 | 1,000 | 0,992 | 0,950 |
| Viết lại câu hỏi, câu gõ không dấu | RAG | 0,917 | 0,950 | 0,967 | 0,937 | 0,817 |
| | GraphRAG | 0,917 | 0,967 | 0,983 | 0,942 | 0,800 |

- **Viết lại câu hỏi là thay đổi có tác dụng rõ nhất.** Khi chỉ tìm bằng vector, câu gõ không dấu tăng từ 0,267 lên 0,900 hit@1. Trên 12 cặp câu hỏi nối tiếp thử riêng, hit@1 tăng từ 0,083 lên 0,833.
- **Graph chưa chứng minh được là có ích.** Với graph 296 bài, GraphRAG hơn RAG một câu ở hit@1. Khi graph phủ đủ 1.017 bài thì kém hai câu (0,950 so với 0,983).
- **Kho và cách ghép hiện tại:** hit@6 vẫn là 1,000 ở cả hai chế độ, bật graph không đổi hạng câu nào, all@6 là 0,767 (RAG) và 0,783 (GraphRAG). hit@1 là 0,583, nhưng không so được với bảng trên: nhãn chỉ gồm bài MedlinePlus, nên trang CDC hoặc NIH về đúng bệnh đó đứng đầu vẫn bị tính là sai. Lượt này chấm RAG và GraphRAG trên cùng một lần rerank.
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
- Các bài đầy đủ của CDC và NIH chưa có graph, nên graph khó giúp được những câu cần đến chúng.
- Tìm đúng bài chưa có nghĩa là câu trả lời đúng.
