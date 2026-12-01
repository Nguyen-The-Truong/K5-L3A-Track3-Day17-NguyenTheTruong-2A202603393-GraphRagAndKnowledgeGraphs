# Báo cáo Lab Day 17 — Agent Knowledge Base

**Họ tên:** Nguyễn Thế Trường · **MSSV:** 2A202603393 · **Provider / model:** `LLM_PROVIDER=openai` (Gemini qua endpoint tương thích OpenAI), `MODEL_STRONG=gemini-3.5-flash-lite` (hạ từ `gemini-3.5-flash` vì hết quota gói miễn phí), `MODEL_FAST=gemini-3.5-flash-lite`

## 0. Đọc repo

1. **Tính công bằng, cộng token song song.** Mọi hệ thống gọi chung `chat()` với cùng model và `max_tokens`; chỉ ngữ cảnh thay đổi. Với `imap`, mỗi thread có bộ đếm `Usage` riêng (`usage()`), rồi `_merge` gộp vào bộ đếm của thread cha dưới khoá `_lock`, nên token được đo đúng cho từng câu hỏi.
2. **Metadata trang** (`url`, `title`, `section`, `prev`, `next`, `links`, `symbols`): `title` làm breadcrumb (Part 2); `section` để lọc cặp trùng khác section (Part 4) và cạnh `IN_SECTION` (Part 5); `links`/`next` cho `follow_links` (Part 3) và cạnh `LINKS_TO`/`NEXT`; `symbols` cho nút Symbol/Object và cạnh `MENTIONS`/`MEMBER_OF` (Part 5).
3. **Loại câu hỏi:** 25 câu: `single_hop` 13, `multi_hop` 4, `cross_component` 3, `aggregation` 2, `unanswerable` 2, `conflict` 1. Dự đoán (đối chiếu ở mục 7): flat tốt ở `single_hop`, thua ở các loại cần gom nhiều trang, vì top-k cố định dễ bỏ sót một phần trang đích (q09, q10, q18 chỉ có 1/2 gold page) hoặc chỉ kéo một phía của thông tin mâu thuẫn.

## 1. Khám phá corpus

110 trang (khoảng 480 KB). Trang theo section: timeline-js 24, timeline-react 21, examples 13, features 12, installing 10, basics 8, best-practices 7, integrations 6, about 5, graph-nexus 3, site 1.

Dài nhất / ngắn nhất: `graph-nexus-timeline-js-api` (41.559 ký tự) / `examples-teammessages` (278). Cặp gần trùng (Jaccard shingle-5 ≥ 0,5): 17 (16 cặp timeline-js/timeline-react, 1 cặp using-with-react/using-with-vue). Top symbol: `Chart.load` (12 trang), `Chart.layout` (10), `Chart.foreground` (8).

**Nhận xét.** 16 cặp `timeline-js`/`timeline-react` trùng đến 0,98 khiến các chunk gần giống nhau chiếm chỗ trong top-k, đẩy thông tin bổ sung ra ngoài. `Chart.load` rải trên 12 trang nên câu hỏi tổng hợp khó gom đủ ngữ cảnh trong một lần truy xuất top-k cố định.

**Mâu thuẫn (q11, PDF export).** `graph-nexus-features-pdf-export.md` (dòng 20): "the PDF writer is built into Nexus, so there is nothing extra to install"; còn `graph-nexus-about-security.md` (dòng 27) và `graph-nexus-integrations-third-party-libraries.md` (dòng 25) nói xuất PDF dùng PDFKit. Chunk retrieval dễ chỉ lấy một phía: trong top-6, `fixed` bỏ sót trang `pdf-export`, còn `heading` đưa nó vào nhưng chỉ ở hạng 6.

## 2. Chunking, BM25, flat RAG

Đo trên 23 câu có gold page (BM25, top-6 chunk, không embedding; số gold page tìm thấy / tổng):

| Chiến lược | Câu có ≥1 gold | Gold-page recall TB | q11 | q09, q10, q18 |
|---|---|---|---|---|
| `fixed` | 23/23 | 0,92 | 2/3 | 1/2 mỗi câu |
| `heading` | 23/23 | 0,93 | 3/3 | 1/2 mỗi câu |

Hai chiến lược hoà ở 22/23 câu; chỉ q11 khác. Với `fixed`, top-6 thiếu `pdf-export` vì hạng 2 và 6 bị hai chunk của `about-security` chiếm; `heading` đủ 3 trang nhưng `pdf-export` chỉ ở hạng 6 nên lợi thế mong manh. Kết luận trung thực: không thể nói `heading` vượt trội về retrieval chỉ từ 23 câu và phép đo theo trang (một mảnh bất kỳ của trang lọt top-k là tính đúng), nên lợi thế về ranh giới đoạn chưa bộc lộ qua recall.

**Breadcrumb.** `Title > H2 > H3` thêm token ngữ cảnh (tên trang, mục cha) vào từ vựng BM25 của mỗi chunk, nên chunk vẫn khớp khi thân mục con không nhắc lại tên tính năng. Ở q11, chunk `PDF Export > Introduction` có token "pdf export" từ breadcrumb.

**Tokenizer.** Tách `camelCase` và `dotted.names` (giữ cả tên gốc lẫn các phần như `web`, `gl`, `support`) giúp `webGLSupport` hay `Chart.load` khớp cả khi người dùng viết "WebGL support" hoặc "load chart".

## 3. Agentic loop

| Câu | Số bước | Chuỗi hành động | Dừng vì |
|---|---|---|---|
| q01 | 1 | `answer` | judge đủ bằng chứng |
| q07 | 2 | `open_page('graph-nexus-features-graph-centrality')` → `answer` | judge đủ bằng chứng |
| q24 (unanswerable) | 3 | `search(...)` ×3, lần cuối lặp lại, `added=0` | kẹt; "The documentation does not cover this." |

Trong 9 câu chạy thử (q01, q06, q07, q09, q10, q11, q14, q18, q24), chưa câu nào gọi `follow_links`; 7/9 câu judge báo `sufficient=True` ngay bước 1.

**Chi phí so với flat** (lời gọi LLM / token vào): q01 2/952 so với 1/578; q10 2/1.595 so với 1/1.146; q07 3/4.135 so với 1/1.175; q24 4/4.382 so với 1/929. Agentic tốn thêm 1 đến 3 lời gọi và gấp khoảng 1,4 đến 4,7 lần token vào; ngay khi dừng ở bước 1 vẫn tốn thêm một lời gọi judge đọc lại toàn bộ bằng chứng. Judge báo "đủ" ở bước 1 kể cả q09, q10, q18, nơi agentic chỉ có 1/2 gold page (bằng flat), nên vòng lặp dừng sớm mà không tăng recall. Ở q11 agentic kém flat (2/3 so với 3/3, thiếu `pdf-export`) vì `tool_search` chỉ lấy k=4 chunk còn flat lấy k=6. Giới hạn: 9 câu, một lần chạy; "đủ để trả lời" không đồng nghĩa "đủ gold page", nên chỉ kết luận được là judge không giúp tăng recall ở các câu này.

## 4. Compiled wiki

Dòng `CONFLICT:` tìm được (`data/wiki/_lint.md`, topic `export`):
> CONFLICT: PDF export needs no dependency [graph-nexus-features-pdf-export] vs Nexus PDF export uses PDFKit and can also use SVG-to-PDFKit [graph-nexus-integrations-third-party-libraries].

Đã kiểm tra trên trang gốc: đúng như mục 1. Kiểm tra mẫu 6 trong 21 dòng `CONFLICT`: **3 mâu thuẫn thật** (PDF; map mode/Leaflet: `site.md` dòng 94 nói Leaflet "ships inside the package" còn `basics-map-mode` dòng 22 nói phải "load Leaflet.js into the page"; obfuscation: `about-security` dòng 22 nói mã "is obfuscated and minified" còn `timeline-js-obfuscation-requirements` dòng 12 nói "does not require obfuscation") và **3 báo thừa** (3d-view "left-drag rotates" so với "Drag to rotate"; Eigencentrality so với "ưu tiên node kết nối tốt"; Eigencentrality so với PageRank). Tỉ lệ báo thừa 3/6 trong mẫu, không ngoại suy cho cả 21 dòng. Model hay coi khác biệt không đối nghịch (khác mức chi tiết, hai khía cạnh bổ sung, hai khái niệm khác nhau) là mâu thuẫn; prompt `COMPILE_SYSTEM` yêu cầu so sánh facts giữa các trang, và model lite kém tinh tế hơn model lớn.

Chi phí index (`out/index_costs.json`): 122 lời gọi (100 fast + 22 strong), 174.472 token vào / 40.360 ra, 432 giây LLM, khoảng 0,09 USD theo giá tham khảo; 16 trang trùng bị loại, 22 bài wiki, 21 dòng `CONFLICT`.

## 5. Knowledge graph

659 node, 2.467 cạnh; 357 triple hợp lệ từ 91/110 trang. Với cả 19 trang không có triple, LLM đều trả về đúng chuỗi `[]` (không phải JSON bị cắt cụt hay bị bộ lọc loại; kiểm tra lại trên phản hồi đã cache): 9 trang `examples-*` rất ngắn (105 đến 297 ký tự) và 10 trang dài hơn (249 đến 9.116 ký tự, gồm cả `deprecation-process` và `neo4j-tutorial`), cho thấy model lite khá dè dặt khi trích.

- **Node theo loại:** Symbol 266, Page 110, Option 82, Feature 54, Method 36, Library 28, Value 24, Component 18, Object 12, Event 12, Section 11, Mode 6.
- **Cạnh theo lớp:** deterministic 1.252 (`MENTIONS`, `LINKS_TO`, `MEMBER_OF`, `IN_SECTION`, `NEXT`); derived 858 (`MENTIONED_IN`, `RELATED`); llm 357 (`CONFIGURED_BY` 129, `PART_OF` 90, `REQUIRES` 82, `DEFAULT_IS` 27, `INCOMPATIBLE_WITH` 9, `ALTERNATIVE_TO` 8, `REPLACED_BY` 7, `IGNORES` 5).
- **Tỉ lệ triple bị loại:** chạy lại `extract_triples` trên 110 trang từ phản hồi đã cache (0 lời gọi mới) cho 357/357 triple được giữ: **sai ontology 0%, sai evidence 0%**, không có phần tử sai định dạng. Nghĩa là bộ lọc không loại triple nào; các triple model đưa ra đều đúng ontology và có evidence xuất hiện trong trang, nhưng như triple sai bên dưới cho thấy, bộ lọc không bắt được lỗi về ngữ nghĩa.
- **3 triple hữu ích:** `map mode -[REQUIRES]-> Leaflet` [about-security] (phụ thuộc nằm rải ở trang bảo mật); `3D View -[INCOMPATIBLE_WITH]-> map mode` [3d-view] (ràng buộc kết hợp tính năng); `bind -[REPLACED_BY]-> on` [events-basics] (API thay thế, hữu ích cho migration).
- **1 triple sai lọt lưới:** `GraphNexus.create -[REQUIRES]-> Chart` [api] (hoặc `link-aggregation -[REQUIRES]-> aggregateLinks`). `evidence_ok` chỉ kiểm tra chuỗi trích dẫn có trong trang, không kiểm tra ngữ nghĩa, nên kiểu trả về hoặc việc kích hoạt sự kiện bị gán nhầm thành `REQUIRES`.

## 6. GraphRAG

**q11.** Subgraph 144 node / 337 cạnh; top-6 trang: `third-party-libraries`, `plain-javascript`, `pdf-export`, `upgrading`, `about-security`, `timeline-js-export`: đủ 3/3 gold page, ngang top-6 của flat về recall. Câu trả lời vẫn chỉ nêu một phía ("Yes, PDFKit"): trong 40 dòng fact có 13 dòng liên quan PDF, phần lớn `REQUIRES`; và đoạn của `pdf-export` trong ngữ cảnh là chunk `PDF Export > Introduction` chứ không phải `Dependencies` (chứa "built into Nexus, nothing extra to install"), nên model chỉ thấy bằng chứng một chiều.

**Bỏ hub cut-off** (`HUB_DEGREE` 40 → 10^6, trên q11). Subgraph tăng từ 144/337 lên 221/542 node/cạnh (+53% node, +61% cạnh) nhưng ngữ cảnh (xấp xỉ 2.669 token, giống hệt từng ký tự), top-6 trang và câu trả lời không đổi, vì `textualize` xếp hạng cạnh theo `_edge_score` rồi cắt ở `MAX_FACTS = 40`, loại các cạnh nhiễu mới trước khi vào prompt. Trái với dự đoán ban đầu (làm loãng ngữ cảnh), hub cut-off ở đây chủ yếu kiểm soát kích thước duyệt đồ thị. Giới hạn: một câu, một ngưỡng, 2 hops.

## 7. Benchmark

Từ `out/benchmark.md`: đủ 6 hệ thống × 25 câu = 150 lượt, 0 lỗi (generator và judge đều `gemini-3.5-flash-lite`).

| system | accuracy | gold-page recall | latency (s) | LLM calls | tokens in / out | cost / q (USD) | errors |
|---|---|---|---|---|---|---|---|
| closed_book | 34% | 0% | 2.22 | 1.0 | 41 / 74 | 0.0002 | 0 |
| flat | 96% | 93% | 2.15 | 1.0 | 1057 / 68 | 0.0005 | 0 |
| agentic | 98% | 92% | 5.10 | 2.2 | 1965 / 95 | 0.0005 | 0 |
| wiki | 78% | 100% | 3.03 | 1.0 | 1899 / 56 | 0.0007 | 0 |
| graph | 76% | 78% | 3.52 | 1.0 | 2403 / 46 | 0.0008 | 0 |
| hybrid | 88% | 98% | 1.71 | 1.0 | 2606 / 52 | 0.0009 | 0 |

| loại câu | closed_book | flat | agentic | wiki | graph | hybrid |
|---|---|---|---|---|---|---|
| aggregation (n=2) | 0% | 75% | 100% | 75% | 75% | 50% |
| conflict (n=1) | 50% | 50% | 50% | 100% | 50% | 50% |
| cross_component (n=3) | 17% | 100% | 100% | 33% | 67% | 100% |
| multi_hop (n=4) | 38% | 100% | 100% | 100% | 38% | 75% |
| single_hop (n=13) | 38% | 100% | 100% | 77% | 88% | 96% |
| unanswerable (n=2) | 50% | 100% | 100% | 100% | 100% | 100% |

Chi phí index một lần: wiki 122 lời gọi, 0,0909 USD; graph 110 lời gọi, 0,1137 USD. Độ trễ trong bảng không so sánh trực tiếp được giữa các hệ thống vì lượt chạy lại dùng cache sẽ phát lại độ trễ đã ghi.

1. **Thắng theo loại.** `flat` và `agentic` dẫn đầu (96% và 98%). `wiki` thắng riêng nhóm `conflict` (q11 = 1,0 trong khi mọi hệ thống khác đều 0,5 vì chọn một phía), nhờ biên soạn đặt facts nhiều trang cạnh nhau và sinh dòng `CONFLICT` (mục 4), nhưng nhóm này chỉ có một câu nên không khái quát được. Ở `cross_component`, flat, agentic và hybrid đạt 100%, graph 67%, wiki 33% (q09 và q14 đều 0). Ở `multi_hop`, flat, agentic và wiki đạt 100%, hybrid 75%, graph chỉ 38%: `graph` trả lời "The documentation does not cover this" ở 8 câu (flat: 2), trong đó có q17 và q18 (multi_hop). Với q16 và q18, recall của graph bằng 0, nghĩa là ngữ cảnh GraphRAG không chứa gold page nào; vì sao đồ thị bỏ sót các trang này chưa được kiểm chứng (có thể do seed hoặc việc mở rộng không tới được trang đích, hoặc do 19 trang không có triple).
2. **Recall và accuracy.** Chỉ giải thích được một phần. `graph` là ví dụ recall thấp (78%) đi cùng accuracy thấp (76%). Ngược lại `wiki` có recall 100% nhưng accuracy chỉ 78%: q04, q22 và q09 có recall 1,0 mà vẫn trả lời "không có trong tài liệu". Recall của wiki lấy từ các `[slug]` trong ngữ cảnh, trung bình 12,0 trang mỗi câu so với 3,5 của flat, nên bị thổi phồng. `hybrid` có recall 98% nhưng accuracy 88%: q07 và q17 có recall 1,0 mà vẫn trả lời "không có trong tài liệu". Ở q11, mọi hệ thống trừ wiki đều có đủ hoặc gần đủ gold page nhưng chỉ đạt 0,5 vì chọn một phía mâu thuẫn.
3. **Điểm hoà vốn của wiki và graph.** Chi phí mỗi câu của wiki (0,0007 USD), graph (0,0008) và hybrid (0,0009) đều cao hơn flat (0,0005), token vào cũng nhiều hơn (1.899, 2.403 và 2.606 so với 1.057), trong khi accuracy lại thấp hơn. Vì không có khoản tiết kiệm nào trên từng câu để bù chi phí index (0,0909 và 0,1137 USD), không có điểm hoà vốn so với flat với số liệu này. Điều này chỉ thay đổi nếu wiki hoặc graph nén ngữ cảnh gọn hơn hẳn flat, hoặc cho phép dùng model sinh rẻ hơn mà vẫn giữ độ chính xác.
4. **Kiểm tra tay 5 câu.** Đồng ý với judge **5/5** (4 câu chấm qua LLM judge: flat q10 = 1,0; graph q11 = 0,5; wiki q04 = 0 và q22 = 0; 1 câu là unanswerable wiki q24 chấm bằng đường tắt, không gọi LLM). Khi judge cùng model với generator có thể có hai thiên lệch: ưu ái câu của chính model (self-preference) và ưu tiên câu dài (verbosity); mẫu 5 câu quá nhỏ để phát hiện chúng.
5. **Bootstrap** (1000 lần, CI 95% chênh accuracy so với flat, trên đủ 25 câu): `closed_book` -0,62 [-0,76, -0,46], `graph` -0,20 [-0,36, -0,06] và `wiki` -0,18 [-0,36, -0,02] đều kém flat có ý nghĩa thống kê. `hybrid` -0,08 [-0,18, +0,00] và `agentic` +0,02 [+0,00, +0,06] có khoảng chứa hoặc chạm 0, nên chưa đủ bằng chứng để nói khác flat.

**Giới hạn.** Chỉ 25 câu (các nhóm `conflict`, `unanswerable`, `aggregation` chỉ có 1 đến 2 câu), một lần chạy; judge cùng model với generator (`gemini-3.5-flash-lite`, một model nhỏ); giá token chỉ tham khảo. Một số lượt bị lỗi `429` do hết quota Gemini miễn phí; các lượt đó đã bị xoá và chạy lại đến khi đủ 150 lượt hợp lệ. Không đạt điều kiện bonus "graph hoặc hybrid hơn flat từ 15 điểm phần trăm trở lên".

## 8. Khuyến nghị

Với một bộ tài liệu SDK thật ở quy mô tương đương, tôi chọn flat RAG (heading chunking + BM25/RRF) làm mặc định: 96% accuracy ở 0,0005 USD mỗi câu. Agentic chỉ hơn 2 điểm phần trăm (98%, và chênh lệch này chưa có ý nghĩa thống kê) nhưng gấp đôi số lời gọi LLM (2,2 so với 1,0). Trên corpus này, wiki và graph đều kém flat có ý nghĩa (lần lượt -0,18 và -0,20) và tốn thêm cả chi phí index lẫn chi phí mỗi câu; thêm chunk vào graph (hybrid) kéo accuracy lên 88% nhưng vẫn chưa bằng flat. Tôi chỉ bổ sung wiki khi cần phát hiện mâu thuẫn giữa các trang (nhóm `conflict`, dù mới có một câu để chứng minh). Tôi sẽ cân nhắc lại lớp tổng hợp (wiki/graph) nếu tài liệu phình to hơn nhiều, có nhiều mâu thuẫn giữa các phiên bản SDK, hoặc cần thường xuyên trả lời câu hỏi tổng hợp trên toàn corpus; kết quả của graph ở đây cũng có thể được cải thiện nếu dùng model trích triple mạnh hơn, vì 19 trang không có triple nào.
