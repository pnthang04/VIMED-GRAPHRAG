# Trích xuất knowledge graph

Pipeline trích xuất thực thể và quan hệ từ summary tiếng Anh. Quan hệ do mô hình trích nên có thể sai hoặc thiếu; xem mục Đánh giá. Backend chỉ dùng quan hệ làm tham khảo, luôn kèm câu bằng chứng và nguồn. `graph_nodes` lưu tên và loại, `graph_edges` lưu quan hệ, bằng chứng nguyên văn, URL và ID tài liệu.

`graph/openie.py` chuyển thể NER, OpenIE, ý tưởng prompt và tiện ích JSON từ GFM-RAG; xem từng nguồn trong [NOTICE](../NOTICE.md). Không dùng LangChain hay eval; phản hồi được giải mã JSON và kiểm tra cấu trúc.

## Schema và quy tắc lọc

- Loại thực thể và quan hệ nằm trong `graph/schema.py` (`TYPES`, `RELATIONS`).
- Thực thể phải xuất hiện nguyên văn (không phân biệt hoa thường) trong tiêu đề hoặc đoạn văn.
- Chủ thể phải nằm trong danh sách thực thể hoặc là tiêu đề bài. Đối tượng phải nằm trong danh sách thực thể hoặc xuất hiện nguyên từ trong đoạn gốc.
- Bằng chứng luôn là chuỗi có thật trong bài. Trích dẫn rút gọn kiểu "Symptoms include: ... Dizziness" được dựng lại từ đoạn gốc, tối đa 1000 ký tự; không dựng được thì bỏ quan hệ.
- Bài dài được cắt theo tiêu đề dạng câu hỏi thành các phần khoảng 1500 ký tự (`split_passage`), trích từng phần rồi gộp. Prompt yêu cầu tối đa 30 triple mỗi phần; triple trùng bị loại.

## Cách chạy

Khi dùng `graph.cli` để ghi, áp dụng lần lượt các file trong `graph/migrations/` trên PostgreSQL trước (cần extension pgvector). Cấu hình endpoint bằng `OPENAI_BASE_URL` hoặc `OPENROUTER_BASE_URL`, khóa bằng `OPENAI_API_KEY` hoặc `OPENROUTER_API_KEY`, model bằng `GRAPH_LLM_MODEL` hoặc `--model`. Không tự đọc `.env`.

    python -m graph.cli DUONG_DAN.jsonl --model TEN_MODEL --limit 3 --dry-run

Bỏ `--dry-run` để ghi PostgreSQL với `DATABASE_URL`. Dry run vẫn gửi nội dung đến endpoint LLM. JSONL gồm `id`, `title`, `source_url`, `summary`.

Nạp file graph đã trích sẵn (tự áp dụng migration; nạp lại một bài sẽ thay các quan hệ cũ của bài đó và giữ embedding của node đã có):

    python -m graph.load graph.jsonl

## Dùng graph khi trả lời

Route `hybrid` và `knowledge` dùng lại vector của câu tìm kiếm, không gọi thêm mô hình (`backend/app/services/rag_service.py`):

1. Tìm 10 node gần câu hỏi nhất theo `graph_nodes.embedding` (cột do `002_node_embedding.sql` thêm). Node chưa có embedding bị bỏ qua.
2. Lấy các quan hệ nối trực tiếp với những node đó, tối đa 50. Chỉ lấy quan hệ có `doc_id` trùng `id` của một bài trong bảng `knowledge` thuộc workspace đang hỏi, nên workspace không thấy dữ liệu của nhau.
3. Tối đa 3 đoạn văn gần câu hỏi nhất của các bài này được thêm vào danh sách rerank, sau 15 đoạn từ vector và full-text. Graph không thay chỗ đoạn nào.
4. Tối đa 8 quan hệ, kèm bằng chứng cắt ở 300 ký tự, được đưa vào prompt với số nguồn [n].

Bài chưa có graph vẫn được tìm như bình thường. Khi chưa nạp graph hoặc thiếu cột embedding, backend bỏ qua bước này. Tắt bằng `GRAPH_ENABLED=false`. So sánh có và không có graph bằng `POST /api/v1/workspaces/{workspace_id}/retrieve` với `graph` là `true` hoặc `false`. Kết quả so sánh: [EVAL.md](EVAL.md).

## Đánh giá

    python -m eval.graph.score --show

20 bài MedlinePlus chọn ngẫu nhiên, 338 quan hệ đáp án (`eval/graph/gold.txt`). Model Qwen3.5-35B-A3B:

| Cách trích | Quan hệ trích ra | Precision | Recall |
|---|---|---|---|
| Gửi nguyên bài | 250 | 0,860 | 0,568 |
| Cắt bài dài thành từng phần (`predictions.jsonl`) | 373 | 0,850 | 0,713 |

- Precision tính cả các quan hệ trùng nghĩa viết bằng tên khác nhau. Cắt phần làm một số triệu chứng của thể bệnh con bị gán cho bệnh chính.

- Đáp án và phán quyết trong `judged.tsv` do một mô hình AI (Claude) gán, không có chuyên gia y tế kiểm tra.
- 20 bài này cũng được dùng để tìm và sửa lỗi bộ lọc, nên số đo có thể lạc quan hơn trên bài mới.
- So khớp tên theo từ chung nên có thể tính đúng một số cặp chỉ gần nghĩa.

### Tên bệnh, so với nhãn của chuyên gia

100 tóm tắt PubMed trong tập test của NCBI Disease, một bộ dữ liệu do người gán nhãn. Bộ này chưa từng được dùng để chỉnh prompt hay bộ lọc, và luật chấm được chốt trước khi có kết quả:

| Cách khớp | Precision | Recall | F1 |
|---|---|---|---|
| Trùng tên | 0,779 | 0,434 | 0,557 |
| Tên này chứa tên kia | 0,960 | 0,579 | 0,723 |

Tên được trích phần lớn là đúng, nhưng còn bỏ sót nhiều. Tóm tắt nghiên cứu khó hơn bài viết cho người bệnh, nên số này không thay cho bảng ở trên. Cách chạy ghi trong `eval/graph/entities.py`.

> Doğan RI, Leaman R, Lu Z. NCBI disease corpus: a resource for disease name recognition and concept normalization. *J Biomed Inform*. 2014;47:1–10.

Kiểm thử: `python -m pytest tests/graph`. Test integration cần PostgreSQL có pgvector, `TEST_DATABASE_URL` và psycopg; test tạo và xóa schema riêng.
