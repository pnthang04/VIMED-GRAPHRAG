# Nguồn chuyển thể

GFM-RAG (https://github.com/pnthang04/gfm-rag), commit `c67c76e`, giấy phép Apache-2.0. Các tệp nguồn và đích:

- `gfmrag/graph_index_construction/ner_model/llm_ner_model.py` → `graph/openie.py`: NER.
- `gfmrag/graph_index_construction/openie_model/llm_openie_model.py` → `graph/openie.py`: OpenIE hai bước.
- `gfmrag/graph_index_construction/openie_model/base_model.py` → `graph/openie.py`: giao diện.
- `gfmrag/graph_index_construction/openie_extraction_instructions.py` → `graph/openie.py`: ý tưởng prompt.
- `gfmrag/graph_index_construction/utils.py` → `graph/openie.py`: xử lý JSON và cụm từ.

Các tệp khác chỉnh sửa cho pipeline: `graph/extract.py`, `tests/graph/test_graph.py`, `docs/GRAPH.md`, `NOTICE.md`.

# Nguồn bài viết

- MedlinePlus, National Library of Medicine: phần tóm tắt chủ đề sức khỏe.
- Trang sức khỏe của CDC, NCI, NIDDK, NHLBI, NEI, NIMH, NICHD, NIDCD, NCCIH, Office on Women's Health và phần xét nghiệm của MedlinePlus. Mỗi trang giữ link về bài gốc; quy định sử dụng của từng nơi ghi ở `SITES` trong `scripts/crawl_gov.py`.
- Nhãn thuốc kê đơn của FDA qua [openFDA](https://open.fda.gov/license), CC0 trừ phần có ghi chú riêng. `scripts/fda_labels.py` làm sạch và rút gọn nhãn, mỗi bài giữ link về nhãn gốc. FDA không kiểm tra hay bảo trợ dự án này.

Phần chữ do các cơ quan này viết thuộc phạm vi công cộng tại Hoa Kỳ. Dự án không lấy hình ảnh. Các cơ quan trên không kiểm tra hay bảo trợ dự án này, và nội dung gốc có miễn phí trên trang của họ.
