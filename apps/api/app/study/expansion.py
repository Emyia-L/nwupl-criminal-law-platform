"""Build edition 2 and its separately reviewable content from the teaching matrix."""

import csv
from contracts.models import (
    LegalSource,
    Crime,
    TeachingCase,
    TrialPackage,
    RoleCard,
    TeacherGuide,
    VersionRef,
)
from contracts.study import CoursePack
from ..settings import ROOT
from ..storage.seed import Bundle, read, import_bundle
from .editions import import_course, OUTLINE

EXTRA = [
    ("CR01", "遗失登记表", "失主先后两次更改遗失地点。", "财物何时脱离原占有"),
    ("CR02", "预付款争议", "订单延期后商户发来两份不同的履约凭证。", "收款时的履约能力及认识"),
    ("CR05", "代收包裹", "代收人承认收件但表示已交给指定取件人。", "取件授权和签收记录"),
    ("CR06", "离职移交", "离职人员称设备已移交，接收单没有签名。", "职务权限终止时间"),
    ("CR08", "修缮估价", "同一受损展品有两份修复报价。", "损坏范围和估价基础"),
    ("CR10", "伤情鉴定时间", "诊疗记录显示冲突前已有伤情。", "既有伤情与新增损伤"),
    ("CR13", "场所出入口", "场所设有两个出口，录像只覆盖一处。", "另一出口实际能否通行"),
    ("CR15", "事后救助记录", "双方对事故后报警与送医时间的陈述不同。", "救助记录与时间线"),
    ("CR19", "职权范围", "工作证和现场任务单的部门记载不同。", "具体授权与现场行为"),
    ("CR21", "服务暂停时间", "平台通知和停服记录使用了不同时区。", "通知是否先于后续服务"),
    ("CR23", "译文与原话", "两份笔录用了不同译词，当事人要求回听原录音。", "矛盾是否源于翻译"),
]
PAIRS = [(3, 4), (2, 7), (5, 6), (9, 10), (10, 12), (15, 16), (19, 20)]
URL = "https://www.stats.gov.cn/gk/tjfg/xgfxfg/202503/t20250311_1958931.html"


def expansion(session):
    root = ROOT / "content"
    base = root / "courses"
    rows = list(csv.DictReader((base / "expansion.tsv").read_text("utf8").splitlines(), delimiter="\t"))
    statutes = read(base / "statutes.json")
    pack = read(base / "property-v1.json")
    pack.update(version=2, title="刑法分论专题教学 · 第二版")
    b = Bundle({})
    names = {
        f"CR{i:02}": (name, chapter)
        for chapter, (seq, start) in OUTLINE.items()
        for i, name in enumerate(seq.split(), start)
    }

    def add(kind, obj, id=None, scope="public", role=None):
        key = id or obj.ref.id
        data = obj.model_dump(mode="json")
        return b.add(kind, key, 1, "pending_review", scope, role, data)

    def ref(id):
        return dict(id=id, version=1)

    review = dict(status="pending_review")
    for num, article in statutes.items():
        id = "CLM" + num.replace("-", "_")
        span = dict(id=id + ".s1", source=ref(id), **article)
        src = LegalSource(
            ref=ref(id),
            title="中华人民共和国刑法 · " + article["locator"],
            kind="statute",
            url=URL,
            verified_on="2026-12-12",
            verification="pending_effect_check",
            consolidation_note="国家统计局2025年转载文本。请另核对案发时版本、司法解释及适用条件。",
            spans=[span],
            review=review,
        )
        add("source", src)
        b.spans.append(
            dict(
                id=span["id"],
                source_kind="source",
                source_id=id,
                source_version=1,
                locator=span["locator"],
                text=span["text"],
                page=None,
            )
        )
    source_map = {"CR01": "CL264.s1", "CR02": "CL266.s1"}

    def scenario(cid, crime, title, fact, gap, question, alternative, trial):
        sid = source_map[crime]
        mid = cid + ".M1"
        mat = dict(
            id=mid, title="案件记录摘录", text=fact, origin="synthetic", visibility={"scope": "public"}
        )
        case = TeachingCase(
            ref=ref(cid),
            title=title,
            origin="synthetic",
            background=fact,
            crime_ids=[crime],
            materials=[mat],
            facts=[
                dict(id=cid + ".F1", text=fact, status="explicit", material_ids=[mid]),
                dict(id=cid + ".F2", text=gap, status="missing", material_ids=[mid]),
            ],
            review=review,
        )
        record = add("case", case)
        b.link(record, "crime", "crime", VersionRef(**ref(crime)))
        b.materials.append(
            dict(
                owner_kind="case",
                owner_id=cid,
                owner_version=1,
                id=mid,
                case_kind="case",
                case_id=cid,
                case_version=1,
                access_scope="public",
                owner_role=None,
                payload=case.materials[0].model_dump(mode="json"),
            )
        )
        guide = TeacherGuide(
            case=ref(cid),
            objectives=[question],
            accepted_paths=[f"先定位“{fact}”，再审查{gap}。", alternative],
            missing_questions=[gap],
            forbidden_assumptions=["不能用题名代替事实认定。"],
            citations=[dict(span_id=sid, claim=question)],
            witness_limits="只陈述记录可见内容。",
            review=review,
        )
        add("teacher_guide", guide, cid + ".guide", "teacher_private")
        if trial:
            template = read(root / "seed/cases/C001/trial_package.json")
            for role in template["role_card_refs"]:
                rid = cid + "." + role
                template["role_card_refs"][role] = ref(rid)
                task = {
                    "judge": "请双方围绕争点分别举证。",
                    "prosecutor": "说明支持指控的证据及缺口。",
                    "defender": "检验其他解释及证据不足。",
                    "witness": "只指认公开记录；未知问题明确说不知道。",
                }[role]
                card = RoleCard(
                    case=ref(cid),
                    role=role,
                    instructions=task + " 本案核对：" + question,
                    private_materials=[],
                    may_invent_facts=False,
                )
                add("role_card", card, rid, "role_private", role)
            template.update(
                ref=ref(cid + ".trial"),
                case=ref(cid),
                public_material_ids=[mid],
                source_refs=[ref(sid.split(".")[0])],
            )
            add("trial_package", TrialPackage.model_validate(template))

    for i, row in enumerate(rows, 3):
        crime = row["crime"]
        name, chapter = names[crime]
        cid = f"C{i + 1:03}"
        pid = "KPM" + crime[2:]
        src = "CLM" + row["article"].replace("-", "_")
        sid = src + ".s1"
        source_map[crime] = sid
        article = statutes[row["article"]]["locator"]
        test, gap, alt, fact = [row[k] for k in ("test", "gap", "alternative", "fact")]
        add(
            "crime",
            Crime(
                ref=ref(crime),
                name=name,
                chapter=chapter,
                source_refs=[ref(src)],
                knowledge_ids=[pid],
                review=review,
            ),
        )
        scenario(cid, crime, row["title"], fact, gap, test, alt, i in (3, 5, 9, 15, 23))
        levels = dict(
            intro="先在材料中找出与“" + test + "”有关的陈述。",
            review="对照" + article + "分别记录规范条件、已知事实和“" + gap + "”的证据缺口。",
            advanced=alt + "。分别说明两种解释还需哪份证据支持。",
        )
        point = dict(id=pid, title=test, course_note=alt, source_ids=[sid], levels=levels)
        prompts = [
            ("choice", "本案尚待查明的关键问题是哪一项？", gap, [gap, "材料打印日期", "文件页数"]),
            ("source", "定位本课所用刑法" + article + "，填写对应片段编号。", sid, []),
            ("argument", "结合案件记录说明一个可能的解释，并指出其局限。", alt + "。应补查" + gap + "。", []),
        ]
        exercises = [
            dict(
                id=f"EX{(i - 1) * 3 + j:02}",
                kind=k,
                point_id=pid,
                prompt=p,
                reference=r,
                choices=choices,
                rationale=test + "；" + alt + "。",
                criteria=[test, gap],
            )
            for j, (k, p, r, choices) in enumerate(prompts, 1)
        ]
        pack["lessons"].append(
            dict(
                crime=ref(crime),
                case_id=cid,
                overview=fact + " 本课讨论" + test + "。",
                elements={"规范条件": article, "客观线索": fact, "待查条件": gap, "反向因素": alt},
                penalty="参阅所附" + article + "的处罚规定，并查明案发时间及具体法定情形。",
                general="核实责任年龄、责任能力及行为当时的认识。",
                pitfall=alt,
                points=[point],
                guides={
                    pid: dict(
                        question=test + "应如何核对？",
                        aliases=[gap],
                        hints=[fact, "考虑" + gap],
                        explanation=levels["review"] + " " + alt,
                    )
                },
                exercises=exercises,
            )
        )
    for i, (crime, title, fact, gap) in enumerate(EXTRA, 26):
        scenario(f"C{i:03}", crime, title, fact, gap, gap, "保留材料不足的条件式解释。", False)
    for x, y in PAIRS:
        a, bid = f"CR{x:02}", f"CR{y:02}"
        lessons = {l["crime"]["id"]: l for l in pack["lessons"]}
        l, r = lessons[a], lessons[bid]
        pair = dict(
            crimes=[a, bid],
            levels=dict(
                intro=l["points"][0]["title"] + " / " + r["points"][0]["title"],
                review=l["pitfall"] + "；" + r["pitfall"],
                advanced="分别用两个主案例的事实检验边界，指出反向解释需要的证据。",
            ),
            dimensions=[
                dict(
                    title=title,
                    sides={a: left, bid: right},
                    check="返回两案的公开记录核对。",
                    source_ids=[source_map[a], source_map[bid]],
                )
                for title, left, right in [
                    ("核心问题", l["points"][0]["title"], r["points"][0]["title"]),
                    ("反向解释", l["pitfall"], r["pitfall"]),
                ]
            ],
        )
        pack["comparisons"].append(pair)
    import_bundle(session, b)
    return import_course(session, pack=CoursePack.model_validate(pack))
