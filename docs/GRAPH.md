# Trích xuất knowledge graph

Pipeline trích xuất thực thể và quan hệ từ summary tiếng Anh. Chưa đủ tin cậy để trả lời câu hỏi y khoa cho người dùng; xem mục Đánh giá. `graph_nodes` lưu tên và loại, `graph_edges` lưu quan hệ, bằng chứng nguyên văn, URL và ID tài liệu.

`graph/openie.py` chuyển thể NER, OpenIE, ý tưởng prompt và tiện ích JSON từ GFM-RAG; xem từng nguồn trong [NOTICE](../NOTICE.md). Không dùng LangChain hay eval; phản hồi được giải mã JSON và kiểm tra cấu trúc.

## Schema và quy tắc lọc

- Loại thực thể và quan hệ nằm trong `graph/schema.py` (`TYPES`, `RELATIONS`).
- Thực thể phải xuất hiện nguyên văn (không phân biệt hoa thường) trong tiêu đề hoặc đoạn văn.
- Chủ thể phải nằm trong danh sách thực thể hoặc là tiêu đề bài. Đối tượng phải nằm trong danh sách thực thể hoặc xuất hiện nguyên từ trong đoạn gốc.
- Bằng chứng luôn là chuỗi có thật trong bài. Trích dẫn rút gọn kiểu "Symptoms include: ... Dizziness" được dựng lại từ đoạn gốc, tối đa 1000 ký tự; không dựng được thì bỏ quan hệ.
- Bài dài được cắt theo tiêu đề dạng câu hỏi thành các phần khoảng 1500 ký tự (`split_passage`), trích từng phần rồi gộp. Prompt yêu cầu tối đa 30 triple mỗi phần; triple trùng bị loại.

## Cách chạy

Áp dụng `graph/migrations/001_graph.sql` trên PostgreSQL trước khi ghi. Cấu hình endpoint bằng `OPENAI_BASE_URL` hoặc `OPENROUTER_BASE_URL`, khóa bằng `OPENAI_API_KEY` hoặc `OPENROUTER_API_KEY`, model bằng `GRAPH_LLM_MODEL` hoặc `--model`. Không tự đọc `.env`.

    python -m graph.cli DUONG_DAN.jsonl --model TEN_MODEL --limit 3 --dry-run

Bỏ `--dry-run` để ghi PostgreSQL với `DATABASE_URL`. Dry run vẫn gửi nội dung đến endpoint LLM. JSONL gồm `id`, `title`, `source_url`, `summary`.

Nạp file graph đã trích sẵn (tự áp dụng migration, nạp lại một bài sẽ thay các quan hệ cũ của bài đó):

    python -m graph.load graph.jsonl

## Đánh giá

    python -m eval.graph.score --show

20 bài MedlinePlus chọn ngẫu nhiên, 338 quan hệ đáp án (`eval/graph/gold.txt`). Model Qwen3.5-35B-A3B:

| Cách trích | Quan hệ trích ra | Precision | Recall |
|---|---|---|---|
| Gửi nguyên bài | 250 | 0,860 | 0,568 |
| Cắt bài dài thành từng phần (`predictions.jsonl`) | 370 | 0,857 | 0,695 |

- Precision tính cả các quan hệ trùng nghĩa viết bằng tên khác nhau. Cắt phần làm một số triệu chứng của thể bệnh con bị gán cho bệnh chính.

- Đáp án và phán quyết trong `judged.tsv` do một mô hình AI (Claude) gán, không có chuyên gia y tế kiểm tra.
- 20 bài này cũng được dùng để tìm và sửa lỗi bộ lọc, nên số đo có thể lạc quan hơn trên bài mới.
- So khớp tên theo từ chung nên có thể tính đúng một số cặp chỉ gần nghĩa.

Kiểm thử: `python -m pytest tests/graph`. Test integration cần PostgreSQL, `TEST_DATABASE_URL` và psycopg; test tạo và xóa schema riêng.
