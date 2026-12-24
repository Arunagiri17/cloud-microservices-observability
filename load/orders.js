import http from "k6/http";
import { check } from "k6";

// Steady traffic. Override with -e RATE=50 -e DURATION=10m.
export const options = {
  scenarios: {
    orders: {
      executor: "constant-arrival-rate",
      rate: Number(__ENV.RATE || 20),
      timeUnit: "1s",
      duration: __ENV.DURATION || "5m",
      preAllocatedVUs: 50,
    },
  },
  thresholds: { http_req_failed: ["rate<0.01"], http_req_duration: ["p(99)<500"] },
};

export default function () {
  const res = http.post(
    `${__ENV.BASE_URL || "http://localhost:8002"}/orders`,
    JSON.stringify({ item: "book", amount: 25 }),
    { headers: { "Content-Type": "application/json" } }
  );
  check(res, { "order paid": (r) => r.status === 201 });
}
