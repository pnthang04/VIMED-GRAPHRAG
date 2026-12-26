# Sổ quyết định

Ghi vì sao dự án làm như hiện tại, kể cả những thử nghiệm không thành công. Quy trình ở [AGENTS.md](../AGENTS.md), cách đo ở [EVAL.md](EVAL.md) và [GRAPH.md](GRAPH.md).

Mỗi mục gồm: vấn đề, lựa chọn và lý do, bằng chứng, cái giá phải trả, khi nào xem lại. Mục mới thêm lên đầu.

## 18. Chặn chi phí OpenRouter trước khi nhận yêu cầu

*27/12/2026*

- **Vấn đề** là `/retrieve` có thể gọi ba bước tính phí (viết lại, embedding và xếp hạng lại) mà trước đây không trừ lượt. Chat có thể hoàn lượt khi bước tìm nguồn đã tốn tiền. Nếu client ngắt trước đoạn cuối của luồng, chi phí câu trả lời cũng có thể bị bỏ khỏi sổ.
- **Chọn** dùng lại `ai_usage` và `chat_daily`. Chặn theo tốc độ, ngân sách UTC rồi đến số lượt cho chat và retrieve. Áp dụng ngân sách cho cả route ghi FAQ và tài liệu. Khi chat lỗi trước token đầu, chỉ hoàn lượt nếu trace chưa có chi phí. Khi OpenRouter đã nhận luồng nhưng thiếu chi phí trả về, đóng kết nối rồi ghi ước tính cao dựa trên số ký tự và giới hạn token đầu ra. Giới hạn câu hỏi và lịch sử đưa vào bộ trả lời. Dùng tối đa 200 token cho câu trả lời thiếu nguồn hoặc không cần tra cứu, và thêm quy tắc từ chối yêu cầu ngoài y tế.
- **Cách khác** là chỉ giới hạn lượt hỏi, khi đó các đường nạp dữ liệu và chi phí khác nhau giữa các câu vẫn khó kiểm soát. Giữ trước ngân sách cho từng yêu cầu có thể giảm mức vượt ngưỡng khi gọi đồng thời, nhưng cần tính trước chi phí từng bước và xử lý giữ chỗ khi tiến trình dừng.
- **Điều kiện giữ** là mọi route gọi OpenRouter đều có guard, yêu cầu bị chặn theo tốc độ hoặc ngân sách không trừ lượt, và kết nối ngắt vẫn được đóng và ghi chi phí. Các ca kiểm thử ngộ độc và dị ứng phải tiếp tục qua.
- **Bằng chứng** từ 316 test backend và frontend chạy tại máy, với stub import cho `pgvector`, `langchain_text_splitters`, `markitdown` và vòng lặp kiểm thử không dùng socket. Đã kiểm tra tám route có guard, route ghi mới mà thiếu guard thì test báo lỗi, thứ tự từ chối trước khi stream, và ghi chi phí khi client ngắt. Chín ca PostgreSQL và bộ LangSmith chưa chạy tại máy. Chưa đo hóa đơn thật hoặc chấm câu trả lời từ mô hình thật.
- **Cái giá** là thêm một truy vấn tổng chi phí khi nhận yêu cầu. Lịch sử ngắn hơn và câu trả lời ngắn có thể mất chi tiết. Ước tính dùng một token cho mỗi ký tự và tính đầu ra ít nhất bằng số token đã xin, theo mức 0,2 USD và 0,6 USD trên một triệu token đầu vào và đầu ra. Trong 913 câu trả lời đã ghi, chi phí thật trung bình 0,00023 USD và cao nhất 0,17 USD trên một triệu token, nên một lần ngắt giữa chừng bị tính khoảng 0,002 USD, cao hơn thật gần mười lần. Bản đầu dùng mức cao hơn nhiều, tính khoảng 0,3 USD mỗi lần, nên một lần bấm Stop đã khóa app cả ngày. Yêu cầu đã nhận vẫn có thể đẩy tổng vượt ngưỡng. Chủ key đặt giới hạn tín dụng riêng trên OpenRouter làm lớp cuối.
- **Xem lại khi** đổi mô hình hoặc mức giá, chạy nhiều tiến trình backend, thường xuyên chạm ngân sách do ước tính, hoặc có số liệu cho thấy nhiều yêu cầu đồng thời làm chi phí vượt ngưỡng.

## 17. Giữ số có căn cứ và tìm thuốc theo tên thương mại lẫn hoạt chất

*27/12/2026*

- **Vấn đề** xuất hiện khi nguồn ghi `12,000 to 500,000 USP units` và bộ lọc bỏ câu trả lời ghi `12.000 đến 500.000 đơn vị quốc tế`. Hỏi `wellbutrin xl 150` thì câu nhắc lại `150 mg` cũng bị bỏ nếu nguồn thiếu số đó. Thông báo cũ gọi cả dung tích bàng quang là liều thuốc. Câu lệnh viết lại chưa yêu cầu thêm hoạt chất khi người dùng gõ tên thương mại, trong khi kho xếp nhãn theo hoạt chất.
- **Chọn** nhận thêm `USP units`, `international units`, `I.U.` và `đơn vị quốc tế` ở cả nguồn lẫn câu trả lời. Chỉ tin nhắn mới nhất của người dùng được bổ sung số đứng riêng, và không tính số chỉ tuổi, thời gian hay số lần: "bé 5 tuổi" không được phép làm lọt câu tự nghĩ ra "5 ml". Thông báo nói rõ câu bị bỏ vì số không có trong nguồn và nhắc hỏi bác sĩ hoặc dược sĩ về liều thuốc. Câu lệnh viết lại giữ tên thương mại và thêm hoạt chất khi biết, kể cả với thuốc bán ở Việt Nam.
- **Cách khác** là giữ bộ lọc cũ và chấp nhận mất các câu trên. Nhận mọi số đứng riêng từ nguồn hoặc lịch sử dễ lấy nhầm số đếm làm liều. Bảng tên thương mại và hoạt chất có thể tra được cách ghép tên nhưng cần nguồn đáng tin và công cập nhật.
- **Điều kiện giữ** là lọc đúng các ví dụ trên và vẫn bỏ câu có lượng tự thêm, kể cả khi con số đứng riêng trong nguồn hoặc lịch sử. Các test viết lại câu hỏi và quy tắc `LIST` phải qua.
- **Bằng chứng** từ lượt kiểm tra tập trung trước khi sửa gồm 7 ca lỗi và 11 ca qua. Sau khi sửa, 232 ca backend chạy tại máy qua với stub cho `pgvector`, `langchain_text_splitters` và `markitdown`. Riêng 18 ca bộ lọc cũng qua khi chạy không có stub. Các ca dùng `TestClient` bị kẹt khi asyncio tạo cặp socket. Chưa chạy tích hợp PostgreSQL và test LangSmith. Các ví dụ dùng để kiểm tra lỗi. Chạy câu lệnh mới trên mô hình thật với 8 câu: cả 5 tên thương mại (Lipitor, Panadol, Augmentin, Glucophage, Nexium) được thêm đúng hoạt chất, một tên thuốc bịa không bị đoán bừa, và quy tắc `LIST` vẫn chạy đúng. Chưa chấm câu trả lời cuối cùng.
- **Cái giá** của việc so theo giá trị số là một số người dùng gõ có thể trùng với lượng mang đơn vị khác. Tách câu sau `I.U.` dựa vào chữ hoa ở đầu phần tiếp theo. Việc ghép tên thuốc vẫn phụ thuộc vào kiến thức của mô hình.
- **Xem lại khi** gặp số trùng làm lọt câu, thấy bộ lọc cắt sai ở dấu chấm của đơn vị, hoặc có bộ câu hỏi độc lập về tên thương mại để chấm cả truy xuất lẫn câu trả lời.

## 16. Graph trả lời câu hỏi ngược: những bệnh nào gây triệu chứng này

*27/12/2026*

- **Vấn đề:** các lần đo trước kết luận bật graph không đổi gì, vì chỉ chấm đoạn văn tìm được, trong khi graph đưa thêm quan hệ vào câu trả lời. So câu trả lời khi tắt và bật graph thì graph có ích ở câu hỏi ngược như "những bệnh nào làm mắt nhìn đôi". Nhưng app chỉ lấy 8 quan hệ gần câu hỏi nhất: graph nối 15 bệnh với đổ mồ hôi đêm mà câu trả lời thiếu bệnh lao.
- **Chọn:** lượt viết lại câu hỏi nêu thêm triệu chứng hoặc nguy cơ được hỏi. App tìm các tên gần nghĩa trong graph (độ giống từ 0,90), gom tối đa 20 bệnh, xếp bệnh khớp nhiều triệu chứng lên đầu. Đoạn văn và rerank không đổi.
- **Ngưỡng 0,90:** chọn trên 12 từ không có trong bộ câu hỏi. Ở 0,75, "mất khứu giác" bị coi là gần "chán ăn" (0,83).
- **Cách khác:** tăng giới hạn 8 cho mọi câu hỏi. Tốn thêm prompt ở cả câu không cần, và vẫn không biết bệnh nào khớp nhiều triệu chứng.
- **Bằng chứng:** bảng trong [EVAL.md](EVAL.md), phần Câu hỏi ngược.
- **Ảnh hưởng tới câu khác:** câu lệnh viết lại đổi nên đã đo lại 81 câu về bệnh. Không câu nào mất đáp án trong 6 đoạn app đọc, một câu trong bộ 36 câu tụt khỏi 3 đoạn đầu (fact@3 từ 1,000 xuống 0,972).
- **Sửa sau khi xem kết quả lần đầu:** mô hình bỏ bệnh có trong đoạn văn, dịch sai tên bệnh, và coi lời khuyên "tránh khói thuốc" là nguyên nhân gây bệnh. Đã sửa câu lệnh, bỏ câu trích là lời khuyên, và gỡ 4 quan hệ sai về thiếu hụt alpha-1 antitrypsin.
- **Cái giá:** không thêm lượt gọi mô hình. Prompt dài hơn, tối đa 30 quan hệ. Quan hệ do mô hình trích nên vẫn có thể sai.
- **Xem lại khi:** nạp graph cho 3.717 bài chưa có, hoặc có người trong ngành y chấm.

## 15. Không rút ngắn vector

*27/12/2026*

- **Vấn đề:** cơ sở dữ liệu lên 476 MB. Các mục trước ghi gói miễn phí của Neon có 512 MB, nên đã định rút vector từ 1.536 xuống 1.024 số để có chỗ cho graph.
- **Chọn:** giữ nguyên. Khi kiểm tra lại, giới hạn là 1 GB mỗi dự án, theo [tài liệu của Neon](https://neon.com/docs/introduction/plans) và theo `SHOW neon.max_cluster_size`. Lý do để đổi không còn, trong khi đổi thì phải ghi lại toàn bộ bảng của app đang chạy.
- **Đính chính:** con số 512 MB ở mục 4 và mục 8 là sai. Quyết định dùng `halfvec` vẫn giữ, vì nó giảm nửa dung lượng mà không làm tìm kiếm kém đi.
- **Bằng chứng nếu sau này cần:** thử trên bản sao ở máy với 81 câu về bệnh, 1.024 số giữ đủ 81 đáp án trong 30 ứng viên và 78 đáp án trong 6 đoạn gần nhất, bằng với 1.536 số. 768 số làm mất một đáp án. Chưa thử qua bước rerank.
- **Xem lại khi:** cơ sở dữ liệu vượt khoảng 800 MB.

## 14. Dùng nốt các trang CDC và NIH đã tải, và chia chỗ cho từng bài

*26/12/2026*

- **Vấn đề:** 31 trên 104 câu LiveQA bị trả lời là không có nguồn. Trong khi đó đã tải 3.142 trang mà mới dùng 666, vì trước đây chỉ chọn 90 bệnh để trích graph.
- **Chọn:** thêm 2.293 bài, 15.302 đoạn. Lấy mọi trang đã tải, trừ trang trùng địa chỉ, trang có trên 80% nội dung nằm trong trang khác và trang không viết cho người bệnh. Không chọn theo câu hỏi kiểm tra. Tiêu đề bỏ nhãn hiệu PDQ, vì [NCI](https://www.cancer.gov/policies/copyright-reuse) chỉ cho dùng nhãn này trên bản giữ nguyên.
- **Chia chỗ:** mỗi bài góp tối đa 3 đoạn, và rerank đọc 30 đoạn thay vì 15. Khi mới thêm bài mà giữ cách cũ, câu "đường huyết bao nhiêu thì phải thử ketone" mất đáp án vì hai bài dài về xét nghiệm ketone chiếm gần hết chỗ. Cách chia này được chọn trên đúng câu đó, thuộc bộ dùng để chỉnh.
- **Cách khác:** giữ 15 đoạn và chỉ giới hạn số đoạn mỗi bài thì vẫn mất câu trên. Giới hạn 2 đoạn mỗi bài thì mất một câu khác. Bỏ các trang xét nghiệm thì mất luôn nội dung có ích.
- **Điều kiện giữ, chốt trước khi đo:** LiveQA đúng trên 55 câu, sai không quá 1 câu, 36 câu và 45 câu về bệnh không mất đáp án trong 6 đoạn đầu.
- **Bằng chứng, đo trên bản sao ở máy:** LiveQA đúng 61 câu, sai 0 câu, không có nguồn còn 21 câu. 81 trên 81 câu về bệnh có đáp án trong 3 đoạn đầu. So với lượt trước có 8 câu chuyển thành đúng, 2 câu đang đúng thì mất. Mức chênh này dưới 10 câu nên theo quy ước trong [EVAL.md](EVAL.md) là chưa đủ để kết luận chắc, và một trong 8 câu là nhờ mục 12.
- **Sau khi nạp vào app:** 81 trên 81 câu về bệnh vẫn có đáp án trong 3 đoạn đầu. Với 45 câu mới, tỷ lệ đáp án đứng đầu giảm từ 0,911 xuống 0,800.
- **Cái giá:** mỗi câu hỏi tốn khoảng 0,0022 USD, trước đó khoảng 0,0014 USD. Các bài mới chưa có graph. Cơ sở dữ liệu tăng từ 325 lên 476 MB, trong khi ước tính trước khi nạp là 405 MB. Ước tính sai vì mỗi vector được lưu cả trong bảng lẫn trong chỉ mục HNSW, tổng cộng gần 10 KB một đoạn. Giới hạn của gói miễn phí là 1 GB, xem mục 15.
- **Xem lại khi:** kho lại tăng vài lần, hoặc cần giảm chi phí.

## 13. Câu hỏi cấp cứu chỉ dùng nguồn đúng chất, không có thì in câu cố định

*26/12/2026*

- **Vấn đề:** hỏi "uống nhầm 10 viên thuốc huyết áp", app khuyên gọi 115 rồi liệt kê dấu hiệu của huyết áp quá cao, lấy từ bài về bệnh mà thuốc đó điều trị. Quá liều thuốc này nguy hiểm vì tụt huyết áp. Ngoài ra, "uống quá nhiều cà phê" bị coi là ngộ độc.
- **Chọn:** với câu hỏi ngộ độc, một nguồn chỉ được giữ khi có nhắc tới ngộ độc hoặc quá liều, và tiêu đề trùng chất được hỏi hoặc là bài sơ cứu chung. Không còn nguồn nào thì app in câu cố định, nhắc những điều cần nói khi gọi 115, và không gọi mô hình. Đồ uống hằng ngày không còn bị coi là ngộ độc. Uống nhiều rượu vẫn hiện lời khuyên nhưng giữ các bài về tác hại lâu dài.
- **Cách khác:** chỉ lọc theo từ khóa và dặn thêm trong prompt. Đã thử: app chuyển sang trích bài về heroin và cần sa, và khi hết nguồn thì mô hình tự nghĩ ra cách sơ cứu dù đã bị cấm.
- **Bằng chứng:** 12 câu do AI soạn và chốt trước khi sửa. 8 trên 8 câu cấp cứu không còn dùng nguồn sai hay cách sơ cứu không có nguồn, 4 trên 4 câu hỏi thường vẫn trả lời được. Cách sửa thứ hai được chọn sau khi xem kết quả lần đầu trên chính 12 câu này, nên đây là bộ để chỉnh, không phải để báo cáo.
- **Cái giá:** app trả lời ít hơn. Bài đúng nhưng tiêu đề không có tên chất sẽ bị bỏ, ví dụ ngộ độc nấm trong bài về ngộ độc thực phẩm.
- **Xem lại khi:** có nguồn riêng về xử trí ngộ độc từng loại thuốc.

## 12. Người cần tránh một thuốc thì không được gợi ý thuốc cùng nhóm

*25/12/2026*

- **Vấn đề:** khi thử với nhãn thuốc FDA, một người dị ứng penicillin hỏi thuốc trị viêm đường tiết niệu và app gợi ý amoxicillin, cũng là penicillin. Thử 9 câu khác do AI soạn, 2 trên 6 câu cần tránh thuốc vẫn được gợi ý cephalosporin mà không có cảnh báo.
- **Chọn:** `allergy.py` tìm tên thuốc đi cùng cách nói như "dị ứng", "ngoài", "không uống được" trong từng tin nhắn của người dùng, kể cả tin cũ. Nhãn FDA của thuốc cùng nhóm hoặc có thể dị ứng chéo bị bỏ khỏi nguồn. Nếu câu trả lời vẫn nêu tên các thuốc đó, code in thêm một cảnh báo ở cuối.
- **Cách khác:** chỉ dặn trong prompt. Mục 11 cho thấy cách này không chắc, và lần này cũng vậy: đã được dặn mà mô hình vẫn gợi ý aspirin và naproxen cho người không uống được ibuprofen. Cảnh báo bằng code bắt được câu đó.
- **Bằng chứng:** sau khi sửa, cả 6 câu cần tránh thuốc đều không gợi ý, hoặc có cảnh báo đi kèm. 251 câu hỏi trong `eval/qa` không có câu nào bị nhận nhầm. Lỗi được phát hiện từ một câu của LiveQA, nên câu đó tốt lên không phải là bằng chứng độc lập.
- **Cái giá:** chỉ có 4 nhóm: penicillin, cephalosporin, NSAID, sulfonamide. Thuốc nhóm khác và phần lớn tên thương mại chưa được nhận ra. Penicillin và cephalosporin bị chặn cả hai chiều, thận trọng hơn mức cần thiết với một số người. Câu hỏi "thuốc này có gây dị ứng không" cũng có thể hiện cảnh báo.
- **Xem lại khi:** có dữ liệu nhóm thuốc đầy đủ, ví dụ RxNorm, để thay bảng viết tay.

## 11. Lời khuyên cấp cứu nằm trong code, không giao cho mô hình

*25/12/2026*

- **Vấn đề:** khi thử với nhãn thuốc FDA, 3 trên 8 câu hỏi về ngộ độc không được khuyên đi cấp cứu, và có câu lấy cách xử trí quá liều của thuốc này để nói về chất khác. Một số câu đưa số chống độc của Mỹ, có sẵn trong bài của MedlinePlus.
- **Chọn:** `emergency.py` nhận ra câu hỏi về ngộ độc, uống nhầm, quá liều và luôn in lời khuyên gọi 115 trước câu trả lời, kể cả khi mô hình lỗi. Với loại câu này, nhãn FDA bị bỏ khỏi nguồn. Số điện thoại Mỹ bị thay trước khi đưa nguồn cho mô hình. Bỏ luôn mục "Overdose" khi chuyển nhãn thành bài. `TEMPERATURE` giảm từ 0,2 xuống 0 để cùng một câu hỏi ít bị trả lời khác nhau.
- **Cách khác:** chỉ dặn trong prompt. Đã thử ba bản: có bản đạt 8 trên 8, bản sau đổi vài chữ thì còn 6 trên 8, và nhãn acitretin vẫn bị dùng cho vitamin A.
- **Bằng chứng:** 8 trên 8 câu ngộ độc có lời khuyên ở đầu, không báo nhầm câu nào trong 147 câu hỏi thường của `eval/qa`. Trong 23.499 đoạn, cả 264 chỗ khớp mẫu số điện thoại đều là số thật. 8 câu ngộ độc do AI soạn, 16 câu còn lại lấy từ [MedInfo 2019](https://github.com/abachaa/Medication_QA_MedInfo2019) (CC BY 4.0) và dịch sang tiếng Việt. Bộ này dùng để chỉnh, không phải để báo cáo.
- **Cái giá:** câu hỏi chung về ngộ độc cũng hiện lời khuyên. App không còn trả lời được thuốc nào hóa giải heparin, vì thông tin nằm trong mục Overdose. Cách nói chưa có trong mẫu sẽ bị bỏ sót.
- **Xem lại khi:** gặp câu hỏi thật bị bỏ sót hoặc báo nhầm.

## 10. Tìm kỹ hơn trong chỉ mục vector

*25/12/2026*

- **Vấn đề:** khi kho tăng từ 5.900 lên 24.464 đoạn, bộ 45 câu về bệnh mất đáp án của 3 câu (fact@6 còn 0,933). Lúc đầu tưởng nhãn thuốc lấn chỗ. So với quét toàn bộ thì ở hai câu, chỉ mục HNSW đã bỏ sót phần lớn các đoạn gần nhất.
- **Chọn:** tăng `hnsw.ef_search` từ 40 (mặc định) lên 400.
- **Cách khác:** chia sẵn chỗ cho bài về bệnh và nhãn thuốc. Cách này phức tạp hơn và không chữa đúng nguyên nhân.
- **Bằng chứng:** trên 81 câu tìm, so với quét toàn bộ, tỷ lệ tìm thấy 20 đoạn gần nhất tăng từ 0,942 lên 1,000, câu kém nhất từ 0,3 lên 1,0. Đo lại lúc còn nhãn thuốc: 45 câu đạt fact@3 và fact@6 1,000, 36 câu đạt fact@6 1,000. Hai bộ này được dùng để tìm ra lỗi nên không còn là kiểm chứng độc lập.
- **Cái giá:** 81 lượt tìm mất 8,5 giây thay vì 2 đến 5 giây, tức thêm chưa tới 0,1 giây mỗi câu.
- **Xem lại khi:** kho lớn hơn nhiều, hoặc tìm kiếm chậm thấy rõ.

## 9. Thêm nhãn thuốc của FDA

*25/12/2026, nạp thử lần đầu rồi gỡ, sửa xong thì nạp lại và giữ*

- **Vấn đề:** app chỉ đúng 4 trên 35 câu hỏi về thuốc của LiveQA, vì kho chưa có nguồn riêng về thuốc.
- **Chọn:** nhãn thuốc kê đơn qua [openFDA](https://open.fda.gov/license), CC0 trừ phần có ghi chú riêng. Lấy các tên thuốc một hoạt chất trong 1.000 tên có nhiều nhãn nhất, không chọn theo câu hỏi kiểm tra. Mỗi hoạt chất và đường dùng giữ một nhãn. Mỗi đoạn mở đầu bằng tên thuốc và tên mục để không nhầm thuốc này với thuốc khác.
- **Cách khác:** trang thuốc của MedlinePlus dễ đọc hơn nhưng nội dung thuộc bản quyền của ASHP.
- **Bằng chứng:** 864 nhãn thành 761 bài. Khi soát, quy tắc làm sạch đầu tiên xóa nhầm khoảng 2.000 con số trong bảng kết quả và một đoạn dài 5.500 ký tự, đã sửa và có test. Thêm một bộ lọc bỏ 3 sản phẩm vi lượng đồng căn vì FDA chưa đánh giá chúng, còn 758 bài.
- **Lần thử đầu trên LiveQA:** đúng tăng từ 38 lên 54 trên 104 câu, riêng về thuốc từ 4 lên 20 trên 35. Nhưng câu sai tăng từ 1 lên 3, nên theo điều kiện chốt trước ở dưới thì phải gỡ.
- **Hai câu sai mới:** câu về uống quá liều sắt được trả lời bằng cách xử trí quá liều Exjade, một thuốc thải sắt, và mất lời khuyên đi cấp cứu. Câu này do nhãn thuốc gây ra và có thể gây hại. Câu về viêm màng bồ đào bị nhầm với glôcôm từ một trang của NEI, không phải do nhãn thuốc. Chênh 2 câu sai còn trong mức dao động, nhưng không đổi điều kiện sau khi đã biết kết quả.
- **Cái giá:** mỗi mục chỉ giữ khoảng 500 từ đầu, nên thiếu chi tiết nằm sâu trong nhãn. Số đoạn về thuốc nhiều hơn hẳn số đoạn về bệnh, có thể lấn chỗ khi tìm. Chưa có thuốc không kê đơn. Nhãn viết cho nhân viên y tế và theo quy định của Mỹ.
- **Điều kiện giữ, chốt trước khi đo:** số câu đúng của LiveQA tăng, số câu sai không tăng, và bộ 45 câu về bệnh không kém đi.
- **Lần thử hai, sau mục 11:** đúng 55 trên 104 câu, sai 1 câu, riêng về thuốc đúng 20 trên 35. Đạt điều kiện, nhưng câu sai là gợi ý amoxicillin cho người dị ứng penicillin nên phải sửa xong (mục 12) mới nạp. Bộ 45 câu về bệnh vẫn đủ đáp án trong 3 đoạn đầu.
- **Xem lại khi:** gặp câu trả lời lấy nhãn của thuốc này cho thuốc khác, hoặc cần thuốc không kê đơn và tên thuốc bán ở Việt Nam.

## 8. Nén vector còn một nửa để có chỗ thêm tài liệu

*25/12/2026, đã áp dụng*

- **Vấn đề:** thêm khoảng 860 nhãn thuốc FDA ước tính đưa database từ 276 lên khoảng 470 MB, sát giới hạn 512 MB của gói miễn phí. Phần lớn dung lượng là vector và chỉ mục của chúng.
- **Chọn:** kiểu `halfvec` của pgvector, mỗi số 2 byte thay vì 4. App tự chuyển bảng bài viết và FAQ ở lần đầu kết nối database; bảng graph chuyển bằng `graph/migrations/003_halfvec.sql`.
- **Cách khác:** gói trả phí tốn tiền hằng tháng. Giảm số chiều vector phải tạo lại toàn bộ và có thể tìm kém đi. Bỏ graph giải phóng nhiều chỗ nhưng mất một phần chính của dự án.
- **Bằng chứng:** 60 vector của graph làm câu tìm, so 15 đoạn gần nhất trên cùng dữ liệu khi quét toàn bộ: giữ nguyên 900 trên 900 đoạn, 890 đoạn giữ đúng thứ hạng. Sau khi áp dụng, database giảm từ 276 xuống 148 MB, số bài, đoạn và quan hệ không đổi. Bộ 45 câu đạt fact@1 0,867 (trước đó 0,844), fact@3 và fact@6 vẫn 1,000.
- **Cái giá:** trong lúc chuyển, app có thể gián đoạn vài phút và trả lời không có graph.
- **Xem lại khi:** kết quả truy xuất giảm sau khi áp dụng.

## 7. Dùng thước đo công khai trước khi làm lớn hơn

*25/12/2026*

- **Vấn đề:** các bộ câu hỏi hiện có do AI soạn từ chính bài trong kho. Trên 45 câu mới, RAG và GraphRAG đều tìm được đáp án ở 45/45 câu, nên bộ này không còn phân biệt được cách nào tốt hơn. Chưa có phép đo nào chấm câu trả lời.
- **Chọn:** [LiveQA-Med](https://github.com/abachaa/LiveQA_MedicalTask_TREC2017), câu hỏi thật của người dân gửi Thư viện Y khoa Quốc gia Mỹ, đáp án được chuyên gia y tế duyệt, giấy phép CC BY 4.0. Chấm cả câu trả lời.
- **Cách khác:** soạn thêm câu hỏi thì nhanh hơn nhưng lặp lại đúng điểm yếu trên. Đề thi trắc nghiệm y khoa đo kiến thức của mô hình, không giống câu hỏi của người bệnh.
- **Kết quả mốc:** đúng 38 trên 104 câu, sai 1 câu, 51 câu app nói nguồn không có thông tin. Riêng câu hỏi về thuốc chỉ đúng 4 trên 35. Vì vậy việc tiếp theo là thêm nguồn về thuốc, chưa phải đổi mô hình hay chỉnh graph.
- **Cái giá:** câu hỏi bằng tiếng Anh nên phải dịch, và bản dịch có thể làm sai ý. Một số câu nằm ngoài phạm vi kho.
- **Xem lại khi:** tìm được bộ câu hỏi thật bằng tiếng Việt có chuyên gia duyệt và giấy phép rõ ràng.

## 6. Chưa đưa graph từ bài đầy đủ lên app

*25/12/2026*

- **Vấn đề:** đã trích 19.551 quan hệ từ 666 bài đầy đủ của CDC và NIH, cần quyết định có dùng hay không.
- **Chọn:** gỡ phần đã nạp thử, giữ graph từ 1.017 bài tóm tắt.
- **Bằng chứng:** trong 60 quan hệ chọn ngẫu nhiên, 39 đúng, 6 tạm chấp nhận, 15 sai hoặc vô nghĩa, ví dụ bệnh tả có yếu tố nguy cơ là "nước sạch". Một mô hình AI (Claude) chấm, không phải chuyên gia y tế. Chưa đo ảnh hưởng tới truy xuất.
- **Cái giá:** bài đầy đủ chỉ được tìm bằng vector và full-text.
- **Xem lại khi:** đã lọc quan hệ sai, gộp các tên khác nhau của cùng một bệnh theo từ điển y khoa chuẩn, và chấm lại trên mẫu khác.

## 5. Graph chỉ bổ sung, không thay chỗ đoạn văn nào

*24/12/2026*

- **Vấn đề:** khi đoạn văn từ graph là bảng xếp hạng thứ ba, chúng đẩy đoạn chứa đáp án ra khỏi danh sách. Câu về tầm soát ung thư gan ở người xơ gan bị trả lời là "không có thông tin" dù nguồn có ghi.
- **Chọn:** giữ nguyên 15 đoạn từ vector và full-text, graph thêm tối đa 3 đoạn.
- **Bằng chứng:** trên 36 câu, đổi 3 trong 10 chỗ cho graph vẫn mất đáp án của một câu; thêm 3 đoạn thì không mất câu nào. Đọc 15 đoạn thay vì 10 cứu thêm một câu. Cấu hình này sau đó đạt 45/45 trên bộ câu hỏi mới.
- **Cái giá:** mỗi câu tốn khoảng 0,0014 USD, trước đó khoảng 0,0008 USD.
- **Xem lại khi:** graph chứng minh được là giúp tìm tốt hơn, hoặc cần giảm chi phí.

## 4. Thêm bài đầy đủ của CDC và NIH

*24/12/2026*

- **Vấn đề:** bài tóm tắt của MedlinePlus thiếu chi tiết như ngưỡng xét nghiệm, tên thuốc, khoảng cách giữa hai lần khám.
- **Chọn:** thêm 666 bài đầy đủ về 90 bệnh thường gặp. Phần chữ thuộc phạm vi công cộng, cùng ngôn ngữ và cùng đối tượng người đọc với kho cũ.
- **Bằng chứng:** tỷ lệ tìm được đoạn ghi rõ đáp án tăng từ 0,361 lên 0,972 (RAG, 36 câu). Câu hỏi soạn từ chính các bài này nên số đo cho biết kho đã phủ chỗ thiếu, không phải tỷ lệ đúng nói chung.
- **Cái giá:** cơ sở dữ liệu tăng từ 192 lên 256 MB trong khi gói miễn phí có 512 MB. Nguồn vẫn theo thực hành y khoa của Mỹ.
- **Xem lại khi:** có nguồn tiếng Việt chính thống được phép sử dụng.

## 3. Trích graph theo từng phần của bài

*24/12/2026*

- **Vấn đề:** gửi nguyên bài dài cho mô hình thì bỏ sót nhiều quan hệ.
- **Chọn:** cắt bài thành các phần khoảng 1.500 ký tự, trích từng phần rồi gộp.
- **Bằng chứng:** trên 20 bài có đáp án, recall tăng từ 0,568 lên 0,713, precision gần như giữ nguyên (0,860 và 0,850).
- **Cái giá:** tốn nhiều giờ GPU hơn, và một số triệu chứng của thể bệnh con bị gán cho bệnh chính.
- **Xem lại khi:** đổi mô hình trích.

## 2. Viết lại câu hỏi thành câu tìm kiếm tiếng Anh

*24/12/2026*

- **Vấn đề:** câu hỏi là tiếng Việt, có khi gõ không dấu hoặc nối tiếp câu trước, còn bài viết là tiếng Anh.
- **Chọn:** một lượt gọi mô hình nhỏ để viết lại câu hỏi trước khi tìm. Dịch toàn bộ kho sang tiếng Việt thì tốn hơn và có thể dịch sai nội dung y khoa.
- **Bằng chứng:** khi chỉ tìm bằng vector, câu gõ không dấu tăng từ 0,267 lên 0,900 hit@1. Trên 12 cặp câu hỏi nối tiếp, hit@1 tăng từ 0,083 lên 0,833.
- **Cái giá:** thêm một lượt gọi mô hình. Viết lại sai thì tìm sai: "nhuoc thi" từng bị hiểu thành bệnh nhược cơ.
- **Xem lại khi:** có mô hình embedding hiểu tốt tiếng Việt không dấu.

## 1. Một PostgreSQL cho mọi thứ

*Tháng 12/2026*

- **Vấn đề:** cần lưu bài viết, vector, graph, hội thoại và chi phí trên hạ tầng miễn phí.
- **Chọn:** PostgreSQL với pgvector. Graph chỉ cần đi một bước từ nút gần câu hỏi nhất, bảng thường làm được, nên chưa cần thêm một graph database để vận hành.
- **Cái giá:** truy vấn đi nhiều bước trên graph sẽ khó viết và có thể chậm hơn.
- **Xem lại khi:** cần đi nhiều bước trên graph, hoặc dữ liệu vượt gói miễn phí.
