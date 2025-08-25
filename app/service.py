from fastapi import HTTPException
from uuid import UUID
from datetime import datetime, timezone
from .models import JobStatus
from .db import db

# Use MongoDB collection "job_interactions"
coll = db["job_interactions"]

# Utility to always get current UTC time
def now(): return datetime.now(timezone.utc)

# Ensure an index exists on job_id (enforce uniqueness)
async def ensure_indexes():
    await coll.create_index("job_id", unique=True)

# Get existing job document, or create a new "OPEN" one
async def get_or_bootstrap(job_id: UUID) -> dict:
    doc = await coll.find_one({"job_id": str(job_id)})
    if doc: return doc
    doc = {"job_id": str(job_id), "status": JobStatus.OPEN,
           "created_at": now(), "updated_at": now()}
    await coll.insert_one(doc)
    return doc

# Accept a job (provider only, OPEN -> ACCEPTED)
async def accept_job(job_id: UUID, actor: UUID, role: str) -> dict:
    if role != "service_provider":
        raise HTTPException(403, "Only providers can accept")
    res = await coll.find_one_and_update(
        {"job_id": str(job_id), "status": JobStatus.OPEN},
        {"$set": {"status": JobStatus.ACCEPTED,
                  "accepted_by": str(actor),
                  "accepted_at": now(),
                  "updated_at": now()}},
        return_document=True
    )
    # If job already accepted by same provider, return it (idempotent)
    if res: return res
    cur = await coll.find_one({"job_id": str(job_id)})
    if cur and cur.get("status") == JobStatus.ACCEPTED and cur.get("accepted_by") == str(actor):
        return cur
    raise HTTPException(409, "Job not available to accept")

# Cancel a job (only accepted provider or original customer)
async def cancel_job(job_id: UUID, actor: UUID, customer_id: UUID) -> dict:
    cur = await get_or_bootstrap(job_id)
    if cur["status"] in (JobStatus.CANCELED, JobStatus.COMPLETED):
        return cur
    if str(actor) not in {cur.get("accepted_by"), str(customer_id)}:
        raise HTTPException(403, "Only accepted provider or customer can cancel")
    res = await coll.find_one_and_update(
        {"job_id": str(job_id)},
        {"$set": {"status": JobStatus.CANCELED,
                  "canceled_by": str(actor),
                  "canceled_at": now(),
                  "updated_at": now()}},
        return_document=True
    )
    return res

# Complete a job (only accepted provider)
async def complete_job(job_id: UUID, actor: UUID) -> dict:
    res = await coll.find_one_and_update(
        {"job_id": str(job_id),
         "status": JobStatus.ACCEPTED,
         "accepted_by": str(actor)},
        {"$set": {"status": JobStatus.COMPLETED,
                  "completed_at": now(),
                  "updated_at": now()}},
        return_document=True
    )
    if not res:
        raise HTTPException(403, "Only the accepted provider can complete")
    return res
