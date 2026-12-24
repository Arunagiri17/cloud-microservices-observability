"use strict";

const { createApp, logger } = require("./app");

const port = Number(process.env.PORT || 8000);
const paymentUrl = process.env.PAYMENT_URL || "http://localhost:8001";

createApp({ paymentUrl }).listen(port, "0.0.0.0", () => logger.info({ port, paymentUrl }, "listening"));
