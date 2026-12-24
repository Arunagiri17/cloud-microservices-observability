"use strict";

const { randomUUID } = require("node:crypto");
const { trace } = require("@opentelemetry/api");
const express = require("express");
const pino = require("pino");
const client = require("prom-client");

const logger = pino({
  level: process.env.LOG_LEVEL || "info",
  base: { service: process.env.OTEL_SERVICE_NAME || "order-service" },
  messageKey: "msg",
  timestamp: () => `,"ts":"${new Date().toISOString()}"`,
  formatters: { level: (label) => ({ level: label }) },
});

client.collectDefaultMetrics();

// These names and labels match payment-service, so dashboards and alert rules
// work for both without per-service queries.
const requests = new client.Counter({
  name: "http_requests_total",
  help: "HTTP requests handled",
  labelNames: ["method", "route", "status"],
});
const duration = new client.Histogram({
  name: "http_request_duration_seconds",
  help: "HTTP request duration in seconds",
  labelNames: ["method", "route"],
  buckets: [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5],
});
const inFlight = new client.Gauge({
  name: "http_requests_in_flight",
  help: "HTTP requests being handled now",
});
const orders = new client.Counter({
  name: "orders_total",
  help: "Orders received",
  labelNames: ["result"],
});

function measure(req, res, next) {
  const start = process.hrtime.bigint();
  // Read the span now: the async context may be gone when "close" fires.
  const traceId = trace.getActiveSpan()?.spanContext().traceId;
  inFlight.inc();
  // "close" also fires when the client disconnects early; "finish" does not.
  res.once("close", () => {
    inFlight.dec();
    const seconds = Number(process.hrtime.bigint() - start) / 1e9;
    const route = req.route ? req.route.path : "unmatched";
    // 499: the client left before a response was sent.
    const status = res.writableFinished ? res.statusCode : 499;
    requests.inc({ method: req.method, route, status });
    duration.observe({ method: req.method, route }, seconds);
    logger[status >= 500 ? "error" : "info"](
      { method: req.method, route, status, duration_ms: Math.round(seconds * 1e4) / 10, trace_id: traceId },
      "request"
    );
  });
  next();
}

function createApp({ paymentUrl, paymentTimeoutMs = 3000 }) {
  const app = express();
  app.disable("x-powered-by");

  // Registered before measure(): probes would dilute the error rate and latency.
  app.get("/health", (_req, res) => res.json({ status: "healthy" }));
  app.get("/metrics", async (_req, res) => {
    res.type(client.register.contentType).send(await client.register.metrics());
  });

  app.use(measure);
  app.use(express.json({ limit: "10kb" }));

  app.post("/orders", async (req, res) => {
    const { item, amount } = req.body ?? {};
    if (typeof item !== "string" || !item || typeof amount !== "number" || !(amount > 0)) {
      orders.inc({ result: "rejected" });
      return res.status(400).json({ error: "item (string) and amount (number > 0) are required" });
    }

    const orderId = randomUUID();
    try {
      const payment = await fetch(`${paymentUrl}/payments`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ order_id: orderId, amount }),
        signal: AbortSignal.timeout(paymentTimeoutMs),
      });
      if (!payment.ok) throw new Error(`payment-service returned ${payment.status}`);
      const { payment_id } = await payment.json();
      orders.inc({ result: "paid" });
      return res.status(201).json({ order_id: orderId, payment_id, status: "paid" });
    } catch (err) {
      orders.inc({ result: "payment_failed" });
      logger.error(
        { order_id: orderId, err: err.message, trace_id: trace.getActiveSpan()?.spanContext().traceId },
        "payment failed"
      );
      return res.status(502).json({ error: "payment failed", order_id: orderId });
    }
  });

  return app;
}

module.exports = { createApp, logger };
