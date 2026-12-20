"""Password + Phone/Email OTP verification-code authentication, binding, and browser sessions."""
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Request, Response, Security
from fastapi.security import APIKeyCookie
from pydantic import BaseModel, Field
from sqlalchemy import delete, insert, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from starlette.concurrency import run_in_threadpool

from .errors import ApiFailure
from .storage.hub_schema import account_contacts, account_otp_codes
from .storage.models import User, account_recovery, credentials, login_sessions

router = APIRouter(prefix="/api/v1/account", tags=["accounts"])
COOKIE = "law_session"

PHONE_RE = re.compile(r"^1[3-9]\d{9}$")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalize_target(raw: str) -> tuple[str, Literal["phone", "email"]]:
    val = raw.strip().lower()
    if PHONE_RE.match(val):
        return val, "phone"
    if EMAIL_RE.match(val) and len(val) <= 120:
        return val, "email"
    raise ApiFailure("VALIDATION_ERROR", 422, "请输入有效的 11 位手机号码或电子邮箱地址。")


cookie_auth = APIKeyCookie(name=COOKIE, scheme_name="AccountSession", auto_error=False)


async def session_identity(request: Request, token: Annotated[str | None, Security(cookie_auth)]):
    if token and len(token) <= 128:
        async with request.app.state.database.transaction() as db:
            uid = await db.scalar(
                select(login_sessions.c.user_id)
                .join(User, User.id == login_sessions.c.user_id)
                .where(
                    login_sessions.c.digest == digest(token),
                    login_sessions.c.expires_at > datetime.now(timezone.utc),
                    User.active,
                )
            )
            if uid:
                return uid
    raise ApiFailure("UNAUTHENTICATED", 401, "请先登录或注册后再使用该功能。")


class SendCodeRequest(BaseModel):
    target: str = Field(min_length=3, max_length=120)
    purpose: Literal["register", "login", "reset_password", "bind"] = "login"


class CodeLoginRequest(BaseModel):
    target: str = Field(min_length=3, max_length=120)
    code: str = Field(min_length=4, max_length=12)


class ChangePasswordCodeRequest(BaseModel):
    target: str = Field(min_length=3, max_length=120)
    code: str = Field(min_length=4, max_length=12)
    new_password: str = Field(min_length=8, max_length=128)


class BindContactRequest(BaseModel):
    phone: str = Field(default="", max_length=24)
    email: str = Field(default="", max_length=120)
    target: str = Field(min_length=3, max_length=120)
    code: str = Field(min_length=4, max_length=12)


class Login(BaseModel):
    username: str = Field(min_length=3, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class Register(BaseModel):
    username: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=24)
    email: str = Field(default="", max_length=120)
    otp_target: str = Field(default="", max_length=120)
    otp_code: str = Field(default="", max_length=12)
    password: str = Field(min_length=8, max_length=128)
    auto_login: bool = True
    invite_code: str = Field(default="", max_length=128)
    display_name: str = Field(min_length=1, max_length=80, pattern=r"\S")
    role: Literal["student", "teacher"]


def derive(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024
    ).hex()


async def sign_in(db, request, response, uid):
    token = secrets.token_urlsafe(32)
    if old := request.cookies.get(COOKIE):
        await db.execute(delete(login_sessions).where(login_sessions.c.digest == digest(old)))
    await db.execute(
        insert(login_sessions).values(
            digest=digest(token), user_id=uid, expires_at=datetime.now(timezone.utc) + timedelta(days=7)
        )
    )
    response.set_cookie(
        COOKIE, token, httponly=True, samesite="strict", secure=request.url.scheme == "https", max_age=604800
    )
    return {"id": uid}


async def _find_user_by_identifier(db, identifier: str) -> str | None:
    ident = identifier.strip().lower()
    if not ident:
        return None
    uid = await db.scalar(
        select(account_contacts.c.user_id)
        .join(User, User.id == account_contacts.c.user_id)
        .where(
            or_(account_contacts.c.phone == ident, account_contacts.c.email == ident),
            User.active,
        )
    )
    if uid:
        return uid
    return await db.scalar(
        select(credentials.c.user_id)
        .join(User, User.id == credentials.c.user_id)
        .where(credentials.c.username == ident, User.active)
    )


async def _verify_and_consume_otp(db, target: str, purpose: str, code: str) -> None:
    clean_target, _kind = normalize_target(target)
    row = (
        await db.execute(
            select(account_otp_codes)
            .where(account_otp_codes.c.target == clean_target, account_otp_codes.c.purpose == purpose)
            .with_for_update()
        )
    ).mappings().first()
    now = datetime.now(timezone.utc)
    if not row or row["expires_at"] <= now:
        raise ApiFailure("UNAUTHENTICATED", 401, "验证码不存在或已过期，请重新获取。")
    if row["attempts"] >= 5:
        await db.execute(
            delete(account_otp_codes).where(
                account_otp_codes.c.target == clean_target, account_otp_codes.c.purpose == purpose
            )
        )
        raise ApiFailure("UNAUTHENTICATED", 401, "验证码尝试次数过多，请重新获取。")
    if not hmac.compare_digest(row["code_digest"], digest(code.strip())):
        await db.execute(
            account_otp_codes.update()
            .where(account_otp_codes.c.target == clean_target, account_otp_codes.c.purpose == purpose)
            .values(attempts=row["attempts"] + 1)
        )
        raise ApiFailure("UNAUTHENTICATED", 401, "验证码不正确，请核对后重试。")
    await db.execute(
        delete(account_otp_codes).where(
            account_otp_codes.c.target == clean_target, account_otp_codes.c.purpose == purpose
        )
    )


@router.post("/send-code")
async def send_verification_code(body: SendCodeRequest, request: Request):
    clean_target, kind = normalize_target(body.target)
    async with request.app.state.database.transaction() as db:
        existing_uid = await _find_user_by_identifier(db, clean_target)
        if body.purpose in ("login", "reset_password") and not existing_uid:
            raise ApiFailure("NOT_FOUND", 404, "该手机号或邮箱尚未注册绑定账号。")
        if body.purpose == "register" and existing_uid:
            raise ApiFailure("VERSION_CONFLICT", 409, "该手机号或邮箱已绑定其他账号，请直接登录。")

        code = f"{secrets.randbelow(900000) + 100000}"
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
        await db.execute(
            pg_insert(account_otp_codes)
            .values(
                target=clean_target,
                purpose=body.purpose,
                code_digest=digest(code),
                attempts=0,
                expires_at=expires_at,
            )
            .on_conflict_do_update(
                index_elements=["target", "purpose"],
                set_={"code_digest": digest(code), "attempts": 0, "expires_at": expires_at},
            )
        )

    channel_name = "手机短信" if kind == "phone" else "电子邮箱"
    return {
        "ok": True,
        "target": clean_target,
        "channel": kind,
        "expires_in": 600,
        "delivery": "teaching_sandbox",
        "demo_code": code,
        "message": f"验证码已发送至{channel_name}（教学环境直显验证码：{code}，10 分钟内有效）。",
    }


@router.post("/register", status_code=201)
async def register(body: Register, request: Request, response: Response):
    configured = request.app.state.settings.teacher_invite_code
    if body.role == "teacher" and (
        not configured or not hmac.compare_digest(digest(body.invite_code), digest(configured.get_secret_value()))
    ):
        raise ApiFailure("FORBIDDEN", 403, "教师邀请码无效。")

    phone_clean = body.phone.strip()
    email_clean = body.email.strip().lower()
    has_dual_binding = bool(phone_clean or email_clean or body.otp_code)

    if has_dual_binding:
        if not phone_clean or not email_clean:
            raise ApiFailure("VALIDATION_ERROR", 422, "注册时请同时绑定手机号码与电子邮箱。")
        phone_val, p_kind = normalize_target(phone_clean)
        email_val, e_kind = normalize_target(email_clean)
        if p_kind != "phone" or e_kind != "email":
            raise ApiFailure("VALIDATION_ERROR", 422, "请填写正确的 11 位手机号码与电子邮箱格式。")
        if not body.otp_code.strip():
            raise ApiFailure("VALIDATION_ERROR", 422, "请先获取并填写手机或邮箱验证码。")
        otp_target = body.otp_target.strip().lower() or phone_val
        if otp_target not in (phone_val, email_val):
            raise ApiFailure("VALIDATION_ERROR", 422, "验证码接收号码须与所填手机号或邮箱一致。")
        primary_username = phone_val
    else:
        # Backwards compatibility for legacy CLI / test suite registration
        if not re.match(r"^([\w.-]+|[\w.+-]+@[\w-]+(\.[\w-]+)+)$", body.username.strip()):
            raise ApiFailure("VALIDATION_ERROR", 422, "用户名格式无效。")
        primary_username = body.username.strip().lower()
        phone_val = primary_username if PHONE_RE.match(primary_username) else None
        email_val = primary_username if EMAIL_RE.match(primary_username) else None
        otp_target = ""

    uid = uuid4().hex
    salt = secrets.token_hex(16)
    hashed = await run_in_threadpool(derive, body.password, salt)

    async with request.app.state.database.transaction() as db:
        if has_dual_binding:
            await _verify_and_consume_otp(db, otp_target, "register", body.otp_code)
            conflict = await db.scalar(
                select(account_contacts.c.user_id).where(
                    or_(account_contacts.c.phone == phone_val, account_contacts.c.email == email_val)
                )
            )
            if conflict:
                raise ApiFailure("VERSION_CONFLICT", 409, "该手机号或邮箱已被注册，请直接登录。")

        db.add(User(id=uid, display_name=body.display_name.strip(), role=body.role))
        await db.flush()
        inserted = await db.scalar(
            pg_insert(credentials)
            .values(user_id=uid, username=primary_username[:64], password_hash=salt + "." + hashed)
            .on_conflict_do_nothing()
            .returning(credentials.c.user_id)
        )
        if not inserted:
            raise ApiFailure("VERSION_CONFLICT", 409, "该账号已注册。")

        if phone_val or email_val:
            await db.execute(
                pg_insert(account_contacts)
                .values(user_id=uid, phone=phone_val, email=email_val)
                .on_conflict_do_update(
                    index_elements=["user_id"],
                    set_={"phone": phone_val, "email": email_val},
                )
            )

        recovery_code = await replace_recovery(db, uid)
        result = await sign_in(db, request, response, uid) if body.auto_login else {"id": uid}
        return {**result, "recovery_code": recovery_code}


@router.post("/login")
async def login(body: Login, request: Request, response: Response):
    ident = body.username.strip().lower()
    async with request.app.state.database.transaction() as db:
        uid = await _find_user_by_identifier(db, ident)
        row = None
        if uid:
            row = (
                await db.execute(
                    select(credentials)
                    .join(User, User.id == credentials.c.user_id)
                    .where(credentials.c.user_id == uid, User.active)
                    .with_for_update(of=credentials)
                )
            ).first()
        salt, saved = row.password_hash.split(".") if row else ("00" * 16, "")
        candidate = await run_in_threadpool(derive, body.password, salt)
        if not row or not hmac.compare_digest(candidate, saved):
            raise ApiFailure("UNAUTHENTICATED", 401, "账号或密码错误。")
        return await sign_in(db, request, response, row.user_id)


@router.post("/login-code")
async def login_with_code(body: CodeLoginRequest, request: Request, response: Response):
    clean_target, _kind = normalize_target(body.target)
    async with request.app.state.database.transaction() as db:
        await _verify_and_consume_otp(db, clean_target, "login", body.code)
        uid = await _find_user_by_identifier(db, clean_target)
        if not uid:
            raise ApiFailure("NOT_FOUND", 404, "未找到绑定该手机号或邮箱的账号。")
        return await sign_in(db, request, response, uid)


@router.post("/change-password-code")
async def change_password_with_code(body: ChangePasswordCodeRequest, request: Request):
    clean_target, _kind = normalize_target(body.target)
    async with request.app.state.database.transaction() as db:
        await _verify_and_consume_otp(db, clean_target, "reset_password", body.code)
        uid = await _find_user_by_identifier(db, clean_target)
        if not uid:
            raise ApiFailure("NOT_FOUND", 404, "未找到绑定该手机号或邮箱的账号。")
        salt = secrets.token_hex(16)
        hashed = await run_in_threadpool(derive, body.new_password, salt)
        existing_cred = await db.scalar(select(credentials.c.user_id).where(credentials.c.user_id == uid))
        if existing_cred:
            await db.execute(
                credentials.update().where(credentials.c.user_id == uid).values(password_hash=salt + "." + hashed)
            )
        else:
            await db.execute(
                insert(credentials).values(
                    user_id=uid, username=clean_target[:64], password_hash=salt + "." + hashed
                )
            )
        await db.execute(delete(login_sessions).where(login_sessions.c.user_id == uid))
        return {"ok": True, "recovery_code": await replace_recovery(db, uid)}


@router.get("/profile")
async def get_profile(request: Request, uid: Annotated[str, Depends(session_identity)]):
    async with request.app.state.database.transaction() as db:
        user = await db.get(User, uid)
        contact = (
            await db.execute(select(account_contacts).where(account_contacts.c.user_id == uid))
        ).mappings().first()
        cred = (
            await db.execute(select(credentials.c.username).where(credentials.c.user_id == uid))
        ).mappings().first()
        return {
            "id": uid,
            "display_name": user.display_name if user else uid,
            "role": user.role if user else "student",
            "username": cred["username"] if cred else "",
            "phone": contact["phone"] if contact else None,
            "email": contact["email"] if contact else None,
        }


@router.post("/bind-contact")
async def bind_contact(body: BindContactRequest, request: Request, uid: Annotated[str, Depends(session_identity)]):
    phone_val = normalize_target(body.phone)[0] if body.phone.strip() else None
    email_val = normalize_target(body.email)[0] if body.email.strip() else None
    if not phone_val and not email_val:
        raise ApiFailure("VALIDATION_ERROR", 422, "请至少填写要绑定的手机号或邮箱。")
    async with request.app.state.database.transaction() as db:
        await _verify_and_consume_otp(db, body.target, "bind", body.code)
        current = (
            await db.execute(select(account_contacts).where(account_contacts.c.user_id == uid))
        ).mappings().first()
        new_phone = phone_val or (current["phone"] if current else None)
        new_email = email_val or (current["email"] if current else None)
        await db.execute(
            pg_insert(account_contacts)
            .values(user_id=uid, phone=new_phone, email=new_email)
            .on_conflict_do_update(index_elements=["user_id"], set_={"phone": new_phone, "email": new_email})
        )
        return {"ok": True, "phone": new_phone, "email": new_email}


@router.post("/logout")
async def logout(request: Request, response: Response):
    async with request.app.state.database.transaction() as db:
        await db.execute(
            delete(login_sessions).where(login_sessions.c.digest == digest(request.cookies.get(COOKIE, "")))
        )
    response.delete_cookie(COOKIE)
    return {"ok": True}


async def replace_recovery(db, uid):
    code = secrets.token_urlsafe(24)
    await db.execute(
        pg_insert(account_recovery)
        .values(user_id=uid, digest=digest(code))
        .on_conflict_do_update(index_elements=["user_id"], set_={"digest": digest(code)})
    )
    return code


@router.post("/recovery-code")
async def issue_recovery(request: Request, uid: Annotated[str, Depends(session_identity)], body: Login):
    async with request.app.state.database.transaction() as db:
        row = (
            await db.execute(
                select(credentials)
                .where(credentials.c.user_id == uid, credentials.c.username == body.username.lower())
                .with_for_update()
            )
        ).first()
        if not row:
            raise ApiFailure("UNAUTHENTICATED", 401, "账号或密码错误。")
        salt, stored = row.password_hash.split(".")
        if not hmac.compare_digest(await run_in_threadpool(derive, body.password, salt), stored):
            raise ApiFailure("UNAUTHENTICATED", 401, "账号或密码错误。")
        return {"recovery_code": await replace_recovery(db, uid)}


class Reset(Login):
    recovery_code: str = Field(min_length=1, max_length=128)


@router.post("/reset-password")
async def reset_password(body: Reset, request: Request):
    async with request.app.state.database.transaction() as db:
        uid = await db.scalar(
            select(credentials.c.user_id)
            .join(User, User.id == credentials.c.user_id)
            .where(credentials.c.username == body.username.lower(), User.active)
            .with_for_update(of=credentials)
        )
        used = await db.scalar(
            delete(account_recovery)
            .where(account_recovery.c.user_id == uid, account_recovery.c.digest == digest(body.recovery_code))
            .returning(account_recovery.c.user_id)
        )
        if not used:
            raise ApiFailure("UNAUTHENTICATED", 401, "账号或恢复码错误。")
        salt = secrets.token_hex(16)
        hashed = await run_in_threadpool(derive, body.password, salt)
        await db.execute(
            credentials.update().where(credentials.c.user_id == uid).values(password_hash=salt + "." + hashed)
        )
        await db.execute(delete(login_sessions).where(login_sessions.c.user_id == uid))
        return {"recovery_code": await replace_recovery(db, uid)}
