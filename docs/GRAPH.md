# Trích xuất knowledge graph

Pipeline trích xuất thực thể và quan hệ từ summary tiếng Anh. Chất lượng chưa được đo bằng bộ đáp án; cần đánh giá trước khi sử dụng. `graph_nodes` lưu tên và loại, `graph_edges` lưu quan hệ, bằng chứng nguyên văn, URL và ID tài liệu.

`graph/openie.py` chuyển thể NER, OpenIE, ý tưởng prompt và tiện ích JSON từ GFM-RAG; xem từng nguồn trong [NOTICE](../NOTICE.md). Không dùng LangChain hay eval; phản hồi được giải mã JSON và kiểm tra cấu trúc.

## Schema và quy tắc lọc

- Loại thực thể và quan hệ nằm trong `graph/schema.py` (`TYPES`, `RELATIONS`).
- Thực thể phải xuất hiện nguyên văn (không phân biệt hoa thường) trong tiêu đề hoặc đoạn văn.
- Quan hệ bị bỏ nếu predicate ngoài danh sách, chủ thể hoặc đối tượng không nằm trong danh sách thực thể, hoặc bằng chứng không nằm trong đoạn gốc.
- Tối đa 30 triple mỗi đoạn được yêu cầu trong prompt; triple trùng bị loại.

## Cách chạy

Áp dụng `graph/migrations/001_graph.sql` trên PostgreSQL trước khi ghi. Cấu hình endpoint bằng `OPENAI_BASE_URL` hoặc `OPENROUTER_BASE_URL`, khóa bằng `OPENAI_API_KEY` hoặc `OPENROUTER_API_KEY`, model bằng `GRAPH_LLM_MODEL` hoặc `--model`. Không tự đọc `.env`.

    python -m graph.cli DUONG_DAN.jsonl --model TEN_MODEL --limit 3 --dry-run

Bỏ `--dry-run` để ghi PostgreSQL với `DATABASE_URL`. Dry run vẫn gửi nội dung đến endpoint LLM. JSONL gồm `id`, `title`, `source_url`, `summary`.

Kiểm thử: `python -m pytest tests/graph`. Test integration cần PostgreSQL, `TEST_DATABASE_URL` và psycopg; test tạo và xóa schema riêng.
