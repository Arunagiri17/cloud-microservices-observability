# Microservices Observability Platform

Two small services, one in Python and one in Node.js, with metrics, logs, traces and
alerting around them, plus a drill that breaks one on purpose and times how quickly the
stack notices. Everything runs locally with Docker Compose.

![Golden Signals dashboard during a drill](docs/dashboard.png)

```mermaid
graph LR
    Client -->|POST /orders| Order[order-service<br/>Node.js]
    Order -->|POST /payments| Pay[payment-service<br/>FastAPI]
    Prom[Prometheus] -->|scrape /metrics| Order & Pay
    Prom -->|probe /health| BB[Blackbox exporter]
    Order & Pay -->|OTLP traces| Jaeger
    Order & Pay -->|JSON logs| Alloy --> Loki
    Prom -->|alerts| AM[Alertmanager] --> Sink[alert-sink or Slack]
    Prom & Loki & Jaeger --> Grafana
```

## Run it

Needs Docker with about 4 GB of memory. The drill also needs Python 3.

```bash
docker compose up -d --build --wait
docker compose --profile load up k6           # optional: 20 orders/s for 5 minutes
python scripts/incident_drill.py errors       # or: latency
docker compose down -v                        # remove everything, including data
```

| What | Where |
| :-- | :-- |
| Grafana (no login needed to view) | http://localhost:3000 |
| Prometheus | http://localhost:9090 |
| Alertmanager | http://localhost:9093 |
| Jaeger | http://localhost:16686 |
| Alerts received | http://localhost:8003/alerts |

## Drill results

One run of each scenario on 24 December 2026, on a laptop, at 20 orders per second:

| Fault injected into payment-service | Alert | Fault to notification | Fix to resolved |
| :-- | :-- | --: | --: |
| 50% of payments fail | `HighErrorRate` | 58 s | 70 s |
| 800 ms added to every payment | `HighLatencyP99` | 54 s | 70 s |

In both runs the drill also followed a log line from the incident to a trace covering both
services. These are detection and recovery-notice times, not MTTR: the script applies the fix
itself, so the time a person needs to diagnose the problem is not included. Most of the delay
is deliberate: the rules average over 1 minute and must hold for 30 seconds, so that a short
blip does not page anyone.

## Design decisions

- **One metric schema.** Both services expose the same metric names and labels, so one
  dashboard and one set of alert rules covers both. A new service only needs a scrape target.
- **Bounded labels.** Metrics use the route template and unknown paths share one label, so a
  URL scanner cannot create unlimited time series. `trace_id` is structured metadata in Loki,
  not a label, for the same reason.
- **From alert to cause.** Every request log has a `trace_id`, which Grafana turns into a link
  to the trace across both services.
- **Alert on the cause.** order-service fails when payment-service does. Alertmanager
  suppresses the order-service alerts while the payment-service ones are firing.
- **SLO burn rate.** `ErrorBudgetBurn` follows a 99.5% success SLO over two windows, next to
  a simple threshold alert that reacts faster.
- **Alloy, not Promtail.** Promtail reached end of life in March 2026. Alloy replaces it.
- **Jaeger is pinned to 2.20.** Version 2.21 removed the API that Grafana's Jaeger plugin calls.

Each alert links to a section of the [runbook](docs/runbook.md).

## Slack

Put a webhook URL in `secrets/slack_webhook_url` (ignored by git), then:

```bash
docker compose -f docker-compose.yml -f docker-compose.slack.yml up -d
```

## Tests

CI runs the service tests, unit tests for the alert rules, config validation and both drills.

```bash
docker build --target test -t t services/payment-service && docker run --rm t
docker build --target test -t t services/order-service && docker run --rm t
docker run --rm -v "$PWD/monitoring/prometheus:/w" -w /w --entrypoint promtool prom/prometheus:v3.17.0 test rules rules.test.yml
```

## Limits

This is a single-machine demo. The fault-injection endpoint has no authentication, Alloy reads
the Docker socket, and nothing is replicated. Ports are bound to localhost for that reason.
