<div align="center">
<img src="frontend/public/favicon.svg" width="72" alt="">

# ViMed-GraphRAG

**Hỏi đáp y khoa bằng tiếng Việt, câu trả lời dẫn link về bài gốc.**<br>
Tìm trong 4.734 bài của MedlinePlus, CDC, NIH và nhãn thuốc FDA bằng vector, từ khóa và knowledge graph.

[![CI](https://github.com/pnthang04/VIMED-GRAPHRAG/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/pnthang04/VIMED-GRAPHRAG/actions/workflows/ci.yml)
![Python 3.11](https://img.shields.io/badge/Python-3.11-3776ab)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)
![pgvector](https://img.shields.io/badge/PostgreSQL-pgvector-4169e1)
![Render](https://img.shields.io/badge/deploy-Render-46e3b7)

[**Triển khai**](docs/DEPLOY.md) · [Knowledge graph](docs/GRAPH.md) · [Đánh giá](docs/EVAL.md) · [API](docs/API.md) · [English](README.en.md)

<img src="docs/images/demo.gif" width="760" alt="Hỏi ViMed một câu tiếng Việt, câu trả lời hiện dần kèm số nguồn và link MedlinePlus">
</div>

> [!WARNING]
> Đây là dự án học tập, chưa được chuyên gia y tế kiểm định. Thông tin chỉ để tham khảo, không thay thế bác sĩ. Cấp cứu gọi **115**. Không nhập dữ liệu bệnh nhân.

## Có gì trong dự án

| | |
|---|---|
| **Trang chat** | Chainlit. Chữ hiện dần, mỗi ý có số nguồn, có đăng nhập và chặn dò mật khẩu. |
| **Backend** | FastAPI. Hiểu câu hỏi nối tiếp và tiếng Việt không dấu, tìm trong nguồn tiếng Anh, chặn liều thuốc không có trong nguồn. |
| **Knowledge graph** | Qwen3.5-35B trích quan hệ từ bài viết. Chỉ giữ quan hệ có câu bằng chứng nguyên văn. |
| **Đánh giá** | 183 câu hỏi tiếng Việt để so RAG với GraphRAG, 338 quan hệ đáp án để chấm graph. |
| **Vận hành** | CI chạy cả stack trong 512 MB RAM, đóng gói image rồi Render tự cập nhật. Trace bằng LangSmith khi cần. |

## Chạy trong hai phút

Cần Docker, Docker Compose v2 và một khóa [OpenRouter](https://openrouter.ai).

```sh
cp .env.example .env            # điền DB_PASSWORD, API_KEY, OPENROUTER_API_KEY
docker compose up --build -d
```

Trang chat ở <http://127.0.0.1:8510>, Swagger ở <http://127.0.0.1:8508/docs>. Kho lúc đầu trống, thêm tài liệu qua [API](docs/API.md): TXT, CSV, PDF có text, DOCX, XLSX.

Đưa lên mạng miễn phí bằng Render và Neon: [hướng dẫn từng bước](docs/DEPLOY.md). Mọi biến môi trường: [Cấu hình](docs/CONFIG.md).

## Kết quả

**Tìm đúng dữ kiện.** 36 câu hỏi tiếng Việt về một chi tiết cụ thể: ngưỡng xét nghiệm, tên thuốc, bao lâu làm một lần. Một câu chỉ tính là đạt khi một trong 6 đoạn đưa cho mô hình đọc ghi rõ đáp án:

| Kho bài viết | RAG | GraphRAG |
|---|---:|---:|
| 1.017 bài tóm tắt của MedlinePlus | 36,1% | 38,9% |
| Thêm 666 bài đầy đủ của CDC và NIH | 97,2% | 94,4% |
| Thêm bài, và graph chỉ bổ sung đoạn (hiện tại) | **100%** | **100%** |

Câu hỏi được soạn từ chính các bài mới, và dòng cuối được chỉnh theo hai câu còn trượt của bộ này. Các số này cho thấy kho đã có đủ chi tiết, không có nghĩa là câu hỏi nào cũng tìm được. Trên 45 câu mới về các bệnh khác, chưa từng dùng để chỉnh, RAG và GraphRAG đều tìm được đáp án ở cả 45 câu.

**Tìm đúng bài.** Với 60 câu hỏi chung, câu nào cũng có bài đúng trong 6 đoạn. Trên cả hai bộ, **graph chưa làm kết quả tìm kiếm tốt hơn RAG thường**. Graph có ích ở việc khác: trả lời câu hỏi ngược như "những bệnh nào gây đổ mồ hôi đêm", nơi phải gom từ nhiều bài ([số đo](docs/EVAL.md#câu-hỏi-ngược)). Hai bước giúp nhiều nhất là thêm bài đầy đủ và viết lại câu hỏi thành câu tìm kiếm tiếng Anh.

**Trích quan hệ.** Chấm trên 20 bài MedlinePlus chọn ngẫu nhiên. Cắt bài dài thành từng phần đã nâng recall từ 56,8% lên 71,3%:

| Precision | Recall | Quan hệ trích được | Quan hệ đáp án |
|---:|---:|---:|---:|
| 85,0% | 71,3% | 373 | 338 |

Khi đọc các số này cần biết: câu hỏi và đáp án do mô hình AI soạn, **không có chuyên gia y tế kiểm tra**. Các bộ này cũng được dùng để tìm lỗi và chọn thiết kế, nên kết quả lạc quan hơn so với câu hỏi mới. Chưa có phép đo nào chấm nội dung câu trả lời.

[Cách đo truy xuất](docs/EVAL.md) · [Cách chấm graph](docs/GRAPH.md) · [Vì sao làm như vậy](docs/DECISIONS.md)

## Cách hoạt động

```mermaid
flowchart LR
    Q["Câu hỏi"] --> W["Viết lại thành<br/>câu tìm kiếm tiếng Anh"]
    W --> V["Vector"]
    W --> K["Graph<br/>nút gần nhất, một bước"]
    Q --> F["Full-text"]
    V --> R["Gộp hạng, rerank<br/>còn 6 đoạn"]
    K --> R
    F --> R
    R --> L["DeepSeek V4 Flash<br/>viết câu trả lời"]
    L --> D["Chặn liều thuốc<br/>không có trong nguồn"]
    D --> A["Câu trả lời<br/>kèm số nguồn"]
```

- **Viết lại câu hỏi trước khi tìm.** "Điều trị thế nào?" sau một câu về hen suyễn trở thành "asthma treatment". Nhờ vậy câu hỏi nối tiếp và câu gõ không dấu vẫn tìm đúng bài.
- **Ba cách tìm bù cho nhau.** Vector tìm theo nghĩa, graph thêm bài về các bệnh có liên quan, full-text dành cho tài liệu và FAQ tiếng Việt tự tải lên.
- **Chỉ nói điều có trong nguồn.** Prompt yêu cầu gắn số nguồn sau mỗi ý và nói thẳng khi nguồn không có thông tin. Trang chat chỉ liệt kê những bài thật sự được trích.
- **Không bịa liều thuốc.** Câu nào nêu liều lượng mà con số không có trong nguồn sẽ bị bỏ trước khi hiện ra.
- **Một cơ sở dữ liệu.** Bài viết, vector, graph, hội thoại và chi phí đều nằm trong PostgreSQL, không cần thêm graph database.
- **Chi phí có trần.** Mỗi câu tốn khoảng 0,0022 USD. Có giới hạn số câu mỗi ngày và độ dài câu trả lời, ghi lại token và số tiền của từng lượt gọi.

## Dữ liệu

| Bài viết | Đoạn văn | Quan hệ | Bài đã trích graph |
|---:|---:|---:|---:|
| 4.734 | 38.801 | 19.090 | 1.017 |

- **1.017 bài tóm tắt** từ [tệp XML chính thức của MedlinePlus](https://medlineplus.gov/xml.html) ngày 23/12/2026.
- **2.959 bài đầy đủ** của CDC, các viện thuộc NIH, Office on Women's Health và phần xét nghiệm của MedlinePlus, lấy ngày 24/12/2026. Phần này chưa có graph.
- **758 bài về thuốc** chuyển từ nhãn thuốc kê đơn của FDA qua [openFDA](https://open.fda.gov/), lấy ngày 25/12/2026. Phần này chưa có graph.

Bài viết không nằm trong repo. Nguồn và quy định sử dụng ghi ở [NOTICE.md](NOTICE.md).

> Source: MedlinePlus, National Library of Medicine. Thông tin lấy từ [MedlinePlus.gov](https://medlineplus.gov/).

Phần tóm tắt chủ đề thuộc phạm vi công cộng theo [quy định sử dụng của MedlinePlus](https://medlineplus.gov/about/using/usingcontent/). Dự án không dùng bách khoa A.D.A.M., chuyên khảo thuốc hay hình ảnh có bản quyền. National Library of Medicine, CDC và NIH không kiểm tra hay bảo trợ dự án này.

## Giới hạn

- **Câu trả lời có thể sai dù có dẫn nguồn.** Cần đọc lại bài gốc. Trên 104 câu hỏi thật của bộ LiveQA, app đúng 61 câu, không câu nào bị chấm là sai, 21 câu nói không có nguồn; người chấm là AI, xem [docs/EVAL.md](docs/EVAL.md).
- Nhãn thuốc theo quy định của Mỹ, chưa có thuốc không kê đơn. Tên và liều có thể khác thuốc bán ở Việt Nam.
- Graph mới trích từ 1.017 bài tóm tắt, chưa có các bài đầy đủ, và còn bỏ sót nhiều quan hệ.
- Trang chat dùng một tài khoản chung, chưa phân quyền từng người.
- Máy chủ miễn phí tự ngủ khi không ai dùng, câu hỏi đầu tiên có thể phải chờ khoảng một phút.
- Câu hỏi được gửi tới nhà cung cấp mô hình, và tới LangSmith nếu bật. Hội thoại được lưu trong cơ sở dữ liệu.
- Chưa đọc được PDF scan.

## Phát triển

```sh
python -m pytest tests                                       # graph, đánh giá, trang chat, script
cd backend && python -m pytest tests -m "not integration"    # backend, không cần cơ sở dữ liệu
```

CI chạy thêm test tích hợp với PostgreSQL thật và smoke test cả stack. CI dùng mô hình giả lập, không đánh giá độ chính xác y khoa.

| Thư mục | Nội dung |
|---|---|
| [`backend/`](backend) | API, truy hồi, gọi mô hình, giới hạn chi phí |
| [`frontend/`](frontend) | Trang chat |
| [`graph/`](graph) | Trích, lọc và nạp knowledge graph |
| [`eval/`](eval) | Bộ câu hỏi, đáp án và script chấm điểm |
| [`scripts/`](scripts) | Thu thập và nạp bài viết, chạy GPU trên Kaggle |
| [`docs/`](docs) | Triển khai, cấu hình, API, graph, đánh giá, sổ quyết định |
| [`research/`](research) | Mã nghiên cứu giai đoạn cũ, không nằm trong ứng dụng |

## Nguồn gốc mã

Backend và trang chat phát triển từ APIChatbotLang, dự án chatbot của nhóm. `graph/openie.py` chuyển thể từ GFM-RAG theo Apache-2.0, chi tiết ở [NOTICE.md](NOTICE.md). Repo chưa có giấy phép cho phần mã còn lại; phần liên quan GFM-RAG trong `research/` cần xác nhận nguồn gốc trước khi phân phối lại.
