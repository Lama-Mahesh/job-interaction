from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from uuid import UUID
import os, httpx

from .auth import current_user, UserCtx
from .schema import InteractionOut
from .service import get_or_bootstrap, accept_job, cancel_job, complete_job, ensure_indexes

from .db import db

API_PREFIX = "/api/v1"  # versioned base path for gateway routing
ROOT_PATH = os.getenv("ROOT_PATH", "")  # e.g. "/job-interaction" if mounted behind gateway
JOB_SVC_URL = os.getenv("JOB_SVC_URL", "http://localhost:3001")

api = FastAPI(
    title="Job Interaction Service (Mongo)",
    version="1.2.0",
    root_path=ROOT_PATH  # lets a gateway mount your service at a sub-path
)

# CORS (allow local dev + gateway)
api.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ALLOW_ORIGINS", "*").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@api.on_event("startup")
async def startup():
    await ensure_indexes()

@api.get("/healthz")
def healthz():
    return {"status": "ok"}

# --- Error shape normalizer (helpful for gateways/clients) ---
@api.middleware("http")
async def add_request_context(request: Request, call_next):
    response = await call_next(request)
    # add a simple correlation header if none present; gateways can also inject X-Request-ID
    if "x-request-id" not in response.headers:
        response.headers["x-request-id"] = request.headers.get("x-request-id", "")
    return response

def map_job_payload(payload: dict) -> dict:
    raw_id = payload.get("id")
    customer = payload.get("customerId")
    status = (payload.get("status") or "open").upper()
    if not raw_id or not customer:
        raise KeyError("Missing required fields in job payload (id/customerId)")
    if status not in {"OPEN", "ACCEPTED", "COMPLETED", "CANCELED"}:
        status = "OPEN"
    return {"id": raw_id, "customerId": customer, "status": status}

# async def fetch_job(job_id: UUID) -> dict:
#     url = f"{JOB_SVC_URL}/api/jobs/{job_id}"
#     try:
#         async with httpx.AsyncClient() as client:
#             r = await client.get(url, timeout=5.0)
#     except httpx.RequestError:
#         raise HTTPException(503, "Job service unavailable")
#     if r.status_code == 404:
#         raise HTTPException(404, "Job not found in Posting/Discovery")
#     if r.status_code >= 400:
#         raise HTTPException(503, "Job service error")
#     try:
#         return map_job_payload(r.json())
#     except Exception:
#         raise HTTPException(502, "Job service payload not understood")

async def fetch_job(job_id: UUID) -> dict:
    """
    Try upstream GET /api/jobs/{jobId}. If it's down/unavailable,
    fall back to local Mongo collection 'jobs' ({id, customerId, status}).
    """
    url = f"{JOB_SVC_URL}/api/jobs/{job_id}"
    try:
        async with httpx.AsyncClient() as client:
            r = await client.get(url, timeout=5.0)
        if r.status_code == 404:
            raise HTTPException(404, "Job not found in Posting/Discovery")
        if r.status_code >= 400:
            # try local fallback
            raise httpx.HTTPStatusError("bad status", request=r.request, response=r)
        payload = r.json()
        raw_id = payload.get("id")
        customer = payload.get("customerId")
        status = (payload.get("status") or "open").upper()
        if not raw_id or not customer:
            raise KeyError("Missing required fields in job payload (id/customerId)")
        if status not in {"OPEN", "ACCEPTED", "COMPLETED", "CANCELED"}:
            status = "OPEN"
        return {"id": raw_id, "customerId": customer, "status": status}
    except Exception:
        # 🔁 Local fallback: look up in Mongo 'jobs' collection
        doc = await db["jobs"].find_one({"id": str(job_id)})
        if not doc:
            raise HTTPException(503, "Job service unavailable and no local job found")
        raw_id = doc.get("id")
        customer = doc.get("customerId")
        status = (doc.get("status") or "open").upper()
        if not raw_id or not customer:
            raise HTTPException(502, "Local job doc missing id/customerId")
        if status not in {"OPEN", "ACCEPTED", "COMPLETED", "CANCELED"}:
            status = "OPEN"
        return {"id": raw_id, "customerId": customer, "status": status}


# ----- Versioned routes under /api/v1 -----

@api.get(f"{API_PREFIX}/jobs/{{job_id}}/interaction", response_model=InteractionOut, tags=["interaction"])
async def read(job_id: UUID):
    doc = await get_or_bootstrap(job_id)
    return InteractionOut(**{**doc, "job_id": UUID(doc["job_id"])})

@api.post(f"{API_PREFIX}/jobs/{{job_id}}/accept", response_model=InteractionOut, tags=["interaction"])
async def accept(job_id: UUID, user: UserCtx = Depends(current_user)):
    job = await fetch_job(job_id)
    if job["status"] != "OPEN":
        raise HTTPException(409, "Job is not OPEN upstream")
    doc = await accept_job(job_id, user.user_id, user.role)
    return InteractionOut(**{**doc, "job_id": UUID(doc["job_id"])})

@api.post(f"{API_PREFIX}/jobs/{{job_id}}/cancel", response_model=InteractionOut, tags=["interaction"])
async def cancel(job_id: UUID, user: UserCtx = Depends(current_user)):
    job = await fetch_job(job_id)
    customer_id = UUID(job["customerId"])
    doc = await cancel_job(job_id, user.user_id, customer_id)
    return InteractionOut(**{**doc, "job_id": UUID(doc["job_id"])})

@api.post(f"{API_PREFIX}/jobs/{{job_id}}/complete", response_model=InteractionOut, tags=["interaction"])
async def complete(job_id: UUID, user: UserCtx = Depends(current_user)):
    _ = await fetch_job(job_id)
    doc = await complete_job(job_id, user.user_id)
    return InteractionOut(**{**doc, "job_id": UUID(doc["job_id"])})


# --- DEV helpers (local fallback visibility) ---
DEV_MODE = os.getenv("DEV_MODE", "1") == "1"  # leave on while developing

@api.get(f"{API_PREFIX}/dev/jobs/{{job_id}}", tags=["dev"])
async def dev_show_local_job(job_id: UUID):
    """
    Show what's stored in local Mongo 'jobs' for this id.
    Helps confirm the fallback will find it.
    """
    if not DEV_MODE: raise HTTPException(404)
    doc = await db["jobs"].find_one({"id": str(job_id)})
    return {"exists": bool(doc), "doc": doc}

@api.post(f"{API_PREFIX}/dev/seed", tags=["dev"])
async def dev_seed_job(body: dict):
    """
    Insert/update a job in local Mongo 'jobs'.
    Body (all strings):
    {
      "id": "uuid",                # if omitted, we generate a random one
      "customerId": "uuid",        # default aaaaaaaa-....
      "status": "open|accepted|completed|canceled"  # default 'open'
    }
    """
    if not DEV_MODE: raise HTTPException(404)
    from uuid import uuid4
    _id = body.get("id") or str(uuid4())
    _customer = body.get("customerId", "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
    _status = (body.get("status") or "open").lower()
    await db["jobs"].update_one(
        {"id": _id},
        {"$set": {"id": _id, "customerId": _customer, "status": _status}},
        upsert=True
    )
    return {"seeded": True, "id": _id, "customerId": _customer, "status": _status}
