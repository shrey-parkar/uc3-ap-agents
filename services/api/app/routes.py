"""ap-api routes for Phase 4 (sign-in, users, reference data) and Phase 5 (uploads)."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field

from . import intake
from .db import Repo, get_repo, iso
from .security import (CurrentUser, current_user, hash_password, issue_token, password_ok, password_problem,
                       require)
from .storage import get_store

router = APIRouter()
MAX_FILES_PER_REQUEST = 20
GENERIC_LOGIN_ERROR = "Email or password is wrong, or the account is locked or not active yet."


def _setting(settings: dict, key: str, default: float) -> float:
    try:
        return float(settings.get(key, default))
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------- sign-in

class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


@router.post("/auth/login")
def login(body: LoginIn, request: Request, repo: Repo = Depends(get_repo)) -> dict:
    email = body.email.strip().lower()
    settings = repo.settings()
    max_failed = int(_setting(settings, "login_max_failed", 5))
    lock_minutes = int(_setting(settings, "login_lock_minutes", 15))
    hours = _setting(settings, "session_hours", 8)
    client = request.client.host if request.client else None
    user = repo.user_by_email(email)

    if user is None:
        password_ok(body.password, None)  # same work as a real check: replies take the same time
        repo.audit("user", "unknown", "login.failed", "denied", "user", None, new={"reason": "unknown_user", "ip": client})
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, GENERIC_LOGIN_ERROR)

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if user["locked_until"] and user["locked_until"] > now:
        repo.audit("user", user["user_id"], "login.locked", "denied", "user", user["user_id"], new={"ip": client})
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, GENERIC_LOGIN_ERROR)

    if not user["is_active"] or not password_ok(body.password, user["password_hash"]):
        state = repo.record_failed_login(user["user_id"], max_failed, lock_minutes)
        locked = bool(state.get("locked_until")) and state["failed_attempts"] >= max_failed
        repo.audit("user", user["user_id"], "login.failed", "denied", "user", user["user_id"],
                   new={"reason": "inactive" if not user["is_active"] else "bad_password",
                        "attempts": state.get("failed_attempts"), "locked": locked, "ip": client})
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, GENERIC_LOGIN_ERROR)

    repo.record_login_ok(user["user_id"])
    repo.audit("user", user["user_id"], "login.ok", "ok", "user", user["user_id"], new={"ip": client})
    token, exp = issue_token(user, hours)
    me = CurrentUser(user["user_id"], user["email"], user["full_name"], user["role"], user["outlet_id"])
    return {"token": token, "expires_at": exp, "user": me.public()}


@router.get("/auth/me")
def me(user: CurrentUser = Depends(current_user)) -> dict:
    return user.public()


@router.post("/auth/logout")
def logout(user: CurrentUser = Depends(current_user), repo: Repo = Depends(get_repo)) -> dict:
    repo.audit("user", user.user_id, "logout", "ok", "user", user.user_id)
    return {"ok": True}


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


@router.post("/auth/password")
def change_password(body: PasswordChangeIn, user: CurrentUser = Depends(current_user),
                    repo: Repo = Depends(get_repo)) -> dict:
    row = repo.user_by_id(user.user_id)
    if not password_ok(body.current_password, row["password_hash"]):
        repo.audit("user", user.user_id, "password.change", "denied", "user", user.user_id)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The current password is wrong.")
    problem = password_problem(body.new_password)
    if problem:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, problem)
    repo.set_password(user.user_id, hash_password(body.new_password))
    repo.audit("user", user.user_id, "password.change", "ok", "user", user.user_id)
    return {"ok": True}


# ---------------------------------------------------------------- reference data

@router.get("/outlets")
def outlets(user: CurrentUser = Depends(current_user), repo: Repo = Depends(get_repo)) -> list[dict]:
    rows = repo.outlets()
    return [r for r in rows if user.role != "staff" or r["outlet_id"] == user.outlet_id]


# ---------------------------------------------------------------- users (admin)

def _user_out(u: dict) -> dict:
    return {"user_id": u["user_id"], "email": u["email"], "full_name": u["full_name"], "role": u["role"],
            "outlet_id": u["outlet_id"], "is_active": bool(u["is_active"]), "has_password": bool(u.get("has_password")),
            "failed_attempts": u["failed_attempts"], "locked_until": iso(u["locked_until"]),
            "last_login_at": iso(u["last_login_at"])}


@router.get("/admin/users")
def list_users(user: CurrentUser = Depends(require("admin")), repo: Repo = Depends(get_repo)) -> list[dict]:
    return [_user_out(u) for u in repo.list_users()]


class SetPasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


def _target(repo: Repo, user_id: int) -> dict:
    target = repo.user_by_id(user_id)
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such user.")
    return target


@router.post("/admin/users/{user_id}/password")
def admin_set_password(user_id: int, body: SetPasswordIn, admin: CurrentUser = Depends(require("admin")),
                       repo: Repo = Depends(get_repo)) -> dict:
    _target(repo, user_id)
    problem = password_problem(body.password)
    if problem:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, problem)
    repo.set_password(user_id, hash_password(body.password))
    repo.audit("user", admin.user_id, "user.password_set", "ok", "user", user_id)
    return {"ok": True}


class ActiveIn(BaseModel):
    active: bool


@router.post("/admin/users/{user_id}/active")
def admin_set_active(user_id: int, body: ActiveIn, admin: CurrentUser = Depends(require("admin")),
                     repo: Repo = Depends(get_repo)) -> dict:
    target = _target(repo, user_id)
    if user_id == admin.user_id and not body.active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot deactivate your own account.")
    if body.active and not target["password_hash"]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Set a password first; that also activates the account.")
    repo.set_active(user_id, body.active)
    repo.audit("user", admin.user_id, "user.activated" if body.active else "user.deactivated", "ok", "user", user_id)
    return {"ok": True}


@router.post("/admin/users/{user_id}/unlock")
def admin_unlock(user_id: int, admin: CurrentUser = Depends(require("admin")), repo: Repo = Depends(get_repo)) -> dict:
    _target(repo, user_id)
    repo.unlock(user_id)
    repo.audit("user", admin.user_id, "user.unlocked", "ok", "user", user_id)
    return {"ok": True}


# ---------------------------------------------------------------- uploads (Phase 5)

@router.post("/uploads/files")
async def upload_files(files: list[UploadFile] = File(...), upload_code: str | None = Form(default=None),
                       outlet_id: str | None = Form(default=None),
                       user: CurrentUser = Depends(require("staff", "admin")),
                       repo: Repo = Depends(get_repo), store=Depends(get_store)) -> dict:
    if user.role == "staff":
        if outlet_id and outlet_id != user.outlet_id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Staff upload only for their own outlet.")
        outlet_id = user.outlet_id
    elif not outlet_id or outlet_id not in {o["outlet_id"] for o in repo.outlets()}:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose the outlet these documents belong to.")
    if not files:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No files received.")
    if len(files) > MAX_FILES_PER_REQUEST:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE,
                            f"Send at most {MAX_FILES_PER_REQUEST} files per request.")
    if upload_code and not intake.valid_upload_code(upload_code):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid upload code.")
    upload_code = upload_code or intake.new_upload_code()

    settings = repo.settings()
    limit = int(float(settings.get("max_file_mb", 10))) * 1024 * 1024
    incoming = []
    for f in files:
        data = await f.read(limit + 1)  # never read more than one byte past the limit into memory
        if len(data) > limit:
            data = data[: limit + 1]  # the gate rejects it as too large
        incoming.append(intake.Incoming(f.filename or "unnamed", data))
    try:
        results = intake.process_batch(repo, store, user, outlet_id, upload_code, incoming, settings)
    except intake.UploadNotYours:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This upload belongs to someone else.") from None
    counts: dict[str, int] = {}
    for r in results:
        counts[r["result"]] = counts.get(r["result"], 0) + 1
    repo.audit("user", user.user_id, "upload.batch", "ok", "upload", upload_code, new={"outlet_id": outlet_id, **counts})
    return {"upload_code": upload_code, "outlet_id": outlet_id, "results": results}


def _file_out(r: dict) -> dict:
    return {"file_code": r["file_code"], "upload_code": r["upload_code"], "outlet_id": r["outlet_id"],
            "original_name": r["original_name"], "size_bytes": r["size_bytes"], "gate_status": r["gate_status"],
            "reject_reason": r["reject_reason"], "processing_status": r["processing_status"],
            "page_count": r["page_count"], "converted_from": r["converted_from"], "created_at": iso(r["created_at"])}


@router.get("/uploads/files")
def recent_files(limit: int = 100, outlet_id: str | None = None, user: CurrentUser = Depends(current_user),
                 repo: Repo = Depends(get_repo)) -> list[dict]:
    if user.role == "staff":
        outlet_id = user.outlet_id
    return [_file_out(r) for r in repo.recent_files(outlet_id, max(1, min(limit, 500)))]
