from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Path, Query, Request

from contracts.models import ErrorResponse, TeachingCase, Material
from contracts.api import CasesView, TrialPackageView, ContentList, ContentDetail
from contracts.access import DemoIdentity, IdentityView, TrialMaterialsView
from ..auth import AuthenticatedUserId
from ..errors import ApiFailure

router = APIRouter(prefix='/api/v1', tags=['identity-and-access'], responses={
    401: {'model': ErrorResponse}, 403: {'model': ErrorResponse}, 404: {'model': ErrorResponse},
    422: {'model': ErrorResponse}, 500: {'model': ErrorResponse},
})


def reject_extra_query(request, allowed=()):
    if set(request.query_params) - set(allowed):
        raise ApiFailure('VALIDATION_ERROR', 422, '请求包含不支持的查询参数。')


@router.get('/identity', response_model=IdentityView)
async def identity(request: Request, user: AuthenticatedUserId = None):
    reject_extra_query(request)
    return await request.app.state.access_service.identity(user)


@router.get('/cases', response_model=CasesView)
async def cases(request: Request, user: AuthenticatedUserId = None):
    reject_extra_query(request)
    return await request.app.state.access_service.cases(user)


@router.get('/cases/{case_id}/versions/{version}', response_model=TeachingCase)
async def case(case_id: str, version: Annotated[int, Path(ge=1)], request: Request, user: AuthenticatedUserId = None):
    reject_extra_query(request)
    return await request.app.state.access_service.case(user, case_id, version)


@router.get('/trial-packages/{package_id}/versions/{version}', response_model=TrialPackageView)
async def package(package_id: str, version: Annotated[int, Path(ge=1)], request: Request, user: AuthenticatedUserId = None):
    reject_extra_query(request)
    return await request.app.state.access_service.package(user, package_id, version)


@router.get('/admin/content', response_model=ContentList)
async def teacher_list(request: Request, user: AuthenticatedUserId = None):
    reject_extra_query(request)
    return await request.app.state.access_service.teacher_list(user)


@router.get('/admin/content/{content_id}', response_model=ContentDetail)
async def teacher_detail(content_id: str, request: Request, user: AuthenticatedUserId = None,
    version: Annotated[int | None, Query(ge=1)] = None, kind: str | None = None):
    reject_extra_query(request, {'version', 'kind'})
    return await request.app.state.access_service.teacher_detail(user, content_id, version, kind)


@router.get('/trials/{session_id}/materials', response_model=TrialMaterialsView)
async def trial_materials(session_id: UUID, request: Request, user: AuthenticatedUserId = None):
    reject_extra_query(request)
    return await request.app.state.access_service.trial_materials(user, session_id)


@router.get('/trials/{session_id}/materials/{material_id}', response_model=Material)
async def trial_material(session_id: UUID, material_id: str, request: Request, user: AuthenticatedUserId = None):
    reject_extra_query(request)
    return await request.app.state.access_service.trial_material(user, session_id, material_id)
