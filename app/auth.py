import os, json
from jose import jwt
from uuid import UUID
from fastapi import Header, HTTPException

# JWT configuration
ALGO = "RS256"                       # Mansoor’s service signs with RS256
PUBKEY = os.getenv("PUBLIC_KEY_PEM", "")  # Public key loaded from .env

# Class to hold authenticated user context (id + role)
class UserCtx:
    def __init__(self, user_id: UUID, role: str):
        self.user_id = user_id
        self.role = role

# Dependency that checks Authorization header on every request
def current_user(authorization: str = Header(None)) -> UserCtx:
    if not authorization:
        raise HTTPException(401, "Missing Authorization header")

    token = authorization.removeprefix("Bearer ").strip()

    # ✅ Case 1: verify a real JWT from Mansoor’s service (if public key is set)
    if PUBKEY:
        try:
            claims = jwt.decode(token, PUBKEY, algorithms=[ALGO])
            return UserCtx(UUID(claims["sub"]), claims["role"])
        except Exception:
            raise HTTPException(401, "Invalid JWT")

    # ✅ Case 2: dev mode (allow JSON payload as Bearer token)
    try:
        payload = json.loads(token)  # e.g. {"sub":"uuid","role":"service_provider"}
        return UserCtx(UUID(payload["sub"]), payload["role"])
    except Exception:
        raise HTTPException(401, "Dev-mode token invalid and no PUBLIC_KEY_PEM set")
