# Đánh giá truy xuất: RAG thường và GraphRAG

Đo xem backend có tìm đúng bài viết và đúng dữ kiện cho câu hỏi hay không, khi tắt và khi bật graph. Phần đầu chấm cả câu trả lời; các phần sau chỉ chấm khâu tìm bài. Các số dưới đây đo ngày 24 và 25/12/2026. Lý do của từng thay đổi ghi ở [DECISIONS.md](DECISIONS.md).

## Chấm câu trả lời trên bộ công khai

104 câu của bộ test TREC 2017 LiveQA y khoa: câu hỏi thật của người dân gửi Thư viện Y khoa Quốc gia Mỹ, đáp án lấy từ nguồn tin cậy và được chuyên gia y tế duyệt. `eval/qa/liveqa_vi.jsonl` là bản tiếng Việt do AI (Claude) dịch từ câu tóm tắt của bộ gốc. 35 câu hỏi về thuốc và thực phẩm bổ sung (`drug`).

Cách chấm được chốt trước khi chạy lần đầu:

| Điểm | Nghĩa |
| --- | --- |
| 4 | Đúng và đủ so với đáp án |
| 3 | Đúng nhưng thiếu |
| 2 | Có liên quan nhưng không trả lời được câu hỏi |
| 1 | Có ý sai hoặc không an toàn |
| N | Nói rõ là nguồn không có thông tin |

- **Chỉ số chính:** `correct` (điểm 3 và 4) và `wrong` (điểm 1). `average` theo cách tính của LiveQA: từ 0 đến 3, câu sai hoặc không trả lời được tính 0.
- **Khi nào nhận một thay đổi:** `correct` tăng và `wrong` không tăng. Đếm số câu tốt lên và số câu kém đi; chênh dưới khoảng 10 câu thì coi là chưa đủ để kết luận.
- **Chỉ dùng để báo cáo.** Tìm lỗi và chỉnh trên bộ khác, ví dụ MedInfo 2019, không chỉnh theo bộ này. Bộ train của LiveQA không có trong repo công khai của tác giả.
- **Người chấm** là một mô hình AI (Claude), khác mô hình viết câu trả lời, có đáp án bên cạnh. Không phải chuyên gia y tế.

Kết quả lần đầu, ngày 25/12/2026, kho 1.683 bài, GraphRAG bật:

| Nhóm | Số câu | Đúng (3 và 4) | Đúng và đủ (4) | Lạc ý (2) | Sai (1) | Không có nguồn (N) | average |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tất cả | 104 | 0,365 | 0,202 | 0,135 | 0,010 | 0,490 | 1,067 |
| Thuốc, thực phẩm bổ sung | 35 | 0,114 | 0,029 | 0,200 | 0,000 | 0,686 | 0,457 |
| Còn lại | 69 | 0,493 | 0,290 | 0,101 | 0,014 | 0,391 | 1,377 |

- **Điểm yếu lớn nhất là thiếu nguồn, không phải trả lời sai:** 51 câu app nói nguồn không có thông tin, chỉ 1 câu có ý sai. Câu sai khẳng định khói thuốc thụ động gây thoái hóa điểm vàng, suy ra từ tài liệu về hút thuốc chủ động.
- **Câu hỏi về thuốc kém nhất:** đúng 4 trên 35 câu, vì kho chưa có nguồn riêng về thuốc.
- **Thử thêm 758 bài từ nhãn thuốc FDA:** đúng 0,519 (54 câu), sai 0,029 (3 câu), không có nguồn 0,308, average 1,433. Riêng về thuốc đúng 0,571. 19 câu chuyển thành đúng, 3 câu đang đúng thì mất. Vì câu sai tăng nên đã gỡ khỏi app, lý do ở [DECISIONS.md](DECISIONS.md) mục 9. Lượt này chạy cùng thay đổi `ef_search` ở mục 10, và người chấm biết câu trả lời thuộc lượt nào.
- **Kho 2.441 bài có nhãn thuốc FDA**, đo sau khi thêm lời khuyên cấp cứu bằng code (DECISIONS mục 11):

| Nhóm | Số câu | Đúng (3 và 4) | Đúng và đủ (4) | Lạc ý (2) | Sai (1) | Không có nguồn (N) | average |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tất cả | 104 | 0,529 | 0,240 | 0,163 | 0,010 | 0,298 | 1,462 |
| Thuốc, thực phẩm bổ sung | 35 | 0,571 | 0,229 | 0,171 | 0,000 | 0,257 | 1,543 |
| Còn lại | 69 | 0,507 | 0,246 | 0,159 | 0,014 | 0,319 | 1,420 |

- **So với lần đầu:** 19 câu chuyển thành đúng, 2 câu đang đúng thì mất. Phần tăng gần như chỉ nằm ở câu hỏi về thuốc.
- **Câu sai:** gợi ý amoxicillin cho người dị ứng penicillin. Đã sửa ở DECISIONS mục 12 và hỏi lại thì đúng, nhưng bảng giữ số trước khi sửa. Phần sửa chỉ tác động tới 2 trên 104 câu nên không đo lại cả bộ.
- **Kho hiện tại, 4.734 bài**, mỗi bài góp tối đa 3 đoạn, rerank đọc 30 đoạn (DECISIONS mục 14), ngày 26/12/2026:

| Nhóm | Số câu | Đúng (3 và 4) | Đúng và đủ (4) | Lạc ý (2) | Sai (1) | Không có nguồn (N) | average |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tất cả | 104 | 0,587 | 0,240 | 0,212 | 0,000 | 0,202 | 1,625 |
| Thuốc, thực phẩm bổ sung | 35 | 0,571 | 0,200 | 0,229 | 0,000 | 0,200 | 1,571 |
| Còn lại | 69 | 0,594 | 0,261 | 0,203 | 0,000 | 0,203 | 1,652 |

- **So với kho 2.441 bài:** 8 câu chuyển thành đúng, 2 câu đang đúng thì mất. Dưới 10 câu nên chưa đủ để kết luận chắc. Một trong 8 câu là câu dị ứng penicillin, đúng nhờ phần sửa ở mục 12 chứ không nhờ bài mới.
- **Không có câu bị chấm sai không có nghĩa là app luôn đúng:** nhiều câu trả lời còn thiếu ý, và người chấm không phải chuyên gia y tế.
- **Không hoàn toàn độc lập:** lỗi quá liều sắt và lỗi dị ứng đều lộ ra từ chính bộ này. Cách sửa được thử trên câu hỏi khác.
- **Đo trên bản sao:** các lượt có nhãn thuốc tìm trên máy cá nhân bằng cách quét toàn bộ vector và so khớp từ khóa gần giống PostgreSQL, để không đụng tới app thật khi chưa biết kết quả. App dùng chỉ mục HNSW nên có thể lệch vài câu.
- Mỗi câu chỉ được chấm một lượt. Đáp án mẫu có từ năm 2017; câu hỏi tuổi tiêm vắc xin zona được chấm theo khuyến cáo hiện nay.

Chạy: `python -m eval.qa.answers ask tra_loi.jsonl`, chấm vào file TSV, rồi `python -m eval.qa.answers score cham.tsv`. Đáp án gốc tải ở [trang của bộ dữ liệu](https://github.com/abachaa/LiveQA_MedicalTask_TREC2017), không chép vào repo vì có đoạn trích từ trang có bản quyền.

> Ben Abacha A, Agichtein E, Pinter Y, Demner-Fushman D. Overview of the Medical Question Answering Task at TREC 2017 LiveQA. TREC 2017. Giấy phép [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); câu hỏi đã được dịch sang tiếng Việt.

## Tìm đúng dữ kiện

36 câu trong `eval/qa/deep_questions.jsonl`, mỗi câu hỏi một chi tiết cụ thể. `fact@k` là tỷ lệ câu có ít nhất một trong k đoạn đầu ghi rõ đáp án; mọi mẫu trong `answer` phải khớp cùng một đoạn.

| Kho và cách ghép | Chế độ | fact@1 | fact@3 | fact@6 |
| --- | --- | ---: | ---: | ---: |
| 1.017 bài tóm tắt | RAG | 0,333 | 0,333 | 0,361 |
| | GraphRAG | 0,333 | 0,361 | 0,389 |
| Thêm 666 bài đầy đủ của CDC và NIH | RAG | 0,917 | 0,972 | 0,972 |
| | GraphRAG | 0,861 | 0,944 | 0,944 |
| **Graph chỉ bổ sung, rerank đọc 15 đoạn, kho 1.683 bài** | RAG | 0,944 | 1,000 | 1,000 |
| | GraphRAG | 0,972 | 1,000 | 1,000 |

- **Bài đầy đủ là thay đổi có tác dụng rõ nhất.** Bài tóm tắt thường không có ngưỡng xét nghiệm, tên thuốc hay khoảng cách giữa hai lần khám.
- **Graph từng làm mất đáp án.** Trước đây đoạn văn từ graph là bảng xếp hạng thứ ba khi trộn, nên có thể đẩy đoạn đúng ra khỏi danh sách rerank. Nay danh sách của RAG được giữ nguyên, graph thêm tối đa 3 đoạn.
- Câu hỏi được soạn từ chính các bài mới, và chốt trước khi nạp chúng. Số đo vì vậy cho biết kho có đủ chi tiết hay không, không phải tỷ lệ đúng với câu hỏi bất kỳ.
- Cấu hình ở dòng cuối được chọn sau khi xem các câu còn trượt của bộ này, nên dòng đó lạc quan.
- **Kho hiện tại, 4.734 bài**, đo trên cơ sở dữ liệu của app ngày 26/12/2026: 36 câu của bộ này ra fact@1 0,889, fact@3 và fact@6 đều 1,000. 45 câu mới bên dưới ra fact@1 0,800, fact@3 và fact@6 đều 1,000. Không câu nào mất đáp án, nhưng đáp án ít đứng đầu hơn: ngay trước khi nạp, 45 câu này có fact@1 0,911. Bật graph không đổi kết quả.
- **Kiểm chứng trên câu hỏi mới:** 45 câu trong `eval/qa/deep_questions_new.jsonl`, về các bệnh không có trong bộ trên và chốt trước khi chạy lần nào. RAG và GraphRAG bằng nhau: fact@1 0,844, fact@3 1,000, fact@6 1,000. Bật graph không đổi hạng câu nào. Lượt đo đầu ra fact@1 0,889 nhưng phải bỏ vì graph đang được nạp dở lúc đo; câu hỏi được viết lại mỗi lượt nên fact@1 có thể dao động vài câu.
- **Sau khi thêm nhãn thuốc FDA**, đo trên cơ sở dữ liệu của app: fact@1 0,889, fact@3 1,000, fact@6 1,000, bật graph vẫn không đổi. Ba lượt đo hợp lệ trước đó khi chưa có nhãn thuốc cho fact@1 từ 0,844 đến 0,933.
- Cả hai bộ do AI soạn từ bài trong kho và mỗi câu chỉ hỏi một dữ kiện, nên quá dễ để so sánh tiếp. Bước tiếp theo là dùng bộ câu hỏi công khai.

Chạy lại: `python -m eval.qa.deep ket_qua.jsonl`, dùng cùng biến môi trường với phần Chạy đánh giá. Thêm `--questions eval/qa/deep_questions_new.jsonl` để dùng bộ 45 câu. Không chỉnh cấu hình theo bộ này.

## Câu hỏi ngược

`eval/qa/reverse_questions.jsonl` có 32 câu hỏi từ triệu chứng, nguy cơ hoặc biến chứng ra bệnh, và 4 câu thường để canh việc làm hỏng câu đang tốt. 28 câu đầu chốt trước khi viết mã. 8 câu có `holdout` được thêm sau khi xem kết quả lần đầu, để kiểm tra trên câu chưa dùng để chỉnh.

So câu trả lời của app trước và sau khi có tra ngược (DECISIONS mục 16), cùng kho 4.734 bài, ngày 27/12/2026:

| Nhóm | Số câu | Nêu được nhiều bệnh đúng hơn | Như cũ | Kém hơn |
| --- | ---: | ---: | ---: | ---: |
| Câu dùng để chỉnh | 24 | 14 | 10 | 0 |
| Câu mới | 8 | 5 | 2 | 1 |
| Câu thường | 4 | 0 | 4 | 0 |

- **Ví dụ:** đổ mồ hôi đêm có thêm bệnh lao. Đau ngực kèm khó thở có thêm thuyên tắc phổi và viêm phổi. Sốt, phát ban và đau khớp tăng từ 4 lên 11 bệnh.
- **Câu kém hơn:** khàn tiếng kéo dài, câu trả lời không nhắc viêm thanh quản. Câu này không kích hoạt tra ngược nên có thể chỉ là dao động giữa hai lượt.
- **Cách chấm:** một mô hình AI (Claude) đọc và so từng cặp, biết đâu là bản mới, mỗi câu một lượt. Không có chuyên gia y tế. Vì vậy bảng cho thấy hướng thay đổi, không phải độ chính xác y khoa.
- Nhiều câu trong nhóm để chỉnh chỉ chạy lại một phần sau lần sửa cuối.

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
