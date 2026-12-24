"use strict";
process.env.LOG_LEVEL = "silent";

const assert = require("node:assert/strict");
const http = require("node:http");
const { after, before, test } = require("node:test");
const { createApp } = require("../src/app");

let payment, server, base;
let paymentStatus = 201;
let paymentDelayMs = 0;

const listen = (handler) =>
  new Promise((resolve) => {
    const s = http.createServer(handler).listen(0, "127.0.0.1", () => resolve(s));
  });
const url = (s) => `http://127.0.0.1:${s.address().port}`;
const order = (body) =>
  fetch(`${base}/orders`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
const metrics = async () => (await fetch(`${base}/metrics`)).text();

before(async () => {
  payment = await listen((_req, res) =>
    setTimeout(() => {
      res.writeHead(paymentStatus, { "content-type": "application/json" });
      res.end(JSON.stringify({ payment_id: "p1" }));
    }, paymentDelayMs)
  );
  server = await listen(createApp({ paymentUrl: url(payment), paymentTimeoutMs: 100 }));
  base = url(server);
});
after(() => {
  for (const s of [server, payment]) {
    s.closeAllConnections();
    s.close();
  }
});

test("a paid order returns 201 and is counted", async () => {
  const res = await order({ item: "book", amount: 10 });
  assert.equal(res.status, 201);
  assert.equal((await res.json()).payment_id, "p1");
  assert.match(await metrics(), /http_requests_total\{method="POST",route="\/orders",status="201"\} 1/);
});

test("an invalid order returns 400", async () => {
  assert.equal((await order({ item: "book", amount: -1 })).status, 400);
});

test("a payment error returns 502", async () => {
  paymentStatus = 503;
  assert.equal((await order({ item: "book", amount: 10 })).status, 502);
  paymentStatus = 201;
});

test("a slow payment times out and returns 502", async () => {
  paymentDelayMs = 400;
  assert.equal((await order({ item: "book", amount: 10 })).status, 502);
  paymentDelayMs = 0;
});

test("unknown paths share one route label and probes are not measured", async () => {
  await fetch(`${base}/no/such/1`);
  await fetch(`${base}/no/such/2`);
  await fetch(`${base}/health`);
  const body = await metrics();
  assert.match(body, /route="unmatched",status="404"\} 2/);
  assert.doesNotMatch(body, /route="\/health"/);
});
