"use strict";

// Loaded with --require, before express and http, so they can be instrumented.
// Traces are exported only when an OTLP endpoint is set.
if (process.env.OTEL_EXPORTER_OTLP_ENDPOINT) {
  const { NodeSDK } = require("@opentelemetry/sdk-node");
  const { OTLPTraceExporter } = require("@opentelemetry/exporter-trace-otlp-http");
  const { HttpInstrumentation } = require("@opentelemetry/instrumentation-http");
  const { ExpressInstrumentation } = require("@opentelemetry/instrumentation-express");
  const { UndiciInstrumentation } = require("@opentelemetry/instrumentation-undici");

  const sdk = new NodeSDK({
    traceExporter: new OTLPTraceExporter(),
    instrumentations: [
      new HttpInstrumentation({
        ignoreIncomingRequestHook: (req) => req.url === "/health" || req.url === "/metrics",
      }),
      new ExpressInstrumentation(),
      new UndiciInstrumentation(), // fetch(): passes the trace on to payment-service
    ],
  });
  sdk.start();
  process.on("SIGTERM", () => sdk.shutdown().finally(() => process.exit(0)));
}
