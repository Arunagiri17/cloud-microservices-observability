# Runbook

Start with the [Golden Signals dashboard](http://localhost:3000/d/golden-signals). When
payment-service is alerting, matching order-service alerts are suppressed, because
order-service fails whenever its dependency does.

## HighErrorRate
More than 5% of requests returned 5xx over 1 minute, for 30 seconds.
1. In **Error logs**, expand a line and choose **Open trace**. The first failing span is the cause.
2. If only order-service is alerting, look for `payment failed` in its logs. The `err` field
   tells a timeout from a bad response.
3. After a drill, clear any leftover fault:
   `curl -X PUT localhost:8001/admin/faults -H 'content-type: application/json' -d '{}'`

## HighLatencyP99
p99 was above 500 ms over 1 minute, for 30 seconds.
1. Compare p50. If it rose too, everything is slow: check CPU and the dependency.
   If it did not, only some requests are slow: find one in Jaeger.
2. order-service gives up on a payment after 3 s, so more latency turns into 502s.

## ErrorBudgetBurn
Errors are using the 99.5% SLO's budget at 14.4 times the sustainable rate, over both 1 hour
and 5 minutes. Treat it like HighErrorRate. It can start later and stay on longer.

## ServiceDown
The `/health` probe has failed for 15 seconds.
1. `docker compose ps`, then `docker compose logs --tail 50 <service>`.
2. `docker inspect` shows `OOMKilled` if the container hit its memory limit.

## HighMemory
A service has used over 200 MiB of its 256 MiB limit for 2 minutes. Check whether memory
follows traffic (load) or climbs steadily (leak).

## DiskAlmostFull
Less than 10% of disk space is free. On Docker Desktop this is the disk of the Docker VM.
`docker system df` shows what is using it.

## MonitoringTargetDown
Prometheus cannot scrape part of the monitoring stack, so other alerts may be missing data.
`docker compose logs` for the target named in the alert.
