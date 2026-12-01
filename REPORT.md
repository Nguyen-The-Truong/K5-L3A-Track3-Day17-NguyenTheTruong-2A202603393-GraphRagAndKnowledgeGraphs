# Báo cáo Lab Day 17 — Agent Knowledge Base

> Sao chép tệp này thành `REPORT.md` ở gốc repo. Tối đa 4 trang. Mỗi nhận định nên dẫn về một con số hoặc một câu hỏi cụ thể (`q11`, `q14`…).

**Họ tên:** Nguyễn Thế Trường · **MSSV:** 2A202603393 · **Provider / model:** `LLM_PROVIDER=openai` (Gemini qua endpoint tương thích OpenAI), `MODEL_STRONG=gemini-3.5-flash-lite` (hạ từ `gemini-3.5-flash` vì hết quota gói miễn phí), `MODEL_FAST=gemini-3.5-flash-lite`

## 0. Đọc repo (mục 0.1)

1. Vì sao benchmark công bằng giữa các hệ thống? Token của các thread song song được cộng vào đâu?
2. Metadata của một trang trong `data/raw/`; `prev/next`, `links`, `symbols` dùng ở phần nào?
3. Các loại câu hỏi trong `questions.json`; loại nào bạn đoán flat RAG sẽ thua (ghi lại để đối chiếu ở mục 7)?

## 1. Khám phá corpus

| Section | Số trang |
|---|---|
| timeline-js | 24 |
| timeline-react | 21 |
| examples | 13 |
| features | 12 |
| installing | 10 |
| basics | 8 |
| best-practices | 7 |
| integrations | 6 |
| about | 5 |
| graph-nexus | 3 |
| site | 1 |

Trang dài nhất / ngắn nhất: `graph-nexus-timeline-js-api` (41.559 ký tự) / `examples-teammessages` (278 ký tự) · Số cặp gần trùng (Jaccard shingle-5 ≥ 0,5): 17 (16 cặp timeline-js/timeline-react, 1 cặp using-with-react/using-with-vue) · Top symbol: `Chart.load` (12 trang), `Chart.layout` (10), `Chart.foreground` (8)

Nhận xét: Sự trùng lặp lên đến 0,98 giữa 16 cặp tài liệu timeline-js và timeline-react sẽ khiến các chunk gần giống nhau chiếm hết vị trí trong top-k của retrieval, làm lãng phí cửa sổ ngữ cảnh và đẩy các thông tin bổ sung quan trọng khác ra ngoài. Đối với trường hợp `Chart.load` nằm rải rác trên 12 trang, chunk retrieval sẽ gặp khó khăn khi xử lý câu hỏi tổng hợp vì dữ liệu bị phân tán nên khó gom đủ toàn bộ ngữ cảnh trong một lần truy xuất top-k cố định, dễ dẫn đến câu trả lời thiếu sót hoặc rời rạc.

Ví dụ mâu thuẫn (q11, PDF export): trang `graph-nexus-features-pdf-export.md` (dòng 20) khẳng định tính năng xuất PDF không có phụ thuộc, "the PDF writer is built into Nexus, so there is nothing extra to install, import or load". Ngược lại, `graph-nexus-about-security.md` (dòng 27) và `graph-nexus-integrations-third-party-libraries.md` (dòng 25) cho biết xuất PDF cần hoặc dùng PDFKit, một thư viện bên thứ ba. Hai khẳng định này đối nghịch trực tiếp nhau, và chunk retrieval dễ chỉ lấy được một phía: trong top-6 của q11, `fixed` bỏ sót trang `pdf-export` (phía "không cần thư viện") vì hai vị trí bị trang `about-security` chiếm, còn `heading` đưa trang này vào nhưng chỉ ở hạng 6.

## 2. Chunking, BM25, flat RAG

Đo trên 23 câu có gold page (BM25, top-6 chunk, không embedding). Mỗi ô là số gold page tìm thấy / tổng số gold page.

| Câu | Loại | `fixed` | `heading` |
|---|---|---|---|
| q01 | single_hop | 1/1 | 1/1 |
| q04 | single_hop | 2/2 | 2/2 |
| q06 | multi_hop | 2/2 | 2/2 |
| q09 | cross_component | 1/2 | 1/2 |
| q10 | cross_component | 1/2 | 1/2 |
| q11 | conflict | 2/3 | 3/3 |
| q18 | multi_hop | 1/2 | 1/2 |
| (18 câu còn lại) | | giống nhau | giống nhau |

| Chiến lược | Câu có ≥1 gold trong top-6 | Gold-page recall TB |
|---|---|---|
| `fixed` | 23/23 | 0,92 |
| `heading` | 23/23 | 0,93 |

**So sánh `fixed` và `heading`.** Hai chiến lược hoà ở 22/23 câu; chỉ q11 khác nhau. q11 cần 3 trang (`pdf-export`, `about-security`, `third-party-libraries`). Với `fixed`, top-6 thiếu đúng trang `pdf-export`, vì hai vị trí (hạng 2 và 6) bị hai chunk khác nhau của cùng trang `about-security` chiếm. Với `heading`, cả 3 trang đều có mặt, nhưng `pdf-export` chỉ ở hạng 6, sát ranh giới, nên lợi thế này mong manh. Ở các câu còn lại, kể cả q09, q10, q18 (mỗi câu cần 2 trang, cả hai cách cùng thiếu 1 trang), kết quả giống hệt nhau.

Kết luận trung thực: không thể nói `heading` vượt trội về retrieval chỉ từ bảng này, vì chỉ có 23 câu và phép đo tính theo cấp độ trang thay vì chunk. Khi đo theo trang, chỉ cần một mảnh bất kỳ của trang lọt top-k là được tính đúng, nên lợi thế về ranh giới đoạn của `heading` (không cắt ngang đoạn hay khối code, mang ngữ cảnh phân cấp cho LLM ở bước sinh câu trả lời) chưa bộc lộ hết qua chỉ số recall.

**Breadcrumb giúp BM25.** Đặt `Title > H2 > H3` trước nội dung chunk bổ sung trực tiếp các token ngữ cảnh (tên trang, tên mục cha và mục con) vào tập từ vựng BM25 lập chỉ mục cho từng chunk. Trong tài liệu kỹ thuật, phần thân của một mục con thường đi thẳng vào chi tiết mà không lặp lại tên tính năng chính. Nhờ breadcrumb, các từ khoá đặc trưng (IDF cao) xuất hiện ở mọi chunk thuộc mục đó, nên BM25 vẫn khớp được khi thân chunk không nhắc lại tên trang hay mục cha. Ở q11, chunk `PDF Export > Introduction` có token "pdf export" từ breadcrumb.

**Tokenizer tách `camelCase` và `dotted.names`.** Nếu không tách, `webGLSupport` hay `Chart.load` chỉ là một token nguyên khối, nên không khớp khi câu hỏi viết bằng ngôn ngữ tự nhiên như "WebGL support" hay "load chart". Khi tách (giữ cả định danh gốc lẫn các thành phần con như `web`, `gl`, `support` hoặc `chart`, `load`), BM25 vừa khớp chính xác khi người dùng gõ đúng tên API, vừa khớp một phần khi người dùng chỉ nhắc khái niệm rời rạc liên quan.

Vì sao breadcrumb và tokenizer tách `camelCase` giúp BM25?

## 3. Agentic loop

| Câu | Số bước | Chuỗi hành động | Dừng vì |
|---|---|---|---|
| q01 (dừng ngay bước 1) | 1 | `answer` (sufficient=True) | judge đủ bằng chứng |
| q07 (phải mở thêm trang) | 2 | `open_page('graph-nexus-features-graph-centrality')` → `answer` | judge đủ bằng chứng |
| q24 (unanswerable) | 3 | `search('pricing commercial license cost per developer seat')` → `search('pricing commercial license cost')` → `search(...)` lặp lại, `added=0` | kẹt; trả lời "The documentation does not cover this." |

Ghi chú: trong 9 câu đã chạy thử (q01, q06, q07, q09, q10, q11, q14, q18, q24), chưa câu nào gọi `follow_links`; 7/9 câu judge cho `sufficient=True` ngay bước 1, kể cả q09, q10 và q18 mà `flat` chỉ tìm được 1/2 gold page.

Chi phí so với `flat` (Gemini, số lời gọi LLM / token vào):

| Câu | agentic | flat |
|---|---|---|
| q01 | 2 lời gọi / 952 token vào | 1 / 578 |
| q10 | 2 / 1595 | 1 / 1146 |
| q07 | 3 / 4135 | 1 / 1175 |
| q24 | 4 / 4382 | 1 / 929 |

Nhận xét: so với flat, agentic tốn thêm 1 đến 3 lời gọi LLM và lượng token đầu vào gấp khoảng 1,4 đến 4,7 lần (q10: 1,4 lần; q24: 4,7 lần). Ngay cả khi dừng ở bước 1, agentic vẫn tốn thêm một lời gọi judge, và judge phải đọc lại toàn bộ bằng chứng. Tuy nhiên judge báo "đủ" ngay bước 1 ở 7/9 câu, kể cả q09, q10 và q18: ở ba câu này agentic chỉ có 1/2 gold page, đúng bằng flat, nên vòng lặp dừng sớm mà không cải thiện recall. Ở q11 agentic còn kém flat (2/3 so với 3/3, thiếu `pdf-export`), vì `tool_search` chỉ lấy k=4 chunk trong khi flat lấy k=6. Cần nhớ giới hạn: chỉ 9 câu, một lần chạy, judge là `gemini-3.5-flash-lite`, và "đủ để trả lời" không đồng nghĩa với "đủ gold page", nên chưa thể kết luận judge sai về độ chính xác của câu trả lời, chỉ có thể nói nó không giúp tăng recall trong các câu này.

## 4. Compiled wiki

- Dòng `CONFLICT:` tìm được (trích nguyên văn) và kết quả kiểm tra trên trang gốc: …
- Chi phí index wiki (`out/index_costs.json`): 122 lời gọi (100 fast + 22 strong), 174.472 token vào / 40.360 token ra, 432 giây LLM, khoảng 0,09 USD theo bảng giá cấu hình trong `.env` (giá tham khảo, không phải hoá đơn thật); 16 trang gần trùng bị loại khỏi bước biên dịch, 22 bài wiki, 21 dòng `CONFLICT`.

## 5. Knowledge graph

| Loại node / quan hệ | Số lượng | Lớp |
|---|---|---|
| … | … | … |

- Tỉ lệ triple bị loại: sai ontology …%, sai evidence …%.
- 3 triple hữu ích nhất: …
- 1 triple sai lọt qua bộ lọc, và vì sao lọt: …

## 6. GraphRAG

- q11: trang nào lọt vào subgraph? So với top-6 của flat: …
- Bỏ hub cut-off thì sao (số node, chất lượng câu trả lời): …

## 7. Benchmark

Dán bảng chính từ `out/benchmark.md`:

| system | accuracy | gold-page recall | latency (s) | LLM calls | tokens in / out | cost / q (USD) | errors |
|---|---|---|---|---|---|---|---|

1. Hệ thống thắng ở từng loại câu, và vì sao (1–2 câu cụ thể làm dẫn chứng): …
2. Recall có giải thích được accuracy không? Trường hợp recall cao mà vẫn sai: …
3. Điểm hoà vốn của wiki / graph (cách tính và kết quả): …
4. Kiểm tra tay 5 câu: đồng ý với judge …/5. Thiên lệch có thể có khi judge cùng model với generator: …

Giới hạn của kết quả (cỡ mẫu, số lần chạy, giá token có thật hay placeholder): …

## 8. Khuyến nghị

> *"Với một bộ tài liệu SDK thật của công ty, tôi sẽ chọn … vì …"*

(3–5 câu, dựa trên số liệu ở mục 7.)
