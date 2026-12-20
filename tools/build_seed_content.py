"""Build synthetic, unpublished teaching material. Never impersonates teacher review."""
import json
from pathlib import Path

from contracts.models import (Criterion, Fact, LegalSource, Material, Review, Role, RoleCard,
    Rubric, SourceSpan, Stage, StageRule, TeachingCase, TeacherGuide, TrialPackage, VersionRef,
    Visibility, Citation, ActionType, Crime)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "content" / "seed"


def write(name, data):
    path = OUT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if hasattr(data, "model_dump"):
        data = data.model_dump(mode="json")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def ref(id):
    return VersionRef(id=id, version=1)


def build():
    law_url = "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/bgt/art/2025/art_890f1333b6284c3cbb225c3cd2647c4b.html"
    sources = [
        ("CL264", "中华人民共和国刑法：第二百六十四条", "statute", law_url,
         "第二百六十四条", "盗窃公私财物，数额较大的，或者多次盗窃、入户盗窃、携带凶器盗窃、扒窃的", "2020-12-26", None),
        ("CL266", "中华人民共和国刑法：第二百六十六条", "statute", law_url,
         "第二百六十六条", "诈骗公私财物，数额较大的", "2020-12-26", None),
        ("JI_THEFT", "关于办理盗窃刑事案件适用法律若干问题的解释", "judicial_interpretation",
         "https://www.court.gov.cn/zixun/xiangqing/5228.html", "第一条，第二款",
         "各省、自治区、直辖市高级人民法院、人民检察院可以根据本地区经济发展状况", "2013-04-02", "2013-04-04"),
        ("JI_FRAUD", "关于办理诈骗刑事案件具体应用法律若干问题的解释", "judicial_interpretation",
         "https://www.court.gov.cn/zixun/xiangqing/2486.html", "第一条，第二款",
         "各省、自治区、直辖市高级人民法院、人民检察院可以结合本地区经济社会发展状况", "2011-03-01", "2011-04-08"),
        ("VIEW_PHONE", "以借打电话为由“骗”手机如何定性", "commentary",
         "https://www.spp.gov.cn/llyj/201603/t20160328_115151.shtml", "理论研究文章，区分不同手机借用情形",
         "应当根据不同情形作不同定性", "2016-03-28", None),
    ]
    # Only brief checked passages, not a falsely labelled current consolidated code.
    for id, title, kind, url, locator, text, published, effective in sources:
        source = LegalSource(ref=ref(id), title=title, kind=kind, url=url,
            published_on=published, effective_on=effective, verified_on="2026-12-09",
            verification="pending_effect_check",
            consolidation_note=("已核对本条短引文；刑法转载标注2020年修正，不能当作2026年完整现行汇编。"
                "司法解释公布日期与网页发布时间不同。仅登记相关条款；效力、案发时点和地方标准待教师核验。"
                if kind != "commentary" else "官方站点刊载的署名研究观点，不是司法解释、指导性案例或强制规则；全文与观点适用仍待教师核验。"),
            spans=[SourceSpan(id=id + ".s1", source=ref(id), locator=locator, text=text)],
            review=Review(status="pending_review"))
        write("sources/" + id + ".json", source)

    for crime_id, name, source_id in [('CR01', '盗窃罪', 'CL264'), ('CR02', '诈骗罪', 'CL266')]:
        write(f'crimes/{crime_id}.json', Crime(ref=ref(crime_id), name=name, chapter='侵犯财产罪',
            source_refs=[ref(source_id)], review=Review(status='draft')))

    cases = [
        ("C001", "手机取走情形：基础分析", ["CR01"],
         "本案及全部证据均为合成教学材料。2025年某日，28岁的张某在办公休息区取走同事李某放在桌上的手机，未取得李某同意。李某很快发现并报失。地区尚未指定；不要求给出确定量刑。",
         [("M1", "场景摘要", "李某将手机放在桌上后短暂离开；张某拿走手机。未出现暴力、威胁或向李某提出交付请求的记载。"),
          ("M2", "合成影像摘要", "影像显示张某把桌上手机放入口袋后离开。影像无声音，不能直接证明张某当时内心想法。"),
          ("M3", "张某陈述摘要", "张某事后称只是临时借用，但承认没有询问李某。材料没有可靠记载其返还安排。该陈述真实性待分析。"),
          ("M4", "合成价值材料", "教学设定手机案发时价值为人民币6000元。该设定不是实际价格鉴定；正式适用仍核对证明方式、地区和日期。")],
         ["张某主观目的如何由证据推断", "地区、行为日期对应的适用标准", "临时借用说法与客观行为是否一致"],
         ["可沿盗窃方向分析未经同意取走他人控制财物的行为，但须论证主观目的、责任条件和适用标准，不能只凭结果认定。",
          "可围绕临时借用的抗辩提出事实不足或反向解释；有明确事实和依据的不同结论均可得论证分。"],
         "证人李某只知道手机位置、是否同意、发现经过及自己所见；不知道张某内心目的，不得补出出售、口供或额外影像。"),
        ("C002", "手机取得信息不足：关键追问", ["CR01", "CR02"],
         "本案是独立合成案例。王某称手机原在自己的柜台附近，后来由赵某带走；用户没有提供年龄、价值、交付经过或后续去向。不得把其他案例事实补入本案。",
         [("M1", "简短陈述", "王某：我的手机后来在赵某手里，我认为不应由他拿走。关于如何取得、是否借用、是否同意带离，原材料均未说明。"),
          ("M2", "材料边界", "没有影像、价值材料或完整聊天记录。对未知问题允许回答暂时无法补充。")],
         ["行为人年龄和责任条件", "如何取得手机及是否获得同意", "交付范围与占有状态", "价值、日期、地区和其他情节", "取得时目的与返还安排"],
         ["优先追问影响候选路径的关键事实；无法补充时分别说明可能路径及成立前提，不输出确定定罪或量刑。",
          "可以指出现有信息不足以排除合法借用、未经允许取走或受欺骗交付等情形；不要无限循环要求用户补材料。"],
         "证人王某只能复述M1中已提供信息；对空缺明确说材料未提供，不以证人角色自动填补本案设定空白。"),
        ("C003", "手机交付情形：不同解释", ["CR01", "CR02"],
         "本案是独立合成案例。成年人周某称自己是品牌授权维修人员，向陈某出示合成工作证并要求把手机带到附近门店检测。陈某信以为真，明确同意其带离。周某带离后失联。地区与适用标准待核对，不预设最终结论。",
         [("M1", "陈某陈述摘要", "陈某称：我因相信周某是授权维修人员而同意他把手机带到门店检测，约定当天返还。"),
          ("M2", "合成聊天摘要", "周某在交付前自称品牌授权维修人员；材料说明工作证系教学设定的虚假凭证。是否存在其他真实维修业务未查明。"),
          ("M3", "合成带离记录", "周某带走手机后没有按约到达所称门店，之后无法联系；仅凭失联本身不能当然证明取得时已具非法占有目的。"),
          ("M4", "合成价值材料", "教学设定手机价值人民币12000元；地区、日期及证明充分性仍需核对。")],
         ["交付是否基于错误认识及其范围", "是否允许带离及占有转移", "取得时的目的和证据", "是否仅有履约争议或其他解释"],
         ["可沿诈骗方向讨论虚构身份、认识错误、交付和损失的联系，并说明非法占有目的和适用标准仍须证据支持。",
          "可质疑取得时目的或交付范围的证明；不能由有欺骗字样就断定诈骗，也不能以所有权未移转就一概排除财产处分。",
          "版本变体如仅允许在旁短暂使用且趁人不备离开，应重新检查取得方式和占有；不得自动套用原训练角色卡。"],
         "证人陈某仅知道自己相信的身份、同意范围和亲见经过；不知道周某私人计划，不替控辩作法律结论。"),
    ]
    for id, title, crimes, background, raw_materials, questions, paths, limits in cases:
        mats = [Material(id=id + "." + mid, title=mtitle, text=text,
            visibility=Visibility(scope="public"), origin="synthetic") for mid, mtitle, text in raw_materials]
        facts = [Fact(id=id + ".F" + str(i+1), text=m.text,
            status="disputed" if "陈述" in m.title and id == "C001" else "explicit",
            material_ids=[m.id]) for i, m in enumerate(mats)]
        case = TeachingCase(ref=ref(id), title=title, origin="synthetic", background=background,
            crime_ids=crimes, materials=mats, facts=facts, review=Review(status="pending_review"))
        write(f"cases/{id}/public.json", case)
        span_ids = ["CL264.s1", "JI_THEFT.s1"] if id == "C001" else ["CL264.s1", "CL266.s1", "JI_THEFT.s1", "JI_FRAUD.s1", "VIEW_PHONE.s1"]
        guide = TeacherGuide(case=ref(id), objectives=["识别事实与推断", "解释规则与事实的关系", "回应相反观点并标明未知"],
            accepted_paths=paths, missing_questions=questions,
            forbidden_assumptions=["合成材料等同真实裁判", "仅有结果即证明主观目的", "统一地方标准", "未知年龄、地区和事实自动补齐", "参考意见等同司法结论"],
            citations=[Citation(span_id=s, claim="仅用于相关规则或研究观点定位；不能单独证明本案全部构成要件。", existence="verified") for s in span_ids],
            witness_limits=limits)
        write(f"cases/{id}/teacher_private.json", guide)
        instructions = {
            Role.JUDGE: "主持教师审核的阶段脚本，提出中立追问；所有阶段改变交控制器验证，不担任独立评分者。",
            Role.PROSECUTOR: "用公开材料论证指控并回应合理质疑，不夸大证据或补造事实；内部备课不公开。",
            Role.DEFENDER: "检查事实和规则适用，提出反向解释及证据不足问题；不得为了辩护补造事实。",
            Role.WITNESS: limits,
        }
        for role in Role:
            card = RoleCard(case=ref(id), role=role, instructions=instructions[role],
                private_materials=[Material(id=f"{id}.{role}.note", title="角色备课卡",
                    text=instructions[role], visibility=Visibility(scope="role_private", role=role), origin="synthetic")])
            write(f"cases/{id}/roles/{role}.json", card)
        stages = [(Stage.PREPARATION,[Role.JUDGE],[ActionType.SPEAK],2,"确认角色与材料范围"),
            (Stage.OPENING,[Role.JUDGE,Role.PROSECUTOR,Role.DEFENDER],[ActionType.SPEAK,ActionType.REQUEST_STAGE],6,"完成双方初步主张"),
            (Stage.INVESTIGATION,list(Role),[ActionType.SPEAK,ActionType.ASK_WITNESS,ActionType.ANSWER,ActionType.PRESENT,ActionType.REQUEST_STAGE],12,"至少一次材料核对和证人问答，或记录材料不足"),
            (Stage.DEBATE,[Role.JUDGE,Role.PROSECUTOR,Role.DEFENDER],[ActionType.SPEAK,ActionType.REQUEST_STAGE],8,"双方回应核心争点；无需达成共识"),
            (Stage.CLOSING,[Role.JUDGE,Role.PROSECUTOR,Role.DEFENDER],[ActionType.SPEAK,ActionType.REQUEST_STAGE],4,"记录双方总结与未解决问题，转独立复盘")]
        package = TrialPackage(ref=ref(id + ".trial"), case=ref(id), public_material_ids=[m.id for m in mats],
            role_card_refs={r:ref(id + "." + r) for r in Role}, source_refs=[ref(s.rsplit(".",1)[0]) for s in span_ids],
            rubric=ref("RUBRIC.core"), stages=[StageRule(stage=s,allowed_roles=roles,allowed_actions=actions,max_turns=n,completion=done) for s,roles,actions,n,done in stages],
            review=Review(status="pending_review"))
        write(f"cases/{id}/trial_package.json", package)

    dimensions = [("facts","事实识别",20,"准确区分明示、推断与缺失，使用材料编号"),
        ("classification","罪名与构成",20,"提出有前提的候选路径，逐项分析，不强求唯一结论"),
        ("authority","法律依据",20,"规范与研究观点分开，来源可核对，核查版本与适用条件"),
        ("argument","论证与回应",25,"连接事实和规则，回应对方实质意见，说明反向因素"),
        ("expression","表达规范",15,"结构清楚、尊重角色、准确说明不确定性")]
    for role in [Role.PROSECUTOR, Role.DEFENDER]:
        criteria=[]
        for id,title,weight,target in dimensions:
            criteria.append(Criterion(id=id,title=title,weight=weight,anchors={
                "0":"有可观察发言，但未完成本项任务或包含未纠正的核心错误。",
                "1":"提出相关内容但主要事实、依据或解释缺失。",
                "2":"完成基本任务，有部分解释，仍缺少关键条件或回应。",
                "3":"大体达到目标："+target+"；存在小范围遗漏。",
                "4":"充分达到目标："+target+"，并恰当处理反向因素与不确定性。"}))
        rubric=Rubric(ref=ref("RUBRIC."+role),role=role,criteria=criteria,
            accepted_disagreement="依据论证质量评分，不按是否指控成立、是否获胜或是否与教师结论相同评分。无观察机会标记未观察，不自动计零或补分；按已观察权重计算并展示覆盖率。")
        write(f"rubrics/{role}.json",rubric)
    write("rubrics/core.json",{"id":"RUBRIC.core","version":1,"status":"pending_review",
        "role_templates":{"prosecutor":"RUBRIC.prosecutor","defender":"RUBRIC.defender"},
        "score_formula":"100 * sum(weight * level / 4) / sum(observed weights)",
        "coverage_formula":"sum(observed weights) / 100",
        "no_observation":"total=null; do not invent student performance",
        "teacher_override":"append a superseding evaluation; never overwrite AI original"})
    write("cases/C003/variant.json",{"case_id":"C003","base_version":1,"variant_id":"C003-H1","version":1,
        "hypothetical":True,"change":"仅允许在身旁打电话，未同意带到门店；携机离开的具体情形仍需说明。",
        "expected":"创建假设分析修订；重新核对交付范围与取得方式；生成训练包前重新核对角色材料。"})
    write("manifest.json",{"schema_version":"0.1.0","created_on":"2026-12-09",
        "synthetic":True,"review_status":"pending_review","teacher_reviewer":None,
        "cases":["C001","C002","C003"],"sources":[s[0] for s in sources],"crimes":["CR01","CR02"],
        "publication_allowed":False,"note":"已作结构和来源初核；尚无教师签署，不得标记已审核或正式发布。"})
    print("Built 3 synthetic case packs, 12 role cards, 5 source records and 2 role rubrics; all unpublished.")


if __name__ == "__main__":
    build()
