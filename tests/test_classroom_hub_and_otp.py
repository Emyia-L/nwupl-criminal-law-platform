from io import BytesIO
from pydantic import SecretStr


def test_otp_auth_and_classroom_hub_full_lifecycle(api_client):
    from apps.api.app.doc_tools import build_pptx_bytes
    c, _, app, _ = api_client
    invite_secret = 'nwupl-teacher-2026'
    app.state.settings.teacher_invite_code = SecretStr(invite_secret)
    # Disable external LLM call in unit test so deterministic fallback PPT deck runs fast
    app.state.settings.llm_api_key = None
    app.state.settings.assistant_api_key = None

    base = '/api/v1'

    # 1. Dual Phone + Email OTP Registration for Teacher
    otp_t = c.post(base + '/account/send-code', json={'target': '13800138001', 'purpose': 'register'})
    assert otp_t.status_code == 200, otp_t.text
    t_code = otp_t.json()['demo_code']

    reg_t = c.post(
        base + '/account/register',
        json={
            'display_name': '王教授',
            'phone': '13800138001',
            'email': 'prof.wang@nwupl.edu.cn',
            'otp_target': '13800138001',
            'otp_code': t_code,
            'password': 'teacher-password-1',
            'role': 'teacher',
            'invite_code': invite_secret,
        },
    )
    assert reg_t.status_code == 201, reg_t.text
    teacher_id = reg_t.json()['id']

    profile_t = c.get(base + '/account/profile')
    assert profile_t.status_code == 200
    assert profile_t.json()['phone'] == '13800138001'
    assert profile_t.json()['email'] == 'prof.wang@nwupl.edu.cn'

    # 2. Dual Phone + Email OTP Registration for Student (verified via Email)
    c.post(base + '/account/logout', json={})
    otp_s = c.post(base + '/account/send-code', json={'target': 'student.li@nwupl.edu.cn', 'purpose': 'register'})
    assert otp_s.status_code == 200
    s_code = otp_s.json()['demo_code']

    reg_s = c.post(
        base + '/account/register',
        json={
            'display_name': '李同学',
            'phone': '13900139002',
            'email': 'student.li@nwupl.edu.cn',
            'otp_target': 'student.li@nwupl.edu.cn',
            'otp_code': s_code,
            'password': 'student-password-1',
            'role': 'student',
        },
    )
    assert reg_s.status_code == 201, reg_s.text
    student_id = reg_s.json()['id']

    # 3. Test OTP Password Change & OTP Login for Student
    c.post(base + '/account/logout', json={})
    rst_otp = c.post(base + '/account/send-code', json={'target': '13900139002', 'purpose': 'reset_password'}).json()
    rst_res = c.post(
        base + '/account/change-password-code',
        json={'target': '13900139002', 'code': rst_otp['demo_code'], 'new_password': 'student-password-2'},
    )
    assert rst_res.status_code == 200

    # Password login using bound email
    assert c.post(base + '/account/login', json={'username': 'student.li@nwupl.edu.cn', 'password': 'student-password-2'}).status_code == 200

    # Switch to Teacher via OTP Login
    c.post(base + '/account/logout', json={})
    login_otp = c.post(base + '/account/send-code', json={'target': 'prof.wang@nwupl.edu.cn', 'purpose': 'login'}).json()
    assert c.post(base + '/account/login-code', json={'target': 'prof.wang@nwupl.edu.cn', 'code': login_otp['demo_code']}).status_code == 200

    # 4. Teacher Creates & Updates Class, Searches Student, Sends Invitation
    cls_res = c.post(
        base + '/classroom-hub/classes',
        json={'title': '2026刑法分论一班', 'established_on': '2026-09-01', 'description': '西法大刑法分论研讨班'},
    )
    assert cls_res.status_code == 201, cls_res.text
    cid = cls_res.json()['id']

    upd_res = c.put(
        f'{base}/classroom-hub/classes/{cid}',
        json={'title': '2026刑法分论实验班', 'established_on': '2026-09-02', 'description': '强化模拟法庭与典案精读'},
    )
    assert upd_res.status_code == 200
    assert upd_res.json()['title'] == '2026刑法分论实验班'

    cands = c.get(f'{base}/classroom-hub/classes/{cid}/student-candidates?q=13900139002')
    assert cands.status_code == 200
    assert any(st['id'] == student_id for st in cands.json())

    inv_res = c.post(
        f'{base}/classroom-hub/classes/{cid}/invites',
        json={'student_ids': [student_id], 'note': '请加入本学期实验班'},
    )
    assert inv_res.status_code == 201
    assert inv_res.json()['invited_count'] == 1

    # 5. Teacher Uploads PPTX Courseware & Generates AI PPT + Adopts into Task Pack
    sample_pptx = build_pptx_bytes({
        'title': '抢劫罪课堂讲义',
        'slides': [{'index': 1, 'title': '抢劫罪核心构成', 'bullets': ['暴力胁迫方法', '当场劫取财物'], 'task_prompt': '区分抢劫与敲诈'}],
    })
    up_res = c.post(
        f'{base}/classroom-hub/classes/{cid}/resources/upload',
        files={'file': ('robbery_lecture.pptx', BytesIO(sample_pptx), 'application/vnd.openxmlformats-officedocument.presentationml.presentation')},
        data={'title': '抢劫罪专题PPT', 'description': '课堂精讲幻灯'},
    )
    assert up_res.status_code == 201, up_res.text
    rid = up_res.json()['id']
    assert up_res.json()['preview_payload']['slide_count'] == 1

    ai_ppt = c.post(
        base + '/classroom-hub/ai-ppts/generate',
        json={'chapter_id': 'chapter.6', 'topic_label': '抢劫罪与敲诈勒索罪界分', 'legal_materials': ['最高法抢劫罪司法解释']},
    )
    assert ai_ppt.status_code == 201, ai_ppt.text
    ppt_id = ai_ppt.json()['id']
    assert ai_ppt.json()['slide_count'] == 8

    dl = c.get(f'{base}/classroom-hub/ai-ppts/{ppt_id}/download')
    assert dl.status_code == 200 and len(dl.content) > 2000

    adopt_res = c.post(
        f'{base}/classroom-hub/ai-ppts/{ppt_id}/adopt',
        json={'class_id': cid, 'mode': 'add_to_task_pack', 'task_pack_title': '抢劫罪综合任务包'},
    )
    assert adopt_res.status_code == 201
    pack_id = adopt_res.json()['task_pack_id']
    assert pack_id

    # 6. Student Accepts Invitation, Views PPT In-App, Completes Task Pack -> Triggers Automatic Feedback to Teacher
    c.post(base + '/account/login', json={'username': '13900139002', 'password': 'student-password-2'})
    my_invs = c.get(base + '/classroom-hub/my-invites').json()
    assert len(my_invs) == 1
    assert c.post(f"{base}/classroom-hub/my-invites/{my_invs[0]['id']}/respond", json={'accept': True}).status_code == 200

    # Student views uploaded PPT resource detail
    res_detail = c.get(f'{base}/classroom-hub/classes/{cid}/resources/{rid}')
    assert res_detail.status_code == 200
    assert res_detail.json()['preview_payload']['slides'][0]['title'] == '抢劫罪核心构成'

    # Student sends & edits sub-chat message
    sent_msg = c.post(
        f'{base}/classroom-hub/classes/{cid}/messages',
        json={'recipient_ids': [], 'content': '王老师好，我已入班开始阅读课件！'},
    )
    assert sent_msg.status_code == 201
    mid = sent_msg.json()['message_ids'][0]
    assert c.put(f'{base}/classroom-hub/classes/{cid}/messages/{mid}', json={'content': '王老师好，我已开始完成任务包！'}).status_code == 200

    # Student completes all items in the Task Pack
    packs = c.get(f'{base}/classroom-hub/classes/{cid}/task-packs').json()
    target_pack = next(p for p in packs if p['id'] == pack_id)
    last_prog = None
    for it in target_pack['items']:
        pr = c.post(
            f'{base}/classroom-hub/classes/{cid}/task-packs/{pack_id}/progress',
            json={'item_id': it['id'], 'completed': True},
        )
        assert pr.status_code == 200
        last_prog = pr.json()
    assert last_prog is not None
    assert last_prog['completed_all'] is True
    assert last_prog['auto_feedback_triggered'] is True

    # 7. Teacher Checks Task Stats & Private Auto-Feedback Receipt, Then Cleans Up Class
    c.post(base + '/account/login', json={'username': '13800138001', 'password': 'teacher-password-1'})
    t_msgs = c.get(f'{base}/classroom-hub/classes/{cid}/messages').json()
    feedback_msgs = [m for m in t_msgs if m['msg_type'] == 'task_feedback' and m['recipient_id'] == teacher_id]
    assert len(feedback_msgs) == 1
    assert '100%' in feedback_msgs[0]['content']

    stats = c.get(f'{base}/classroom-hub/classes/{cid}/task-stats').json()
    st_pack = next(p for p in stats['packs'] if p['pack_id'] == pack_id)
    assert st_pack['completion_rate'] == 100
    assert st_pack['completed_students'] == 1

    # Delete AI PPT & Delete Class
    assert c.delete(f'{base}/classroom-hub/ai-ppts/{ppt_id}').status_code == 200
    assert c.delete(f'{base}/classroom-hub/classes/{cid}').status_code == 200
