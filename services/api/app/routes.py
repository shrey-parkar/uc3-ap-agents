"""ap-api routes for Phase 4 (sign-in, users, reference data) and Phase 5 (uploads)."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field

from . import intake
from .db import Repo, get_repo, iso
from .security import (CurrentUser, current_user, hash_password, issue_token, password_ok, password_problem,
                       require, signing_key, user_from_row)
from .storage import get_store

router = APIRouter()
MAX_FILES_PER_REQUEST = 20
GENERIC_LOGIN_ERROR = "The email or password is incorrect."
LOCKED_ERROR = "Too many unsuccessful attempts. Please try again in a few minutes."
DEACTIVATED_ERROR = "This account has been deactivated. Please contact your administrator."
CODE_MINUTES = 10           # a sign-in code is valid for 10 minutes
CODE_TRIES = 5              # wrong codes allowed per code
CODES_PER_HOUR = 3          # codes that can be requested per hour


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
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, LOCKED_ERROR)

    good = password_ok(body.password, user["password_hash"])
    if good and not user["is_active"]:
        # Only after the right password: the account is told it is deactivated (no forgot-password offer).
        repo.audit("user", user["user_id"], "login.failed", "denied", "user", user["user_id"],
                   new={"reason": "inactive", "ip": client})
        raise HTTPException(status.HTTP_403_FORBIDDEN, DEACTIVATED_ERROR)
    if not good:
        state = repo.record_failed_login(user["user_id"], max_failed, lock_minutes)
        locked = bool(state.get("locked_until")) and state["failed_attempts"] >= max_failed
        repo.audit("user", user["user_id"], "login.failed", "denied", "user", user["user_id"],
                   new={"reason": "bad_password", "attempts": state.get("failed_attempts"), "locked": locked, "ip": client})
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, LOCKED_ERROR if locked else GENERIC_LOGIN_ERROR)

    repo.record_login_ok(user["user_id"])
    repo.audit("user", user["user_id"], "login.ok", "ok", "user", user["user_id"], new={"ip": client})
    token, exp = issue_token(user, hours)
    return {"token": token, "expires_at": exp, "user": user_from_row(user).public()}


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
    if body.new_password == body.current_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a password different from the current one.")
    repo.set_password(user.user_id, hash_password(body.new_password))
    repo.audit("user", user.user_id, "password.change", "ok", "user", user.user_id,
               new={"first_sign_in": user.must_change_password})
    return {"ok": True, "user": {**user.public(), "must_change_password": False}}


# ---------------------------------------------------------------- forgot password (one-time code by email)

class ForgotIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class ResetIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    code: str = Field(min_length=6, max_length=6)
    new_password: str = Field(min_length=1, max_length=256)


SENT_REPLY = "If this email belongs to an active account, a 6-digit code has been sent to it."


def _code_hash(user_id: int, code: str) -> str:
    import hashlib
    import hmac

    return hmac.new(signing_key().encode(), f"{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


@router.post("/auth/forgot")
def forgot_password(body: ForgotIn, repo: Repo = Depends(get_repo)) -> dict:
    """Sends a 6-digit code (valid 10 minutes). The code is stored only as a keyed hash in the audit trail."""
    import secrets

    from uc3common.settings import get_settings

    email = body.email.strip().lower()
    user = repo.user_by_email(email)
    if user is not None and user["password_hash"] and not user["is_active"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, DEACTIVATED_ERROR)
    if user is None or not user["is_active"]:
        return {"message": SENT_REPLY}
    if len(repo.user_events(user["user_id"], ("password.reset_code",), 60)) >= CODES_PER_HOUR:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many codes requested. Please try again later.")
    code = f"{secrets.randbelow(1_000_000):06d}"
    settings = get_settings()
    try:
        from uc3common import mail, mailfmt

        html, text = mailfmt.render("Your password reset code", [
            mailfmt.para(f"Hello {user['full_name']},"),
            mailfmt.para("Use this code to set a new password. It is valid for 10 minutes."),
            mailfmt.code(code),
            mailfmt.para("If you did not ask for this, ignore this email; your password stays the same.", muted=True)])
        mail.send(settings, [email], "Your password reset code", text, html=html)
    except Exception as exc:  # noqa: BLE001 - not on the allow-list, or SMTP not set up
        repo.audit("user", user["user_id"], "password.reset_code", "error", "user", user["user_id"],
                   new={"error": type(exc).__name__})
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "The code could not be sent. Please contact your administrator.") from None
    repo.audit("user", user["user_id"], "password.reset_code", "ok", "user", user["user_id"],
               new={"hash": _code_hash(user["user_id"], code)})
    return {"message": SENT_REPLY}


@router.post("/auth/reset")
def reset_password(body: ResetIn, repo: Repo = Depends(get_repo)) -> dict:
    email = body.email.strip().lower()
    user = repo.user_by_email(email)
    wrong = HTTPException(status.HTTP_400_BAD_REQUEST, "The code is incorrect or has expired.")
    if user is None or not user["is_active"]:
        raise wrong
    events = repo.user_events(user["user_id"], ("password.reset_code", "password.reset_failed", "password.reset"),
                              CODE_MINUTES)
    latest = next((e for e in events if e["action"] == "password.reset_code" and e["new"].get("hash")), None)
    if latest is None or any(e["action"] == "password.reset" and e["event_id"] > latest["event_id"] for e in events):
        raise wrong
    tries = sum(1 for e in events if e["action"] == "password.reset_failed" and e["event_id"] > latest["event_id"])
    if tries >= CODE_TRIES:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many wrong codes. Please request a new code.")
    import hmac

    if not hmac.compare_digest(latest["new"]["hash"], _code_hash(user["user_id"], body.code.strip())):
        repo.audit("user", user["user_id"], "password.reset_failed", "denied", "user", user["user_id"])
        raise wrong
    problem = password_problem(body.new_password)
    if problem:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, problem)
    repo.set_password(user["user_id"], hash_password(body.new_password))
    repo.audit("user", user["user_id"], "password.reset", "ok", "user", user["user_id"])
    return {"ok": True}


# ---------------------------------------------------------------- reference data

@router.get("/outlets")
def outlets(user: CurrentUser = Depends(current_user), repo: Repo = Depends(get_repo)) -> list[dict]:
    rows = repo.outlets()
    return [r for r in rows if user.role != "staff" or r["outlet_id"] == user.outlet_id]


# ---------------------------------------------------------------- users (admin)

def _user_out(u: dict) -> dict:
    return {"user_id": u["user_id"], "email": u["email"], "full_name": u["full_name"], "role": u["role"],
            "outlet_id": u["outlet_id"], "outlet_name": u.get("outlet_name"), "is_active": bool(u["is_active"]),
            "has_password": bool(u.get("has_password")),
            "must_change_password": bool(u.get("has_password")) and u.get("password_changed_at") is None,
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
    repo.set_password(user_id, hash_password(body.password), by_admin=True)
    repo.audit("user", admin.user_id, "user.password_set", "ok", "user", user_id)
    return {"ok": True}


class NewUserIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=254)
    outlet_id: str = Field(min_length=3, max_length=20)
    password: str = Field(min_length=1, max_length=256)


class EditUserIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    email: str | None = Field(default=None, min_length=5, max_length=254)


def _email_ok(email: str) -> str:
    import re

    e = email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", e):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enter a valid email address.")
    return e


@router.post("/admin/users", status_code=201)
def admin_create_user(body: NewUserIn, admin: CurrentUser = Depends(require("admin")),
                      repo: Repo = Depends(get_repo)) -> dict:
    """New outlet staff only (accountants, the owner and the admin are fixed accounts). The user must set
    their own password at the first sign-in."""
    from .db import Conflict

    email = _email_ok(body.email)
    if not any(o["outlet_id"] == body.outlet_id for o in repo.outlets()):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose an existing outlet.")
    problem = password_problem(body.password)
    if problem:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, problem)
    try:
        uid = repo.create_user(email, body.full_name.strip(), "staff", body.outlet_id, hash_password(body.password))
    except Conflict:
        raise HTTPException(status.HTTP_409_CONFLICT, "A user with this email already exists.") from None
    repo.audit("user", admin.user_id, "user.created", "ok", "user", uid,
               new={"email": email, "role": "staff", "outlet_id": body.outlet_id})
    return _user_out(next(u for u in repo.list_users() if u["user_id"] == uid))


@router.put("/admin/users/{user_id}")
def admin_edit_user(user_id: int, body: EditUserIn, admin: CurrentUser = Depends(require("admin")),
                    repo: Repo = Depends(get_repo)) -> dict:
    from .db import Conflict

    target = _target(repo, user_id)
    email = _email_ok(body.email) if body.email else None
    name = body.full_name.strip() if body.full_name else None
    try:
        repo.update_user(user_id, name, email if email != target["email"] else None)
    except Conflict:
        raise HTTPException(status.HTTP_409_CONFLICT, "A user with this email already exists.") from None
    repo.audit("user", admin.user_id, "user.changed", "ok", "user", user_id,
               old={"full_name": target["full_name"], "email": target["email"]},
               new={"full_name": name or target["full_name"], "email": email or target["email"]})
    return _user_out(next(u for u in repo.list_users() if u["user_id"] == user_id))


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
            "page_count": r["page_count"], "converted_from": r["converted_from"], "created_at": iso(r["created_at"]),
            "open_items": int(r.get("open_items") or 0), "reviewed_by": r.get("reviewed_by")}


@router.get("/uploads/files")
def recent_files(limit: int = 100, outlet_id: str | None = None, user: CurrentUser = Depends(current_user),
                 repo: Repo = Depends(get_repo)) -> list[dict]:
    if user.role == "staff":
        outlet_id = user.outlet_id
    return [_file_out(r) for r in repo.recent_files(outlet_id, max(1, min(limit, 500)))]
