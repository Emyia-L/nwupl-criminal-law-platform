from contextlib import asynccontextmanager
import logging
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from contracts.models import ErrorResponse
from .database import Database, DatabaseStatus
from .settings import Settings
from .runtime.config import ModelConfig
from .runtime.records import DatabaseRunStore, RunRecorder
from .interaction.service import ApiFailure, SessionService
from .interaction.routes import router as interaction_router
from .access.service import AccessService
from .access.routes import router as access_router
from .study.routes import router as study_router
from .study.material_course import router as material_course_router
from .research.routes import router as research_router
from .review import router as review_router
from .delivery import router as delivery_router
from .courtroom import router as courtroom_router
from .courtroom.live import router as live_courtroom_router
from .analysis.routes import router as analysis_router
from .analysis.service import AnalysisService
from .accounts import router as accounts_router
from .classes import router as classes_router
from .classroom_hub import router as classroom_hub_router
from .assistant import router as assistant_router
from .external_sources import router as external_router
from .storage.hub_schema import ensure_hub_tables

log = logging.getLogger(__name__)

MODULES = [
    {'id': 'learn', 'name': '罪名学习', 'route': '/learn', 'state': 'available', 'task': 'T016–T019'},
    {'id': 'analysis', 'name': '案例分析', 'route': '/analysis', 'state': 'available', 'task': 'T020–T024'},
    {'id': 'sources', 'name': '法律检索', 'route': '/sources', 'state': 'available', 'task': 'T011–T015'},
    {'id': 'courtroom', 'name': '模拟法庭', 'route': '/courtroom', 'state': 'available', 'task': 'T025–T030'},
]


def create_app(settings: Settings | None = None, database=None):
    settings = settings or Settings()
    db = database if database is not None else Database(settings)

    @asynccontextmanager
    async def lifespan(app):
        app.state.database = db
        app.state.settings = settings
        app.state.session_service = SessionService(db, settings)
        app.state.access_service = AccessService(db)
        app.state.run_recorder = RunRecorder(DatabaseRunStore(db))
        app.state.model_runtime = None
        try:
            await ensure_hub_tables(db)
            if settings.llm_api_key:
                from .runtime.models import ModelRuntime
                app.state.model_runtime = ModelRuntime(ModelConfig.from_settings(settings), app.state.run_recorder)
            app.state.analysis_service = AnalysisService(db,settings,app.state.model_runtime,app.state.run_recorder)
            yield
        finally:
            if app.state.model_runtime:
                await app.state.model_runtime.close()
            await db.close()

    app = FastAPI(title='刑法智析 API', version='0.1.0', lifespan=lifespan,
        description='支持罪名学习、资料检索、案例分析及个人学习记录。')
    app.add_middleware(CORSMiddleware, allow_origins=settings.allowed_origins,
        allow_methods=['GET', 'POST', 'PUT', 'DELETE', 'OPTIONS'],
        allow_headers=['Content-Type', 'Idempotency-Key', 'Last-Event-ID'])

    def error(request, code, message, status, retryable=False):
        body = ErrorResponse(request_id=request.state.request_id, code=code, message=message, retryable=retryable)
        return JSONResponse(status_code=status, content=body.model_dump(mode='json'))

    @app.middleware('http')
    async def request_id(request: Request, call_next):
        request.state.request_id = uuid4()
        try:
            response = await call_next(request)
        except Exception as exc:
            # Handle before ServerErrorMiddleware can re-raise into Uvicorn's
            # raw traceback logger, which could contain provider/credential text.
            log.error('Request failed: id=%s type=%s', request.state.request_id, type(exc).__name__)
            response = error(request, 'INTERNAL_ERROR', '服务暂时无法完成请求。', 500)
        response.headers['X-Request-ID'] = str(request.state.request_id)
        if request.url.path.startswith('/api/v1/'):
            response.headers['Cache-Control'] = 'no-store'
            vary = {v.strip() for v in response.headers.get('Vary', '').split(',') if v.strip()}
            vary.add('Cookie')
            response.headers['Vary'] = ', '.join(sorted(vary))
        return response

    @app.exception_handler(HTTPException)
    async def handle_http(request: Request, exc: HTTPException):
        return error(request, 'NOT_FOUND' if exc.status_code == 404 else 'VALIDATION_ERROR',
            '接口不存在或尚未开放。' if exc.status_code == 404 else '请求无法处理。', exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def handle_validation(request: Request, exc: RequestValidationError):
        return error(request, 'VALIDATION_ERROR', '请求参数格式不正确。', 422)

    @app.exception_handler(ApiFailure)
    async def handle_session_error(request: Request, exc: ApiFailure):
        return error(request, exc.code, exc.message, exc.status)

    app.include_router(accounts_router)
    app.include_router(classes_router)
    app.include_router(classroom_hub_router)
    app.include_router(interaction_router)
    app.include_router(access_router)
    app.include_router(research_router)
    app.include_router(analysis_router)
    app.include_router(courtroom_router)
    app.include_router(live_courtroom_router)
    app.include_router(review_router)
    app.include_router(delivery_router)
    app.include_router(study_router)
    app.include_router(material_course_router)
    app.include_router(assistant_router)
    app.include_router(external_router)

    @app.get('/api/v1/health/live', tags=['health'])
    async def live():
        return {'status': 'ok', 'service': 'criminal-law-api', 'version': '0.1.0'}

    @app.get('/api/v1/health/ready', tags=['health'], response_model=DatabaseStatus,
             responses={503: {'model': DatabaseStatus, 'description': '数据库未就绪'}})
    async def ready(request: Request):
        status = await request.app.state.database.health()
        return JSONResponse(status_code=200 if status.status == 'ok' else 503, content=status.model_dump())

    @app.get('/api/v1/system', tags=['system'])
    async def system(request: Request):
        status = await request.app.state.database.health()
        return {'name': '刑法智析', 'version': '0.1.0', 'phase': 'T040',
            'database': status.model_dump(), 'modules': MODULES,
            'notice': '罪名学习、随堂练习、法律检索与案例分析已接入。'}

    return app


app = create_app()
