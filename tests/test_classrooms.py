def test_registered_classroom_round_trip(api_client):
    from pydantic import SecretStr
    c, _, app, _ = api_client
    invite = "fixture-classroom-test"
    app.state.settings.teacher_invite_code = SecretStr(invite)
    base = "/api/v1"
    def post(path, body):
        return c.post(base+path,json=body)
    def register(name,role):
        res=post("/account/register",dict(username=name,password="example-password",display_name=name,role=role,
            invite_code=invite if role=="teacher" else ""))
        assert res.status_code==201,res.text
        return res.json()["id"]
    def login(name):
        assert post("/account/login",dict(username=name,password="example-password")).status_code==200
    assert c.get(base+"/identity",headers={"X-Demo-User":"teacher-1"}).status_code==401
    register("class-teacher","teacher")
    room=post("/classes",{"title":"论证课"}).json()
    path="/classes/"+room["id"]
    task=post(path+"/tasks",{"title":"分析材料","instructions":"说明事实争点"}).json()
    task_path=path+"/tasks/"+task["id"]
    sid=register("class-student","student")
    assert c.get(base+path).status_code==404
    assert post("/classes",{"title":"test"}).status_code==403
    assert post("/classes/join",{"code":room["code"]}).status_code==200
    assert post("/classes/join",{"code":room["code"]}).status_code==200
    assert c.get(base+"/classes").json()[0]["pending"]==1
    assert post(task_path+"/submit",{"answer":"本案的证据缺口"}).status_code==201
    assert post(task_path+"/submit",{"answer":"重复"}).status_code==409
    assert post(task_path+"/review/"+sid,{"feedback":"通过"}).status_code==403
    register("other-student","student")
    post("/classes/join",{"code":room["code"]})
    assert c.get(base+path).json()["submissions"]==[]
    register("other-teacher","teacher")
    assert post(task_path+"/review/"+sid,{"feedback":"通过"}).status_code==404
    login("class-teacher")
    assert c.get(base+"/classes").json()[0]["pending"]==1
    assert len(c.get(base+path).json()["members"])==2
    assert post(task_path+"/review/"+sid,{"feedback":"请补充证据来源"}).status_code==200
    login("class-student")
    assert c.get(base+path).json()["submissions"][0]["feedback"]=="请补充证据来源"
    token=c.cookies.get("law_session")
    assert post("/account/logout",{}).status_code==200
    assert c.get(base+"/identity",headers={"Cookie":"law_session="+token}).status_code==401
    assert post("/account/login",dict(username="class-teacher",password="invalid-password")).status_code==401
    assert post("/account/register",dict(username="CLASS-TEACHER",password="other-password",display_name="重复",role="teacher",invite_code=invite)).status_code==409
