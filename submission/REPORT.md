# Báo cáo Day 25: SRE cho dịch vụ LLM

Họ tên: Đào Vũ Minh Khánh · MSSV: 2A202603878 · Máy đo (CPU, số lõi, OS, Python): Intel Core I7-1260P, 12 lõi, Windows 11, Python 3.13

Mọi số liệu dẫn kèm đường dẫn tệp trong `results/`.

## Phần A: SLI, SLO và baseline

**A1.** SLI đã chọn và lý do tách TTFT/TPOT: 
SLI availability: [định nghĩa: tỉ lệ request status 200 / tổng request]. Baseline đo được: 137/137 = 1,0.
SLI latency: [định nghĩa: tỉ lệ request thành công có TTFT ≤ 800ms , đo ở gateway từ lúc nhận request đến token đầu tiên] Baseline đo được: good_rate = 1,0, p95 TTFT = 200,5 ms.
SLO (submission/slo.json): p95 TTFT ≤ 800 ms; availability ≥ 99% trong 30 ngày.
TPOT p50/p95 = 8,54/8,62 ms (gần như không đổi), trong khi TTFT p50 → p99 = 135,7 → 285,4 ms (gấp 2,1 lần), theo results/baseline.json. Số này cho thấy độ biến động nằm ở TTFT.
TTFT phụ thuộc hàng đợi slot và retry/backoff, tức phần gateway điều khiển được. TPOT phụ thuộc model (8 ms/token ở main-large, 4 ms ở fallback-small) và số token. Nếu gộp thành một con số latency thì request dài sẽ trông như chậm dù token đầu tiên đến rất nhanh.

**A2.** p95 TTFT tự tính và so với `results/baseline.json`: 200.5 (tự tính từ results/baseline.requests.jsonl) so với 200.5
Lab dùng nearest-rank: sorted[int(0.95·n)], với n = 137 là phần tử thứ 130 (đếm từ 0). Dùng nội suy thì tính ra p95=186.3
Chênh lệch 14,2 ms khi dùng nội suy là vì công thức phân vị khác nhau. Nearest-rank lấy một mẫu thật, còn nội suy lấy giá trị giữa hai mẫu. Trung bình = 139,2 ms, thấp hơn p95, nên báo cáo bằng trung bình sẽ che mất đuôi.
Giới hạn: Trên Windows TTFT cao hơn có thể do `time.sleep` kém chính xác hơn Linux.

**A3.** Error budget 30 ngày (phút, số request lỗi ở 300 req/phút): 432 phút
Ta có 1% * 30 * 24 * 60 = 432. Nếu mỗi phút có 300 req thì trong 30 ngày sẽ có 300 * 30 * 24 * 60 request, số request lỗi là 1% con số trên tức 129600 request lỗi trong 30 ngày tương đương trung bình 3 request lỗi mỗi phút.
432 phút là quy đổi theo thời gian (tương đương sập hoàn toàn 7,2 giờ). Thực tế lưu lượng không đều (kịch bản burn dùng 300 req/phút ban ngày, 80 req/phút ban đêm), nên một phút sập lúc cao điểm tiêu nhiều budget hơn lúc đêm. Vì vậy SLO theo số request phản ánh trải nghiệm người dùng sát hơn.

## Phần B: Resilience dưới chaos

**B1.** Bảng trước/sau theo từng hook (success / p95 TTFT ms / amplification; mỗi dòng là một lượt `lab.py chaos --out` riêng):

| Thay đổi | errors: success / p95 / amp | outage: success / p95 / amp | ratelimit: success / p95 / amp |
|---|---|---|---|
| starter (`results/before/chaos.json`) | 0.7681 / 165.2 / 1.0 | 0.0 / – / 1.0 | 0.8519 / 212.2 / 1.0 |
| + retry 503/504, k=3, full jitter base 0,083 s cap 0,33 s (`results/b1-retry/`) | 1.0 / 422.8 / 1.29 | 0.0 / – / 3.0 | 0.8519 / 208.8 / 1.0 |
| + fallback `fallback-small`, breaker tắt (`results/b2-fallback/`) | 1.0 / 311.4 / 1.29 | 1.0 / 560.7 / 4.0 | 0.8519 / 172.1 / 1.173 |
| + circuit breaker N=5, reset 2 s (`results/b3-breaker/`) | 1.0 / 426.5 / 1.29 | 1.0 / 363.2 / 1.304 | 0.8519 / 179.1 / 1.111 |
| + retry 429 theo `retry-after` (`results/b4-retry429/`) | 1.0 / 374.2 / 1.29 | 1.0 / 357.1 / 1.304 | 0.9136 / 1134.9 / 1.444 |
| bản nộp (`results/chaos.json`) | 1.0 / 434.8 / 1.29 | 1.0 / 388.6 / 1.304 | 0.9506 / 3070.5 / 1.494 |

Chọn base và cap: ngân sách chờ = 800 − p99 285,4 ms ≈ 515 ms. Với k = 3 có hai lần retry, tổng chờ tối đa 0,166 + 0,33 = 0,496 s.
Retry ở errors: lý thuyết 1 − 0,2³ = 99,2% success, số lần gọi kỳ vọng 1,24. Đo được 1,0 và 1,29, khớp.
Retry ở outage: amplification lên 3,0 mà success vẫn 0. Retry không cứu được sự cố kéo dài.
Fallback: cứu success lên 1,0 nhưng amplification thành 4,0, vượt ngưỡng 1,6.
Breaker: đưa amplification về 1,304 và p95 từ 560,7 xuống 363,2 ms. errors.fallback_share = 0 chứng tỏ breaker không mở oan, vì xác suất 5 lỗi liên tiếp là 0,2⁵ ≈ 0,03%.
Lưu ý đo lường: p95 của errors dao động 311–440 ms giữa các lần chạy dù code giống nhau, nên chênh lệch dưới khoảng 100 ms không được coi là tác dụng của thay đổi.

**B2.** Status được retry và lý do: 
- Retry: 503 (provider quá tải hoặc lỗi tạm thời), 504 (timeout hoặc mất kết nối), 429 (hết quota, có retry-after). 
Đặc điểm chung là gửi lại sau một lúc là có thể thành công.
- Không retry: 400 (request sai, gửi lại y nguyên vẫn sai), 401 (sai key). Đây là lỗi vĩnh viễn.
Tác hại nếu retry 4xx là nhân tải lên k lần mà không bao giờ thành công, làm TTFT dài thêm do chờ backoff, và có thể làm breaker mở oan do gateway gọi record(status == 200) nên mọi lỗi đều bị đếm, khiến lỗi phía client làm hỏng đường đi của mọi tenant.
Bằng chứng có sẵn: dòng outage ở b1-retry. Lỗi không tạm thời mà vẫn retry thì tải tăng gấp 3 và success vẫn 0.

**B3.** Đánh đổi `retry-after` với TTFT ở `ratelimit`:
Số so sánh: b3-breaker so với b4-retry429: success 0,8519 lên 0,9136, good 0,8519 xuống 0,8272, p95 179,1 lên 1134,9 ms, amplification 1,111 lên 1,444.
TTFT vọt lên: retry-after ≥ 1 s và code lấy max(retry_after, jitter). Khoảng 15% request bị 429 (12 trên 81 request bị 429 trong `results/b3-breaker/chaos.json`), lớn hơn 5%, nên p95 rơi vào nhóm phải chờ. Request retry hai lần chờ ≥ 2 s, vì thế p95 của bản nộp lên tới 3070,5 ms (good 0,7901). Đuôi trễ tính bằng bội số của giây.
Good giảm: request được retry tiêu token ITPM của cùng một key, đẩy request mới đến vào 429. Retry đã gây hại cho cả request khác, số request thành công ngay lần đầu giảm từ 68 xuống 67
Lí do không retry sớm hơn retry-after là vì bucket chưa nạp lại thì gửi sớm vẫn bị 429 và chỉ thêm tải. Fallback cũng không cứu được vì ITPM tính theo key, dùng chung cho mọi model. Bằng chứng: fallback_share chỉ 0,029 ở b2-fallback.
Lựa chọn giữ retry 429, vì với CSKH một câu trả lời đến sau 1–2 giây vẫn tốt hơn một thông báo lỗi, đồng thời thừa nhận cái giá phải trả: vi phạm SLO latency trong lúc bị rate limit, và cả hai bản đều không đạt 99% availability. Cách sửa gốc rễ là 429 là tín hiệu thiếu quota, nên retry chỉ là chữa triệu chứng. Hướng đúng là tăng ITPM, giới hạn theo token ngay tại gateway (phần C), hoặc chỉ retry khi retry_after nằm trong ngân sách TTFT còn lại.

## Phần C: Công bằng giữa tenant và load shedding

**C1.** Cách chọn `tenant_rate_per_s`, `tenant_burst`:
- Capacity: W = TTFT p50 136,1 + 31 × TPOT 8,72 ≈ 0,400 s, lấy từ baseline máy đo (commit 6d5d040, results/baseline.json). Capacity = 6 slot / 0,4 ≈ 15,0 req/s, khớp mức "~15 req/s" lab in ra.
- Rate = 9: bị kẹp giữa ba ràng buộc: chaos: shop gửi 8 req/s, nên cần rate ≥ 8; fairness: 5 + rate ≤ 15,0, nên rate ≤ 10; ramp: 3 × 9 = 27 ≥ capacity, nên bucket không làm mất goodput, phần thừa do shedding xử lý.
- Burst = 15 ≈ 0,8 giây tải: hấp thụ đợt dồn Poisson (độ lệch chuẩn ≈ √8 ≈ 2,8 request/s) đồng thời backlog ban đầu khi noisy xả hết burst ≈ 15 / 16,3 ≈ 0,9 s, vẫn trong ngân sách chờ khoảng 0,5 s.
Burst phải ≥ 1, nếu không bucket không bao giờ tích đủ 1 token và chặn toàn bộ request.
max_inflight = 6 + 15,0 × 0,51 s ≈ 13 (định luật Little).
- Đánh đổi: trong `results/chaos.json` (ratelimit), có 2 trên 81 request shop bị tenant_rate_limit vì 8 req/s sát rate 9. Vì mọi tenant dùng chung một rate, muốn shop không bị chặn thì noisy cũng được nhận thêm.

**C2.** 503 sớm so với xếp hàng, số `shop`/`noisy` trước và sau:
| Lượt | shop good / success / p95 TTFT | noisy good / success / p95 TTFT | noisy status |
|---|---|---|---|
| không bucket, không shed (`results/c0-before/fairness.json`) | 0.1111 / 0.9722 / 9947.9 | 0.0557 / 0.9934 / 11271.8 | 200: 303, 429: 1, 503: 1 |
| + bucket 9 req/s, burst 7 (`results/c1-bucket/fairness.json`) | 1.0 / 1.0 / 407.5 | 0.3148 / 0.3148 / 459.0 | 200: 96, 429: 209 |
| + shed `max_inflight` 13 (`results/c2-shed/fairness.json`) | 0.9722 / 0.9722 / 369.6 | 0.3148 / 0.3148 / 454.3 | 200: 96, 429: 209 |
| + nới burst 15 (`results/c3-final/fairness.json`) | 0.9444 / 0.9444 / 335.7 | 0.3213 / 0.3213 / 490.5 | 200: 98, 503: 6, 429: 201 |
| bản nộp (`results/fairness.json`) | 0.9444 / 0.9444 / 379.2 | 0.3213 / 0.3213 / 499.3 | 200: 98, 503: 6, 429: 201 |
- Trước: shop success 0,97 nhưng p95 khoảng 9,9 s, good chỉ 0,11. Tải 35 req/s gấp khoảng 2,4 lần capacity, hàng đợi phình liên tục, shop xếp sau khoảng 300 request của noisy.
- Bucket: noisy bị trả 429 ngay, tổng tải còn khoảng 14 req/s, dưới capacity. shop good từ 0,11 lên 1,0, p95 giảm khoảng 24 lần. Noisy cũng tốt lên (good từ 0,056 lên 0,315).
Vì sao từ chối sớm tốt hơn: request vượt capacity đằng nào cũng trễ SLO mà còn kéo request khác trễ theo. Từ chối ngay gần như không tốn tài nguyên, và báo cho client biết để backoff.
- Shedding: ở fairness, shedding chỉ shed thêm 1 request của shop (good từ 1,0 xuống 0,9722), vì bucket đã đủ. Vẫn giữ vì shedding bảo vệ provider khi mọi tenant đều trong quota nhưng tổng tải vượt capacity (ramp, CP4).


**C3.** Token bucket khi có nhiều replica và bản production:
- Nhiều replica: bucket trong bộ nhớ nhân lên theo số replica. Với 3 replica, mỗi tenant được 3 × 9 = 27 req/s, vượt capacity khoảng 14,7. max_inflight cũng chỉ thấy tải của riêng một replica.
- Redis + Lua: đặt bucket chung trên Redis. Phép "nạp lại + trừ token" chạy trong một script Lua để nguyên tử, tránh hai replica cùng lấy một token.
- Giới hạn theo token: provider tính quota bằng ITPM. Gateway nên trừ trước số token đầu vào cộng max_tokens, rồi hoàn lại phần chưa dùng. 429 ở ratelimit (phần B) chính là hậu quả của việc gateway giới hạn theo request.
- Breaker bỏ qua 429: có 1 request breaker_open trong results/chaos-ratelimit.requests.jsonl, vì 429 bị đếm là model hỏng. Bản production nên chỉ đếm 5xx và timeout.

## Phần D: Capacity, đầu gối, Little's law

**D1.** Đầu gối trước và sau, goodput theo offered: 
| offered (req/s) | trước `results/d0-before/ramp.csv`: goodput / p95 / good | sau `results/ramp.csv`: goodput / p95 / good |
|---|---|---|
| 4 | 3.5 / 165.2 / 1.0 | 3.5 / 166.8 / 1.0 |
| 8 | 6.33 / 222.2 / 1.0 | 6.33 / 222.7 / 1.0 |
| 12 | 11.83 / 398.9 / 1.0 | 11.83 / 408.6 / 1.0 |
| 16 | 15.33 / 889.9 / 0.8762 | 16.5 / 588.8 / 0.9429 |
| 20 | 6.17 / 1713.6 / 0.319 | 16.17 / 606.9 / 0.8362 |
| 24 | 6.5 / 3324.2 / 0.269 | 16.33 / 676.8 / 0.6759 |
| 28 | 3.0 / 5313.0 / 0.1017 | 16.67 / 702.7 / 0.565 |
16 req/s ở cả hai bản (results/d0-before/ramp_meta.json, results/ramp_meta.json)
Đầu gối trước và sau: (điền từ ramp_meta.json). max_goodput_rps trước là 15,33, sau là 16,67.
Trước khi sửa: goodput sụp từ 15,33 xuống 3,0 (khoảng 20% đỉnh), p95 lên 5,3 s. Tải open-loop vẫn đổ vào nên hàng đợi phình.
Sau khi sửa: goodput đi ngang khoảng 16,2–16,7, p95 ≤ 703 ms. Ở bậc 28 đạt 100% max_goodput_rps.
Policy không dời được đầu gối, vì đầu gối do số slot của provider quyết định. Policy chỉ biến sụp đổ thành đi ngang.

**D2.** Kiểm Little's law:
Lý thuyết: W = 0,12 + 31 × 0,008 = 0,368 s (MODELS trong vlab/provixder.py), nên thông lượng tối đa = 6 / 0,368 ≈ 16,3 req/s, khớp mức đi ngang 16,2–16,7.
Kiểm L = λ·W:
12 req/s: L ≈ 4,4 < 6 slot, chưa có hàng đợi.
16 req/s: L ≈ 5,9 ≈ 6, hàng đợi bắt đầu, good_rate lần đầu dưới 0,99.

Đầu gối lý thuyết khớp với đo đạc.

Vì sao C1 tính ra 15: con số đó dùng TTFT đo ở gateway, đã gồm overhead của gateway và Windows. Overhead này làm TTFT đo được cao hơn nhưng không chiếm slot của provider.
Vì sao 16,67 nhỉnh hơn 16,3: do jitter TTFT, và goodput tính theo số request đến trong cửa sổ 6 giây.

**D3.** Số replica cho 60 req/s và giả định: 
Provider: chạy ở 75% capacity để chừa biên cho đợt dồn: 60 / (16,3 × 0,75) ≈ 4,9, làm tròn lên 5, cộng 1 dự phòng (N+1), tổng 6 replica.
Gateway: không giữ trạng thái, ≥ 3 replica để sẵn sàng. Điều kiện: bucket chuyển sang Redis, và max_inflight chia theo số replica (liên hệ C3).
Giả định quota: 60 req/s chia 3 tenant, mỗi key 20 req/s × 72 input token × 60 = 86 400 token/phút, vượt ITPM_PER_KEY = 60 000. Cần tăng quota hoặc dùng thêm key, nếu không thì thêm replica cũng vẫn bị 429.
Các giả định khác: tải chia đều cho 3 tenant, mỗi request khoảng 32 output token, toàn bộ dùng main-large, không có sự cố.

## Phần E: Cảnh báo, runbook, postmortem

**E1.** Ngưỡng và % budget mỗi rule:
% budget trong cửa sổ dài = burn × cửa sổ dài / 720 h:
page-fast: 14,4 × 1 / 720 = 2%;
page-slow: 6 × 6 / 720 = 5%;
ticket: 1 × 72 / 720 = 10%.
Page hay ticket: tiêu 2%/h nghĩa là hết budget trong khoảng 2 ngày, phải đánh thức người trực. Tiêu 10%/3 ngày thì xử lý trong giờ làm việc.
Cửa sổ ngắn (1/12): giúp alert tắt nhanh khi sự cố đã hết.
Độ trễ: dẫn bảng trên, kèm budget_consumed: fast_burn 4,66%, slow_burn 2,4%, chronic 19,13%.
Vì sao không page nhầm:
blip có burn 30 trong 3 phút, trung bình trên 1 h chỉ còn 30 × 3 / 60 = 1,5 < 14,4;
spike 5% trong 1 phút, trung bình trên 1 h chỉ khoảng 0,08;
noise = 0 ở cả 3 rule.
Đánh đổi: cửa sổ dài chống nhiễu, nhưng làm fast_burn mất 34 phút mới bị phát hiện, tức hơn nửa thời gian sự cố.

**E2.** Runbook cảnh báo page nhanh:
Ý nghĩa: burn > 14,4 cả trong 1 h lẫn 5 phút gần nhất, tức đang tiêu ≥ 2% budget mỗi giờ.
5 phút đầu: nhận alert, mở dashboard success rate và TTFT p95, tách theo tenant và model. Lọc log có status != 200 và đếm theo reason.
Phân loại theo reason, mỗi nhóm một hành động:
provider_503 / breaker_open → kiểm fallback = true có tăng không. Nếu fallback chưa đỡ được, kiểm trang trạng thái provider và breaker của fallback-small.
provider_429 → hết quota: giảm max_tokens, siết bucket, xin tăng ITPM.
tenant_rate_limit / shed tập trung ở một tenant → noisy neighbour: hạ rate của tenant đó.
Lỗi xuất hiện trùng thời điểm deploy → rollback.
Escalate: sau 15 phút burn không giảm, hoặc khi đã tiêu > 5% budget, gọi cho người phụ trách provider hoặc trưởng ca.
Đóng: khi cửa sổ 5 phút dưới ngưỡng ổn định, ghi lại budget đã tiêu, mở postmortem nếu ≥ 2% budget.

**E3.** Postmortem sự cố `fast_burn` (≤ 1 trang):
Tóm tắt: ngày 6 (phút 7800 tính từ đầu chu kỳ), 10:00–11:00, 25% request lỗi.
Tác động: tiêu 4,66% budget 30 ngày (results/alerts.json). Ước tính khoảng 300 req/phút × 60 × 25% ≈ 4500 request lỗi, vì sự cố xảy ra trong khung giờ lưu lượng ngày.
Timeline:
10:00 bắt đầu;
10:34 page-fast bắn (page_delay_min = 34);
10:34–11:00 giảm thiểu theo runbook;
11:00 kết thúc;
alert tắt sau khi cửa sổ 5 phút hạ dưới ngưỡng.
Nguyên nhân gốc (giả định): provider trả 503 cho khoảng 25% request. Ghi rõ đây là giả định vì dữ liệu là mô phỏng.
Điều làm tốt:
alert bắt đúng sự cố, không page nhầm blip và spike;
breaker và fallback (phần B) giới hạn được thiệt hại khi model chính hỏng.
Điều cần cải thiện:
34 / 60 phút trôi qua trước khi có người biết;
chưa có dashboard tách lỗi theo reason.
Action item (có người phụ trách và hạn chót):
thêm rule phát hiện nhanh hơn cho burn rất cao;
dashboard theo reason/model;
kiểm thử chaos định kỳ với fallback;
thêm alert khi provider trả 503 tăng đột biến.
Văn phong không đổ lỗi: nói về hệ thống và quy trình, không nói về người.

## Ghi chú dùng AI

Công cụ: Claude

**AI đã làm:**
- Đọc repo và giải thích đề, các khái niệm (SLI/SLO, TTFT/TPOT, full jitter, circuit breaker, token bucket, Little's law, burn rate) và cách gateway gọi các hook trong `vlab/gateway.py`.
- Viết khung code cho các hook trong `submission/policy.py`: `backoff_delay`, `is_retryable`, lớp `CircuitBreaker`, lớp `TokenBucket`, `should_shed`. Các tham số và lựa chọn (danh sách status retry, `BACKOFF_BASE_S`, `BACKOFF_CAP_S`, `max_attempts`, `fallback_model`, ngưỡng breaker, `tenant_rate_per_s`, `tenant_burst`, `max_inflight`) do tôi chọn, dựa trên phép tính AI hướng dẫn (ngân sách TTFT, capacity theo Little).
- Chỉ ra lỗi trong quá trình làm: hook chưa có hiệu lực, giá trị burst < 1 làm chặn toàn bộ request, cửa sổ rule ticket sai đơn vị, 429 làm breaker mở.

**Tôi đã kiểm tra lại bằng cách:**
- Chạy mọi kịch bản trên máy của mình (`lab.py baseline/chaos/fairness/ramp/burn`), lưu từng bước thay đổi vào thư mục `results/` riêng (`before`, `b1-retry` … `b4-retry429`, `c0-before` … `c2-shed`, `d0-before`). Mọi số trong báo cáo lấy từ các tệp đó.
- Kiểm từng hook trực tiếp bằng `py -c` trước khi chạy kịch bản. So kết quả với dự đoán lý thuyết: success 1 − 0,2³, amplification ≈ 1,24, capacity 6/W, độ trễ phát hiện ≈ ngưỡng/burn × cửa sổ dài.
- Tự tính lại p95 TTFT từ `results/baseline.requests.jsonl` và đối chiếu với `results/baseline.json`.
- Đối chiếu các ngưỡng tự kiểm trong `CHECKPOINTS.md` và chạy `py -m labkit` trước khi nộp.
