import asyncio
import os
import random
import uuid

from fastapi import FastAPI, HTTPException, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

from .telemetry import PAYMENTS, MetricsMiddleware, configure_logging, configure_tracing

logger = configure_logging()
app = FastAPI(title="Payment Service")
app.add_middleware(MetricsMiddleware, logger=logger)


class Payment(BaseModel):
    order_id: str = Field(min_length=1, max_length=64)
    amount: float = Field(gt=0)


class Faults(BaseModel):
    error_rate: float = Field(default=0, ge=0, le=1)
    latency_ms: int = Field(default=0, ge=0, le=10_000)


faults = Faults()


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.get("/metrics")
async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/payments", status_code=201)
async def create_payment(payment: Payment):
    await asyncio.sleep(random.uniform(0.005, 0.03) + faults.latency_ms / 1000)
    if random.random() < faults.error_rate:
        PAYMENTS.labels("failed").inc()
        logger.error("payment provider error", extra={"fields": {"order_id": payment.order_id}})
        raise HTTPException(503, "payment provider unavailable")
    PAYMENTS.labels("succeeded").inc()
    return {"payment_id": str(uuid.uuid4()), "order_id": payment.order_id, "status": "succeeded"}


# Incident drills use this to break the service on purpose. Off by default.
if os.getenv("ENABLE_FAULT_INJECTION") == "true":

    @app.put("/admin/faults")
    async def set_faults(new: Faults):
        global faults
        faults = new
        logger.warning("faults changed", extra={"fields": new.model_dump()})
        return faults


configure_tracing(app)
