# Báo cáo Lab Day 17 — Agent Knowledge Base

> Sao chép tệp này thành `REPORT.md` ở gốc repo. Tối đa 4 trang. Mỗi nhận định nên dẫn về một con số hoặc một câu hỏi cụ thể (`q11`, `q14`…).

**Họ tên:** Nguyễn Thế Trường · **MSSV:** 2A202603393 · **Provider / model:** `LLM_PROVIDER=openai` (Gemini qua endpoint tương thích OpenAI), `MODEL_STRONG=gemini-3.5-flash-lite` (hạ từ `gemini-3.5-flash` vì hết quota gói miễn phí), `MODEL_FAST=gemini-3.5-flash-lite`

## 0. Đọc repo (mục 0.1)

**0.1. Tính công bằng và cơ chế cộng dồn token song song.** Benchmark công bằng vì mọi hệ thống đều gọi chung một hàm `chat()`, dùng cùng một model và cùng giới hạn `max_tokens`; biến số duy nhất thay đổi giữa các hệ thống là phần ngữ cảnh đưa vào prompt. Khi chạy đa luồng qua `imap`, mỗi thread con duy trì một bộ đếm `Usage` độc lập theo luồng (`usage()`), sau đó `_merge` gộp số token và số lời gọi của các thread con vào bộ đếm của thread cha (dưới khoá `_lock` để tránh xung đột giữa các thread). Cơ chế tách rồi gộp này tránh lẫn lộn hay mất dữ liệu khi chạy song song, và cho phép đo chi phí token cho từng câu hỏi.

**0.2. Metadata của trang và mục đích sử dụng.** Mỗi file markdown trong `data/raw/` có các trường `url`, `title`, `section`, `prev`, `next`, `links` và `symbols`. Trong pipeline:
- `title`: làm tiền tố breadcrumb trong chunking (Part 2) và thông tin nhận diện trang trong prompt (Part 4, 5).
- `section`: lọc các cặp trang khác section khi tìm trùng lặp (Part 4) và tạo cạnh `IN_SECTION` (Part 5).
- `links` và `next`: dùng cho tool `follow_links` (Part 3) và các cạnh `LINKS_TO`, `NEXT` trong đồ thị (Part 5).
- `symbols`: tạo các nút Symbol/Object cùng các cạnh `MENTIONS` và `MEMBER_OF` ở lớp deterministic (Part 5).

**0.3. Các loại câu hỏi và dự đoán điểm yếu của flat RAG.** `questions.json` có 25 câu thuộc 6 loại: `single_hop` (13), `multi_hop` (4), `cross_component` (3), `aggregation` (2), `unanswerable` (2) và `conflict` (1). Dự đoán (để đối chiếu ở mục 7): flat RAG làm tốt ở `single_hop` nhưng thua ở các nhóm cần tổng hợp hoặc đối chiếu thông tin từ nhiều trang như `multi_hop`, `cross_component`, `aggregation` và `conflict`. Nguyên nhân là truy xuất top-k cố định theo độ khớp từ khoá dễ bỏ sót một phần trang đích (q09, q10, q18 chỉ tìm được 1/2 gold page) hoặc chỉ kéo về một phía của thông tin mâu thuẫn.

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

- Dòng `CONFLICT:` tìm được (trích nguyên văn, từ `data/wiki/_lint.md`, topic `export`):
  > CONFLICT: PDF export needs no dependency [graph-nexus-features-pdf-export] vs Nexus PDF export uses PDFKit and can also use SVG-to-PDFKit [graph-nexus-integrations-third-party-libraries].

  **Kiểm tra trên trang gốc.** Wiki đã tìm ra đúng mâu thuẫn PDF này: `graph-nexus-features-pdf-export` (dòng 20) khẳng định không có phụ thuộc ("the PDF writer is built into Nexus"), đối nghịch với `graph-nexus-about-security` (dòng 27) và `graph-nexus-integrations-third-party-libraries` (dòng 25) nêu việc dùng PDFKit.

- **Kiểm tra mẫu 6 dòng `CONFLICT` trên trang gốc** (trong tổng số 21 dòng): 3 mâu thuẫn thật và 3 trường hợp báo thừa (tỉ lệ báo thừa 3/6 trong mẫu; không ngoại suy cho toàn bộ 21 dòng).
  - Mâu thuẫn thật: (1) PDF như trên; (2) map mode/Leaflet: `site.md` (dòng 94) nói Leaflet "ships inside the package and loads only when you switch a chart to a map", còn `graph-nexus-basics-map-mode` (dòng 22) nói "you need to load Leaflet.js into the page before showing the map"; (3) obfuscation: `graph-nexus-about-security` (dòng 22) nói mã nguồn "is obfuscated and minified before distribution", còn `graph-nexus-timeline-js-obfuscation-requirements` (dòng 12) nói "ships readable ES-module source and does not require obfuscation".
  - Báo thừa: (1) 3d-view "left-drag rotates" so với "Drag to rotate" (chỉ khác mức chi tiết); (2) Eigencentrality "không phụ thuộc hướng cạnh" so với "ưu tiên node kết nối tốt" (hai khía cạnh bổ sung nhau); (3) Eigencentrality so với PageRank (hai khái niệm khác nhau, PageRank là biến thể có xét hướng).
  - Nguyên nhân model hay báo thừa (rút ra từ 3 trường hợp trên): model dễ coi các khác biệt không đối nghịch là mâu thuẫn thực sự: khác nhau về mức độ chi tiết, hai khía cạnh bổ sung cho nhau, hoặc so sánh hai khái niệm khác nhau. Prompt `COMPILE_SYSTEM` yêu cầu so sánh facts giữa các trang khác nhau, và model lite (`gemini-3.5-flash-lite`) kém tinh tế hơn model lớn khi phân biệt.
- Chi phí index wiki (`out/index_costs.json`): 122 lời gọi (100 fast + 22 strong), 174.472 token vào / 40.360 token ra, 432 giây LLM, khoảng 0,09 USD theo bảng giá cấu hình trong `.env` (giá tham khảo, không phải hoá đơn thật); 16 trang gần trùng bị loại khỏi bước biên dịch, 22 bài wiki, 21 dòng `CONFLICT`.

## 5. Knowledge graph

**Quy mô và phân bố.** Đồ thị hoàn chỉnh có 659 node và 2.467 cạnh; trích được 357 triple hợp lệ từ 91/110 trang. Trong 19 trang không có triple hợp lệ, có 9 trang demo (`examples-*`) rất ngắn (105 đến 297 ký tự); 10 trang còn lại chưa rõ nguyên nhân (có thể LLM không trích được triple nào, hoặc các triple sinh ra đều bị bộ lọc ontology/evidence loại).

| Loại node | Số lượng |
|---|---|
| Symbol | 266 |
| Page | 110 |
| Option | 82 |
| Feature | 54 |
| Method | 36 |
| Library | 28 |
| Value | 24 |
| Component | 18 |
| Object | 12 |
| Event | 12 |
| Section | 11 |
| Mode | 6 |

| Lớp | Số cạnh | Quan hệ |
|---|---|---|
| deterministic | 1.252 | `MENTIONS`, `LINKS_TO`, `MEMBER_OF`, `IN_SECTION`, `NEXT` |
| derived | 858 | `MENTIONED_IN`, `RELATED` |
| llm | 357 | `CONFIGURED_BY` 129, `PART_OF` 90, `REQUIRES` 82, `DEFAULT_IS` 27, `INCOMPATIBLE_WITH` 9, `ALTERNATIVE_TO` 8, `REPLACED_BY` 7, `IGNORES` 5 |

**Giới hạn thống kê tỉ lệ loại bỏ.** Quá trình trích xuất bị gián đoạn giữa chừng và tận dụng kết quả cache từ các lần chạy trước, nên biến đếm `REJECTED_STATS` ở mức module chỉ ghi nhận lượt chạy sau cùng, không phản ánh đầy đủ số triple bị loại qua toàn bộ 110 trang. Vì vậy báo cáo này không đưa ra tỉ lệ loại bỏ theo phần trăm.

**3 triple hữu ích tiêu biểu:**
- `map mode -[REQUIRES]-> Leaflet` [about-security]: chỉ rõ điều kiện phụ thuộc thư viện ngoài của chế độ bản đồ, vốn nằm rải ở trang bảo mật thay vì trang hướng dẫn bản đồ.
- `3D View -[INCOMPATIBLE_WITH]-> map mode` [3d-view]: ghi nhận trực tiếp ràng buộc xung đột giữa hai chế độ hiển thị, giúp trả lời chính xác các câu hỏi về khả năng kết hợp tính năng.
- `bind -[REPLACED_BY]-> on` [events-basics]: nắm bắt quan hệ thay thế API, hỗ trợ các câu hỏi về migration hoặc phương thức đã lỗi thời.

**1 triple sai lọt lưới:** `GraphNexus.create -[REQUIRES]-> Chart` [api] (hoặc `link-aggregation -[REQUIRES]-> aggregateLinks` [examples-aggregatedlinks]). Bộ lọc `evidence_ok` chỉ kiểm tra chuỗi trích dẫn có tồn tại nguyên văn trong trang, không kiểm tra được ngữ nghĩa logic. Vì vậy quan hệ trả về kiểu dữ liệu (`Chart`) hoặc kích hoạt sự kiện (`aggregateLinks`) bị LLM gán nhầm thành quan hệ phụ thuộc bắt buộc `REQUIRES`.

## 6. GraphRAG

**Truy xuất trên q11** ("Does PDF export in Nexus require any third-party library?"). Mở rộng đồ thị cho subgraph 144 node và 337 cạnh, đưa về top-6 trang: `third-party-libraries`, `plain-javascript`, `pdf-export`, `upgrading`, `about-security` và `timeline-js-export`. GraphRAG đạt 3/3 gold page (`pdf-export`, `third-party-libraries`, `about-security`), tương đương top-6 của flat ở chỉ số page recall.

**Vì sao câu trả lời chỉ nêu một phía** ("Yes, PDFKit"). Trong 40 dòng fact đưa vào prompt có 13 dòng liên quan PDF, phần lớn mang quan hệ `REQUIRES` (từ các trang `upgrading`, `plain-javascript`, `webpack`, `rollup`). Ngoài ra, `textualize` chỉ lấy một đoạn BM25 tốt nhất cho mỗi trang; đoạn của trang `pdf-export` lọt vào ngữ cảnh là chunk `PDF Export > Introduction` thay vì `PDF Export > Dependencies` (chứa câu "built into Nexus, nothing extra to install"). Thiếu câu khẳng định không cần thư viện ngoài này, mô hình chỉ thấy bằng chứng một chiều và kết luận cần PDFKit.

**Thử bỏ hub cut-off** (`HUB_DEGREE` từ 40 lên 10^6, trên q11). Subgraph phình từ 144 node / 337 cạnh lên 221 node / 542 cạnh (tăng khoảng 53% số node và 61% số cạnh), nhưng ngữ cảnh gửi cho model (xấp xỉ 2.669 token, giống hệt nhau từng ký tự), top-6 trang (đủ 3/3 gold page) và câu trả lời ("Yes, PDFKit") đều giữ nguyên. Nguyên nhân là `textualize` xếp hạng cạnh theo `_edge_score` rồi cắt cứng ở `MAX_FACTS = 40`, nên các cạnh nhiễu mới được mở rộng thêm đều có điểm thấp hơn và bị loại trước khi vào prompt. Trái với dự đoán ban đầu rằng bỏ chặn hub sẽ làm loãng ngữ cảnh và kéo thêm trang nhiễu, dữ liệu trên q11 cho thấy hub cut-off chủ yếu giúp kiểm soát kích thước duyệt đồ thị chứ chưa ảnh hưởng đến chất lượng câu trả lời. Giới hạn: thí nghiệm mới đo trên một câu hỏi (q11), một mức `HUB_DEGREE` và độ sâu 2 hops, nên kết quả có thể khác với các câu hỏi khác hoặc khi tăng số hops.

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
