# Báo cáo Day 25: SRE cho dịch vụ LLM

Họ tên: Đào Vũ Minh Khánh · MSSV: 2A202603878 · Máy đo (CPU, số lõi, OS, Python): Intel Core I7-1260P, 12 lõi, Windows 11, Python 3.13

Mọi số liệu dẫn kèm đường dẫn tệp trong `results/`.

## Phần A: SLI, SLO và baseline

**A1.** SLI đã chọn và lý do tách TTFT/TPOT: 
SLI availability: [định nghĩa: tỉ lệ request status 200 / tổng request]. Baseline đo được: 137/137 = 1,0.
SLI latency: [định nghĩa: tỉ lệ request thành công có TTFT ≤ 800ms , đo ở gateway từ lúc nhận request đến token đầu tiên] Baseline đo được: good_rate = 1,0, p95 TTFT = 197,0 ms.
SLO (submission/slo.json): p95 TTFT ≤ 800 ms; availability ≥ 99% trong 30 ngày.
TPOT p50/p95 = 8,72/8,81 ms (gần như không đổi), trong khi TTFT p50 → p99 = 136,1 → 296,2 ms (gấp 2,2 lần), theo results/baseline.json. Số này cho thấy độ biến động nằm ở TTFT.
TTFT phụ thuộc hàng đợi slot và retry/backoff, tức phần gateway điều khiển được. TPOT phụ thuộc model (8 ms/token ở main-large, 4 ms ở fallback-small) và số token. Nếu gộp thành một con số latency thì request dài sẽ trông như chậm dù token đầu tiên đến rất nhanh.

**A2.** p95 TTFT tự tính và so với `results/baseline.json`: 197.0 (tự tính từ results/baseline.requests.jsonl) so với 197.0
Lab dùng nearest-rank: sorted[int(0.95·n)], với n = 137 là phần tử thứ 130 (đếm từ 0). Dùng nội suy thì tính ra p95=185.2
Chênh lệch 11,8 ms khi dùng nội suy là vì công thức phân vị khác nhau. Nearest-rank lấy một mẫu thật, còn nội suy lấy giá trị giữa hai mẫu. Trung bình = 142,2 ms, thấp hơn p95, nên báo cáo bằng trung bình sẽ che mất đuôi.
Giới hạn: Trên Windows TTFT cao hơn có thể do `time.sleep` kém chính xác hơn Linux.

**A3.** Error budget 30 ngày (phút, số request lỗi ở 300 req/phút): 432 phút
Ta có 1% * 30 * 24 * 60 = 432. Nếu mỗi phút có 300 req thì trong 30 ngày sẽ có 300 * 30 * 24 * 60 request, số request lỗi là 1% con số trên tức 129600 request lỗi trong 30 ngày tương đương trung bình 3 request lỗi mỗi phút.
432 phút là quy đổi theo thời gian (tương đương sập hoàn toàn 7,2 giờ). Thực tế lưu lượng không đều (kịch bản burn dùng 300 req/phút ban ngày, 80 req/phút ban đêm), nên một phút sập lúc cao điểm tiêu nhiều budget hơn lúc đêm. Vì vậy SLO theo số request phản ánh trải nghiệm người dùng sát hơn.

## Phần B: Resilience dưới chaos

**B1.** Bảng trước/sau theo từng hook:

| Thay đổi | errors: success / p95 / amp | outage: success / p95 / amp | ratelimit: success / p95 / amp |
|---|---|---|---|
| starter (`results/before/chaos.json`) | _(điền)_ | _(điền)_ | _(điền)_ |
| _(điền)_ | _(điền)_ | _(điền)_ | _(điền)_ |

**B2.** Status được retry và lý do: _(điền)_

**B3.** Đánh đổi `retry-after` với TTFT ở `ratelimit`: _(điền)_

## Phần C: Công bằng giữa tenant và load shedding

**C1.** Cách chọn `tenant_rate_per_s`, `tenant_burst`: _(điền)_

**C2.** 503 sớm so với xếp hàng, số `shop`/`noisy` trước và sau: _(điền)_

**C3.** Token bucket khi có nhiều replica và bản production: _(điền)_

## Phần D: Capacity, đầu gối, Little's law

**D1.** Đầu gối trước và sau, goodput theo offered: _(điền)_

**D2.** Kiểm Little's law: _(điền)_

**D3.** Số replica cho 60 req/s và giả định: _(điền)_

## Phần E: Cảnh báo, runbook, postmortem

**E1.** Ngưỡng và % budget mỗi rule: _(điền)_

**E2.** Runbook cảnh báo page nhanh: _(điền)_

**E3.** Postmortem sự cố `fast_burn` (≤ 1 trang): _(điền)_

## Ghi chú dùng AI

_(điền)_
