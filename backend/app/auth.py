"""One-click demo login by role. Tokens are HMAC-SHA256 signed (no external JWT dependency).
Every API route checks the caller's role against the pages that role may open."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from fastapi import Depends, Header, HTTPException

from .config import settings
from .store import store

TOKEN_TTL = 12 * 3600


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign(payload: dict) -> str:
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64(hmac.new(settings.jwt_secret.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def verify(token: str) -> dict:
    try:
        body, sig = token.split(".")
        good = _b64(hmac.new(settings.jwt_secret.encode(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good):
            raise ValueError("bad signature")
        data = json.loads(_unb64(body))
        if data.get("exp", 0) < time.time():
            raise ValueError("expired")
        return data
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=401, detail=f"Invalid session: {e}") from e


# Story-mode page access per role (overrides the seed's page lists, which pre-date the chapter layout)
ROLE_PAGES: dict[str, list[str]] = {
    "admin": ["command", "oee", "losses", "breakdowns", "scrap", "tools", "forecast", "capacity", "inventory",
              "council", "voice", "ask", "impact", "trust"],
    "plant_head": ["command", "oee", "losses", "breakdowns", "scrap", "tools", "forecast", "capacity", "inventory",
                   "council", "voice", "ask", "impact", "trust"],
    "supervisor": ["command", "oee", "losses", "breakdowns", "scrap", "tools", "council", "voice", "ask", "impact"],
    "maintenance": ["command", "oee", "losses", "breakdowns", "tools", "council", "voice", "ask", "impact"],
    "quality": ["command", "oee", "losses", "scrap", "council", "ask", "impact"],
    "planning": ["command", "oee", "forecast", "capacity", "inventory", "council", "ask", "impact"],
    "stores": ["command", "forecast", "inventory", "council", "ask", "impact"],
}
HOME = {"admin": "command", "plant_head": "command", "supervisor": "oee", "maintenance": "tools", "quality": "scrap",
        "planning": "forecast", "stores": "inventory"}


def role_row(code: str) -> dict:
    r = store.t("roles")
    hit = r[r["code"] == code]
    if not len(hit):
        raise HTTPException(status_code=404, detail="Unknown role")
    row = hit.iloc[0].to_dict()
    row["pages"] = ROLE_PAGES.get(code) or (list(row["pages"]) if row.get("pages") is not None else [])
    row["home_page"] = HOME.get(code, row.get("home_page"))
    return row


def user_payload(role_code: str) -> dict:
    role = role_row(role_code)
    u = store.t("app_users")
    hit = u[(u["role_code"] == role_code) & (u["is_active"] != False)]  # noqa: E712
    if not len(hit):
        raise HTTPException(status_code=403, detail="No active demo user for this role")
    user = hit.iloc[0]
    return {
        "email": user["email"], "role": role_code, "role_name": role["name"],
        "persona": role["persona"], "pages": role["pages"], "home_page": role["home_page"],
        "can_approve": bool(role["can_approve"]) and role_code != "admin", "accent": role["accent"],
    }


def role_for_credentials(email: str, password: str) -> str:
    """Email + password sign-in for the seeded demo users (shared DEMO_PASSWORD from backend/.env)."""
    if not settings.demo_password:
        raise HTTPException(status_code=503, detail="Password sign-in is not configured. Set DEMO_PASSWORD in backend/.env or use a quick role button.")
    u = store.t("app_users")
    hit = u[(u["email"].str.lower() == email.strip().lower()) & (u["is_active"] != False)]  # noqa: E712
    ok = hmac.compare_digest(password.encode(), settings.demo_password.encode())
    if not len(hit) or not ok:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return str(hit.iloc[0]["role_code"])


def current_user(authorization: str = Header(default="")) -> dict:
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Not signed in")
    data = verify(authorization.split(" ", 1)[1])
    actor = data.get("actor") or data["role"]
    return user_payload(data["role"]) | {"sub": data["sub"], "actor": actor, "can_view_as": actor in ("admin", "plant_head")}


def require(page: str):
    def dep(user: dict = Depends(current_user)) -> dict:
        if page not in user["pages"]:
            raise HTTPException(status_code=403, detail=f"Your role ({user['role_name']}) cannot open '{page}'.")
        return user
    return dep


def audit(user: dict | None, action: str, detail: dict | None = None) -> None:
    try:
        from .db import execute
        execute(f"INSERT INTO {settings.schema}.audit_log (user_email, role_code, action, detail) VALUES (%s,%s,%s,%s)",
                ((user or {}).get("email"), (user or {}).get("role"), action, json.dumps(detail or {}, default=str)))
    except Exception:
        pass  # auditing must never break the request
