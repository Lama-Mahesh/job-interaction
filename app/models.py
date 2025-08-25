# Simple status constants for the Job lifecycle.
# With Mongo we don’t need SQLAlchemy models (schema-less DB).
class JobStatus(str):
    OPEN = "OPEN"          # Job created but not yet accepted
    ACCEPTED = "ACCEPTED"  # Job taken by a service provider
    COMPLETED = "COMPLETED" # Job finished by provider
    CANCELED = "CANCELED"   # Job canceled (by provider or customer)
