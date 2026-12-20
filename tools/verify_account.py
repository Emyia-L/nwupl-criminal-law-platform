"""Issue a real local account session for an explicit verification run."""
import secrets
import httpx
from apps.api.app.settings import Settings

def verification_headers(role):
    address = f"http://127.0.0.1:{Settings().api_port}/api/v1/account/register"
    with httpx.Client(trust_env=False) as client:
        response = client.post(address, json={
            "username": "verify-"+secrets.token_hex(12), "password": secrets.token_urlsafe(32),
            "role": role, "display_name": "程序验证账号",
        })
        response.raise_for_status()
        return {"Cookie": "law_session="+response.cookies["law_session"]}
