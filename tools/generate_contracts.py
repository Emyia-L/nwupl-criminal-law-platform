"""Export the domain design contract and track implemented read operations explicitly."""
import json
from pathlib import Path
from pydantic.json_schema import models_json_schema
from contracts.models import *
from contracts.api import *
from contracts.courtroom import CourtStart, PrepareCourtPack
from contracts.analysis import StartCase, CaseView, AnalysisCommand
from contracts.study import CourseCatalog, Card, CompareView, Ask, Progress, Feedback, History

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"contracts/generated"


def generate():
    OUT.mkdir(parents=True,exist_ok=True)
    all_models=SCHEMA_MODELS+API_MODELS+[CourtStart, PrepareCourtPack, StartCase, CaseView, AnalysisCommand, CourseCatalog, Card, CompareView, Ask, Progress, Feedback, History]
    for model in all_models:
        (OUT/(model.__name__+".schema.json")).write_text(json.dumps(model.model_json_schema(),ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    _,shared=models_json_schema([(m,"validation") for m in all_models],ref_template="#/components/schemas/{model}")
    spec={"openapi":"3.1.0","info":{"title":"刑法智析 Demo API 契约","version":"0.1.0",
        "description":"35个领域业务操作的设计契约，T040已实现其中35项；运行接口见服务端/openapi.json。服务端验证登录会话并读取角色。"},
        "servers":[{"url":"http://localhost:8000/api/v1"}],
        "security":[{"AccountSession":[]}],"paths":{},"components":{"schemas":shared["$defs"],
        "securitySchemes":{"AccountSession":{"type":"apiKey","in":"cookie","name":"law_session","description":"注册或登录后由服务端签发的会话"}}}}
    def schema(model): return {"$ref":"#/components/schemas/"+model.__name__}
    errors={"401":"身份未配置","403":"无权访问","404":"对象不存在或不可见","409":"版本、状态或幂等冲突","422":"请求或引用无效","503":"模型暂不可用"}
    def add(method,path,name,response,request=None,mutates=False,teacher=False,status="200",event_stream=False):
        op={"operationId":name,"summary":name,"x-required-permission":"teacher" if teacher else "owner_or_authorized",
            "responses":{status:{"description":"SSE可见事件" if event_stream else "按契约返回",
                "content":{"text/event-stream" if event_stream else "application/json":{"schema":{"type":"string"} if event_stream else schema(response)}}}}}
        for code,desc in errors.items():
            op["responses"][code]={"description":desc,"content":{"application/json":{"schema":schema(ErrorResponse)}}}
        params=[]
        for part in path.split("/"):
            if part.startswith("{"):
                key=part[1:-1]; params.append({"name":key,"in":"path","required":True,"schema":{"type":"string"}})
        if mutates: params.append({"name":"Idempotency-Key","in":"header","required":True,"schema":{"type":"string","minLength":8,"maxLength":128}})
        if event_stream:
            params.append({"name":"Last-Event-ID","in":"header","required":False,"schema":{"type":"string"}})
            op["responses"]["410"]={"description":"游标过期；重新获取快照","content":{"application/json":{"schema":schema(ErrorResponse)}}}
        if path in {"/catalog","/crimes/{crime_id}","/comparisons"}:
            params.append({"name":"edition","in":"query","required":False,"schema":{"type":"integer","minimum":1}})
        if method=="get" and path=="/learning":
            params.append({"name":"cursor","in":"query","required":False,"schema":{"type":"string"}})
        if method=="get" and path=="/admin/content/{content_id}":
            params.extend([
                {"name":"version","in":"query","required":False,"schema":{"type":"integer","minimum":1}},
                {"name":"kind","in":"query","required":False,"schema":{"type":"string"}},
            ])
        if method=="get" and path=="/analyses/{session_id}":
            params.append({"name":"version","in":"query","required":False,"schema":{"type":"integer","minimum":1}})
        if params:op["parameters"]=params
        if request:op["requestBody"]={"required":True,"content":{"application/json":{"schema":schema(request)}}}
        spec["paths"].setdefault(path,{})[method]=op
        return op

    routes=[
        ("get","/catalog","catalog",CourseCatalog,None,False,False,"200"),
        ("get","/crimes/{crime_id}","get_crime",Card,None,False,False,"200"),
        ("post","/comparisons","compare_crimes",CompareView,ComparisonRequest,False,False,"200"),
        ("post","/study","study",Progress,Ask,True,False,"200"),
        ("post","/exercises/attempts","submit_exercise",Feedback,ExerciseSubmit,True,False,"200"),
        ("get","/cases","list_cases",CasesView,None,False,False,"200"),
        ("get","/cases/{case_id}/versions/{version}","get_case",TeachingCase,None,False,False,"200"),
        ("post","/sources/search","search_sources",SearchResults,SearchRequest,False,False,"200"),
        ("get","/sources/{source_id}/versions/{version}","get_source",LegalSource,None,False,False,"200"),
        ("post","/uploads","upload_material",UploadResult,None,True,False,"202"),
        ("get","/uploads/{upload_id}","upload_status",UploadResult,None,False,False,"200"),
        ("post","/analyses","start_analysis",Accepted,StartCase,True,False,"202"),
        ("get","/analyses/{session_id}","get_analysis",CaseView,None,False,False,"200"),
        ("post","/analyses/{session_id}/inputs","analysis_input",Accepted,AnalysisInput,True,False,"202"),
        ("post","/analyses/{session_id}/revisions","revise_facts",Accepted,FactRevision,True,False,"202"),
        ("post","/analyses/{session_id}/control","control_analysis",Accepted,AnalysisCommand,True,False,"202"),
        ("post","/trials","start_trial",Accepted,CourtStart,True,False,"202"),
        ("post","/trial-packages","create_trial_package",TrialPackageView,PrepareCourtPack,True,False,"201"),
        ("get","/trial-packages/{package_id}/versions/{version}","get_trial_package",TrialPackageView,None,False,False,"200"),
        ("get","/trials/{session_id}","get_trial",TrialView,None,False,False,"200"),
        ("post","/trials/{session_id}/actions","student_action",Accepted,StudentAction,True,False,"202"),
        ("post","/trials/{session_id}/control","control_trial",Accepted,ControlRequest,True,False,"202"),
        ("post","/trials/{session_id}/forks","fork_trial",Accepted,ForkRequest,True,False,"202"),
        ("get","/evaluations/{evaluation_id}","get_evaluation",EvaluationView,None,False,False,"200"),
        ("post","/evaluations/{evaluation_id}/corrections","correct_evaluation",EvaluationView,EvaluationCorrection,True,True,"201"),
        ("get","/learning","learning_history",History,None,False,False,"200"),
        ("get","/admin/content","list_admin_content",ContentList,None,False,True,"200"),
        ("get","/admin/content/{content_id}","get_admin_content",ContentDetail,None,False,True,"200"),
        ("post","/exports","create_export",ExportView,ExportRequest,True,False,"202"),
        ("get","/exports/{export_id}","get_export",ExportView,None,False,False,"200"),
        ("post","/admin/content","create_content_draft",ContentView,ContentDraft,True,True,"201"),
        ("put","/admin/content/{content_id}","update_content_draft",ContentView,ContentDraft,True,True,"200"),
        ("post","/admin/content/{content_id}/publish","publish_content",ContentView,PublishRequest,True,True,"200"),
    ]
    for args in routes:add(*args)
    add("get","/analyses/{session_id}/events","analysis_events",VisibleEvent,event_stream=True)
    add("get","/trials/{session_id}/events","trial_events",VisibleEvent,event_stream=True)
    implemented = {'list_cases', 'get_case', 'get_trial_package', 'list_admin_content', 'get_admin_content',
                   'get_source', 'search_sources', 'upload_material', 'upload_status', 'catalog','get_crime',
                   'compare_crimes','study','submit_exercise','learning_history','start_analysis','get_analysis','analysis_input',
                   'revise_facts','control_analysis','analysis_events','create_trial_package','start_trial','get_trial','student_action','control_trial','trial_events','fork_trial','get_evaluation','correct_evaluation','create_export','get_export','create_content_draft','update_content_draft','publish_content'}
    for operations in spec['paths'].values():
        for operation in operations.values():
            operation['x-implementation-state'] = 'implemented' if operation['operationId'] in implemented else 'planned'
    upload=spec["paths"]["/uploads"]["post"]
    upload["requestBody"]={"required":True,"content":{"multipart/form-data":{"schema":{
        "type":"object","required":["file"],"properties":{"file":{"type":"string","format":"binary"}}}}}}
    path=OUT/"openapi.json"
    path.write_text(json.dumps(spec,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(f"Generated {len(all_models)} schemas and {sum(len(p) for p in spec['paths'].values())} API operations.")
    return spec


if __name__=="__main__":
    from openapi_spec_validator import validate
    validate(generate())
    print("OpenAPI 3.1 design validated; 35 domain operations implemented, runtime routes see /openapi.json.")
