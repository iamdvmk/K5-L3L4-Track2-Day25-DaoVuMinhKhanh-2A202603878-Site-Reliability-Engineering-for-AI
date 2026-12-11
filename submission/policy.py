"""Gateway reliability policy — THIS is the file you edit (Parts B and C).

The frozen gateway (vlab/gateway.py) imports this module and calls the hooks
below on every request. The starter version runs, but it is naive on purpose:
no retry, no circuit breaker, no per-tenant limit, no load shedding. Measure
it first (`make baseline`, `make chaos`), then improve one hook at a time and
measure again. Keep every change you can justify with a number.

Rules: standard library only; do not import from vlab/; keep hook signatures.
"""
from __future__ import annotations

import random
import threading
import time

# --------------------------------------------------------------------------
# Tunables. The lab reads these; justify each value in REPORT.md.
# --------------------------------------------------------------------------
CONFIG = {
    "primary_model": "main-large",
    "fallback_model": "fallback-small",          # e.g. "fallback-small"; None = no fallback
    "max_attempts": 3,               # total tries per model (1 = no retry)
    "request_timeout_s": 10.0,       # per provider call
    "max_inflight": 13,            # gateway concurrency cap (C)
    "tenant_rate_per_s": 9,     # token-bucket refill per tenant, requests/s (C)
    "tenant_burst": 15,            # token-bucket capacity per tenant (C)
    "breaker_failure_threshold": 5,  # consecutive failures that open the breaker (B)
    "breaker_reset_s": 2.0,          # how long the breaker stays open (B)
}


# --------------------------------------------------------------------------
# B1 · Retry with backoff
# --------------------------------------------------------------------------
# -----------------------------------------------------------------------
BACKOFF_BASE_S = 0.083   # độ trễ khởi điểm (giây)
BACKOFF_CAP_S = 0.33   # trần mỗi lần chờ (giây): tổng chờ qua mọi retry phải giữ TTFT < 800 ms
RETRYABLE_STATUSES = frozenset({429, 503, 504})  # mã lỗi tạm thời, chọn trong {429, 503, 504}

def backoff_delay(attempt: int, retry_after_s: float | None, rng: random.Random) -> float:
    """Seconds to wait before retry number `attempt` (1 = first retry).

    Exponential backoff with full jitter (AWS): U(0, min(cap, base * 2^attempt)),
    using the gateway's seeded rng so runs stay reproducible. When the provider
    sent `retry-after` (429), never retry sooner than it asks: retrying earlier
    hits the same empty bucket and only adds load.
    """
    if BACKOFF_BASE_S is None or BACKOFF_CAP_S is None:
        raise ValueError("Chưa chọn BACKOFF_BASE_S / BACKOFF_CAP_S trong policy.py")
    jitter = rng.uniform(0.0, min(BACKOFF_CAP_S, BACKOFF_BASE_S * 2 ** attempt))
    if retry_after_s is not None:
        return max(retry_after_s, jitter)
    return jitter


def is_retryable(status: int) -> bool:
    """Retry only transient failures. Permanent ones (400 bad request,
    401 bad key) fail the same way every time, so a retry is pure extra load."""
    return status in RETRYABLE_STATUSES


# --------------------------------------------------------------------------
# B2 · Circuit breaker (one instance per model)
# --------------------------------------------------------------------------
class CircuitBreaker:
    """closed -> open after `failure_threshold` consecutive failures ->
    half-open once `reset_s` has passed (exactly one probe goes through) ->
    closed if the probe succeeds, open again if it fails.

    Gateway contract (vlab/gateway.py): allow() is called once per model per
    request; record() is called after every attempt, retries included.
    """

    def __init__(self, failure_threshold: int, reset_s: float):
        self.failure_threshold = failure_threshold
        self.reset_s = reset_s
        self.state = "closed"
        self.failures = 0             # consecutive failures
        self.opened_at = 0.0
        self.probe_inflight = False   # half-open: is the single probe out?
        self.lock = threading.Lock()  # gateway is multi-threaded

    def allow(self) -> bool:
        with self.lock:
            if self.state == "closed":
                return True
            if self.state == "open":
                if now() - self.opened_at >= self.reset_s:
                    self.state = "half_open"
                    self.probe_inflight = True
                    return True       # this request is the probe
                return False          # fail fast -> gateway goes to fallback
            # half_open: only one probe at a time
            if self.probe_inflight:
                return False
            self.probe_inflight = True
            return True

    def record(self, success: bool) -> None:
        with self.lock:
            if success:
                self.state = "closed"
                self.failures = 0
                self.probe_inflight = False
                return
            self.failures += 1
            if self.state == "half_open" or self.failures >= self.failure_threshold:
                self.state = "open"   # a failed probe re-opens immediately
                self.opened_at = now()
                self.probe_inflight = False


# --------------------------------------------------------------------------
# C1 · Per-tenant token bucket
# --------------------------------------------------------------------------
class TokenBucket:
    """Per-tenant request limit: refill `rate_per_s` tokens/s up to `burst`,
    one token per request. Starts full so a tenant's first burst is served.
    Thread-safe: the gateway calls allow() from many threads."""

    def __init__(self, rate_per_s: float, burst: int):
        self.rate_per_s = rate_per_s
        self.burst = burst
        self.lock = threading.Lock()
        self.tokens = float(burst)
        self.last = now()

    def allow(self) -> bool:
        with self.lock:
            t = now()
            self.tokens = min(self.burst, self.tokens + (t - self.last) * self.rate_per_s)
            self.last = t
            if self.tokens >= 1.0:
                self.tokens -= 1.0
                return True
            return False


# --------------------------------------------------------------------------
# C2 · Admission control / load shedding
# --------------------------------------------------------------------------
def should_shed(inflight: int, recent_p95_ttft_ms: float | None) -> bool:
    """Admission control: answer 503 now when the gateway already holds as many
    requests as the provider can finish inside the TTFT SLO. A queued request
    beyond that point will miss the SLO anyway and only delays the others."""
    return inflight >= CONFIG["max_inflight"]


def now() -> float:
    return time.monotonic()
