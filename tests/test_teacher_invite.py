def test_teacher_registration_invite(api_client):
    client, _, app, _ = api_client
    from pydantic import SecretStr
    app.state.settings.teacher_invite_code = SecretStr("test-invite-123")
    body = {"username": "invited@example.test", "password": "password-123", "display_name": "教师", "role": "teacher"}
    url = "/api/v1/account/register"
    assert client.post(url, json=body).status_code == 403
    assert client.post(url, json={**body, "invite_code":"wrong"}).status_code == 403
    assert client.post(url, json={**body, "invite_code":"test-invite-123"}).status_code == 201
    assert client.get("/api/v1/identity").json()["role"] == "teacher"
