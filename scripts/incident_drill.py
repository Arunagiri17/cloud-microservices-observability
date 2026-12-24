"""Break payment-service on purpose and time the monitoring stack's response.

Usage: python scripts/incident_drill.py [errors|latency]     (stack must be up)

Measures the time from the fault to the alert notification, and from the fix to
the resolved notification. Then checks that the incident can be traced from a
log line to a distributed trace. Standard library only.

A run takes two to three minutes, mostly waiting on the alert rules' own 1m
windows. Shortening those would test a different alert from the one in use.
"""

import json
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ORDERS, PAYMENTS, SINK = (f"http://127.0.0.1:{p}" for p in (8002, 8001, 8003))
LOKI, JAEGER = "http://127.0.0.1:3100", "http://127.0.0.1:16686"
SCENARIOS = {
    "errors": ({"error_rate": 0.5}, "HighErrorRate", 'status="503"'),
    "latency": ({"latency_ms": 800}, "HighLatencyP99", "duration_ms>=800"),
}
RATE, BASELINE_S, TIMEOUT_S = 20, 20, 180


def call(url, body=None, method=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data, {"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req, timeout=10) as res:
        return json.load(res)


def send_order(counts, lock):
    try:
        call(f"{ORDERS}/orders", {"item": "book", "amount": 25})
        key = "ok"
    except (urllib.error.URLError, OSError):
        key = "failed"
    with lock:
        counts[key] += 1


def generate_load(stop, counts):
    lock = threading.Lock()
    due = time.monotonic()
    while not stop.is_set():
        due += 1 / RATE  # pace by deadline, so slow timers do not lower the rate
        stop.wait(max(0, due - time.monotonic()))
        threading.Thread(target=send_order, args=(counts, lock), daemon=True).start()


def wait_for(alert, status, since):
    while time.time() - since < TIMEOUT_S:
        for a in call(f"{SINK}/alerts"):
            labels = a["labels"]
            if (labels["alertname"], labels.get("service"), a["status"]) == (
                alert, "payment-service", status,
            ) and a["received_at"] >= since:
                return a["received_at"] - since
        time.sleep(0.5)
    sys.exit(f"FAIL: no '{status}' notification for {alert} within {TIMEOUT_S}s")


def trace_from_logs(since, log_filter):
    """Open the trace of the first affected request.

    Not the latest: spans are exported in batches, so new traces lag their logs.
    """
    query = f'{{service="payment-service"}} | json | msg="request" | {log_filter}'
    params = urllib.parse.urlencode({"query": query, "start": int(since * 1e9), "limit": 1, "direction": "forward"})
    streams = call(f"{LOKI}/loki/api/v1/query_range?{params}")["data"]["result"]
    if not streams:
        sys.exit("FAIL: Loki has no matching log line from the incident")
    trace_id = json.loads(streams[0]["values"][0][1])["trace_id"]
    trace = call(f"{JAEGER}/api/traces/{trace_id}")["data"][0]
    return trace_id, sorted(p["serviceName"] for p in trace["processes"].values())


def main():
    scenario = sys.argv[1] if len(sys.argv) > 1 else "errors"
    if scenario not in SCENARIOS:
        sys.exit(__doc__)
    fault, alert, log_filter = SCENARIOS[scenario]
    counts, stop = {"ok": 0, "failed": 0}, threading.Event()

    call(f"{PAYMENTS}/admin/faults", {}, "PUT")
    threading.Thread(target=generate_load, args=(stop, counts), daemon=True).start()
    try:
        print(f"[{scenario}] {RATE} orders/s, healthy for {BASELINE_S}s", flush=True)
        time.sleep(BASELINE_S)
        if counts["failed"]:
            sys.exit(f"FAIL: {counts['failed']} orders failed before the fault was injected")

        broken_at = time.time()
        call(f"{PAYMENTS}/admin/faults", fault, "PUT")
        detected = wait_for(alert, "firing", broken_at)
        print(f"[{scenario}] {alert} notification after {detected:.0f}s", flush=True)

        trace_id, services = trace_from_logs(broken_at, log_filter)
        print(f"[{scenario}] log line -> trace {trace_id} across {services}", flush=True)
        if services != ["order-service", "payment-service"]:
            sys.exit("FAIL: the trace does not cover both services")

        fixed_at = time.time()
        call(f"{PAYMENTS}/admin/faults", {}, "PUT")
        resolved = wait_for(alert, "resolved", fixed_at)
        print(f"[{scenario}] resolved notification {resolved:.0f}s after the fix", flush=True)
    finally:
        stop.set()
        call(f"{PAYMENTS}/admin/faults", {}, "PUT")

    print(json.dumps({
        "scenario": scenario, "alert": alert, "detected_s": round(detected, 1),
        "resolved_s": round(resolved, 1), "orders": counts,
    }))


main()
