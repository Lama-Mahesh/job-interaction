from pydantic import BaseModel
from uuid import UUID
from datetime import datetime

# Defines the JSON shape we return to clients.
# Pydantic handles validation & conversion.
class InteractionOut(BaseModel):
    job_id: UUID
    status: str
    accepted_by: UUID | None = None
    accepted_at: datetime | None = None
    completed_at: datetime | None = None
    canceled_at: datetime | None = None
    canceled_by: UUID | None = None
