# Nguồn chuyển thể

GFM-RAG (https://github.com/pnthang04/gfm-rag), commit `c67c76e`, giấy phép Apache-2.0. Các tệp nguồn và đích:

- `gfmrag/graph_index_construction/ner_model/llm_ner_model.py` → `graph/openie.py`: NER.
- `gfmrag/graph_index_construction/openie_model/llm_openie_model.py` → `graph/openie.py`: OpenIE hai bước.
- `gfmrag/graph_index_construction/openie_model/base_model.py` → `graph/openie.py`: giao diện.
- `gfmrag/graph_index_construction/openie_extraction_instructions.py` → `graph/openie.py`: ý tưởng prompt.
- `gfmrag/graph_index_construction/utils.py` → `graph/openie.py`: xử lý JSON và cụm từ.

Các tệp khác chỉnh sửa cho pipeline: `graph/extract.py`, `tests/graph/test_graph.py`, `docs/GRAPH.md`, `NOTICE.md`.
