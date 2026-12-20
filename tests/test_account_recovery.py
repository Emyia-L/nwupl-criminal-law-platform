def test_recovery_revokes_sessions_and_rotates_code(api_client):
    c, *_ = api_client
    path = "/api/v1/account/"
    data = {"username":"learner@example.test","password":"previous-pass"}
    res = c.post(path+"register",json={**data,"role":"student","display_name":"学习者","auto_login":False})
    assert res.status_code == 201 and not c.cookies
    original = res.json()["recovery_code"]
    assert c.post(path+"login",json=data).status_code == 200
    issued = c.post(path+"recovery-code",json=data).json()["recovery_code"]
    reset = {"username":data["username"],"password":"updated-pass","recovery_code":original}
    assert c.post(path+"reset-password",json=reset).status_code == 401
    reset["recovery_code"] = issued
    assert c.post(path+"reset-password",json=reset).json()["recovery_code"] != issued
    assert c.get("/api/v1/identity").status_code == 401
    assert c.post(path+"reset-password",json=reset).status_code == 401
    assert c.post(path+"login",json=data).status_code == 401
    assert c.post(path+"login",json={**data,"password":reset["password"]}).status_code == 200
