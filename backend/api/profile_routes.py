from datetime import datetime, timezone
import re
from typing import Annotated, Literal
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from api.catalog_routes import connected
from api.errors import ApiError
from api.models import ErrorResponse
from api.profile_models import ProfileCreate, ProfileDraftWrite, ProfileImport, ProfileRecord, ProfileSummaryPage, ProfileValidation, ProfileValidationRequest
from api.profile_repository import imported_generation, public_record, record_tag
from api.profile_service import ProfileService
from api.proposal_models import ProfileProposalRequest, ProfileProposalProgress
from api.runtime import get_runtime
from api.settings_service import invalid

router = APIRouter(prefix='/api/profiles')
ERRORS = {status:{'model':ErrorResponse} for status in (401,403,404,409,422,500,503)}
EDIT_ERRORS = {**ERRORS, **{status:{'model':ErrorResponse} for status in (412,428)}}
ETAG = {200:{'headers':{'ETag':{'schema':{'type':'string'}}}}}
MATCH = {'parameters':[{'name':'If-Match','in':'header','required':True,'schema':{'type':'string','minLength':1}}]}
Version = Annotated[str,Query(min_length=1)]


async def profile_input(request: Request):
    path = request.url.path
    if path in ('/api/profiles','/api/profiles/proposals','/api/profiles/imports'):
        allowed = {'status','limit','cursor'} if request.method == 'GET' else set()
    elif path == '/api/profiles/proposals/progress':
        allowed = {'progress_id'}
    else:
        allowed = {'profile_version'}
    for name in request.query_params:
        if name not in allowed or len(request.query_params.getlist(name)) != 1:
            invalid('query')
    if 'limit' in request.query_params and re.fullmatch(r'[0-9]+',request.query_params['limit']) is None:
        invalid('limit')
    if request.method in ('GET','DELETE') or path.endswith('/approve'):
        async for chunk in request.stream():
            if chunk:
                invalid('body')


def get_profiles(request: Request) -> ProfileService:
    service = getattr(get_runtime(request),'profiles',None)
    if service is None:
        raise ApiError(503,'NOT_READY','프로파일 서비스가 준비되지 않았습니다.',retryable=True)
    return service


Service = Annotated[ProfileService,Depends(get_profiles)]


def edit_tag(request):
    values = request.headers.getlist('if-match')
    return None if not values else values[0] if len(values) == 1 else ''


@router.get('',operation_id='listProfiles',response_model=ProfileSummaryPage,
            dependencies=[Depends(profile_input)],responses={**ERRORS,400:{'model':ErrorResponse}})
def list_profiles(response: Response,service: Service,
                  status: Annotated[Literal['draft','validated','approved'] | None,Query()] = None,
                  limit: Annotated[int,Query(ge=1,le=500)] = 100,
                  cursor: Annotated[str | None,Query(min_length=1)] = None):
    response.headers['Cache-Control'] = 'no-store'
    return service.listing(status,limit,cursor)


@router.post('',operation_id='createProfile',status_code=201,response_model=ProfileRecord,
             dependencies=[Depends(profile_input)],responses={**ERRORS,201:{'headers':{'ETag':{'schema':{'type':'string'}},'Location':{'schema':{'type':'string'}}}}})
async def create_profile(body: ProfileCreate,response: Response,service: Service):
    row = await service.repository.create(body.profile)
    response.headers['ETag'] = record_tag(row)
    response.headers['Location'] = '/api/profiles/detail?' + urlencode({'profile_version':body.profile.version_id})
    response.headers['Cache-Control'] = 'no-store'
    return public_record(row)


@router.post('/imports',operation_id='importProfile',status_code=201,response_model=ProfileRecord,
             dependencies=[Depends(profile_input)],responses={**ERRORS,201:{'headers':{'ETag':{'schema':{'type':'string'}},'Location':{'schema':{'type':'string'}}}}})
async def import_profile(body: ProfileImport,response: Response,service: Service):
    """-555: an AI candidate from the Windows 7 tool. Saved as an llm draft; validate/approve treat it like the app's own."""
    now = datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
    row = await service.repository.create(body.profile, imported_generation(body.report, now))
    response.headers['ETag'] = record_tag(row)
    response.headers['Location'] = '/api/profiles/detail?' + urlencode({'profile_version':body.profile.version_id})
    response.headers['Cache-Control'] = 'no-store'
    return public_record(row)


@router.post('/proposals',operation_id='proposeProfile',status_code=201,response_model=ProfileRecord,
             dependencies=[Depends(profile_input)],responses={**ERRORS,504:{'model':ErrorResponse},201:{'headers':{
                 'ETag':{'schema':{'type':'string'}},'Location':{'schema':{'type':'string'}}}}})
async def propose_profile(body: ProfileProposalRequest,request: Request,response: Response):
    service = getattr(get_runtime(request),'proposals',None)
    if service is None:
        raise ApiError(503,'NOT_READY','프로파일 제안 서비스가 준비되지 않았습니다.',retryable=True)
    try:
        value,tag = await connected(request,service.propose(body))
    except ApiError as error:
        from api.proposal_diagnostics import record_failure
        record_failure(service.profiles.database.settings.result_directory, request.state.request_id, error,
                       trial_attempts=service.trial_attempts if error.code=='UNSUPPORTED_PROFILE' else ())
        raise
    response.headers['ETag']=tag
    response.headers['Location']='/api/profiles/detail?' + urlencode({'profile_version':value.profile_version})
    response.headers['Cache-Control']='no-store'
    return value


@router.get('/proposals/progress',operation_id='getProfileProposalProgress',response_model=ProfileProposalProgress,
            dependencies=[Depends(profile_input)],responses=ERRORS)
def get_profile_proposal_progress(progress_id: UUID,request: Request,response: Response):
    service = getattr(get_runtime(request),'proposals',None)
    if service is None:
        raise ApiError(503,'NOT_READY','프로파일 제안 서비스가 준비되지 않았습니다.',retryable=True)
    response.headers['Cache-Control']='no-store'
    return service.progress(progress_id)


@router.get('/detail',operation_id='getProfile',response_model=ProfileRecord,
            dependencies=[Depends(profile_input)],responses={**ERRORS,**ETAG})
def get_profile(profile_version: Version,response: Response,service: Service):
    value,tag=service.get(profile_version)
    response.headers['ETag']=tag;response.headers['Cache-Control']='no-store'
    return value


@router.delete('/detail',operation_id='deleteProfile',status_code=204,
               dependencies=[Depends(profile_input)],responses=EDIT_ERRORS,openapi_extra=MATCH)
async def delete_profile(profile_version: Version,request: Request,service: Service):
    await service.delete(profile_version,edit_tag(request))
    return Response(status_code=204,headers={'Cache-Control':'no-store'})


@router.put('/draft',operation_id='replaceProfileDraft',response_model=ProfileRecord,
            dependencies=[Depends(profile_input)],responses={**EDIT_ERRORS,**ETAG},openapi_extra=MATCH)
async def replace_draft(profile_version: Version,body: ProfileDraftWrite,request: Request,response: Response,service: Service):
    row=await service.repository.replace(profile_version,body.profile,edit_tag(request))
    response.headers['ETag']=record_tag(row);response.headers['Cache-Control']='no-store'
    return public_record(row)


@router.post('/validate',operation_id='validateProfile',response_model=ProfileValidation,
             dependencies=[Depends(profile_input)],responses={**EDIT_ERRORS,**ETAG},openapi_extra=MATCH)
async def validate_profile(profile_version: Version,body: ProfileValidationRequest,request: Request,response: Response,service: Service):
    value,tag=await connected(request,service.validate(profile_version,body,edit_tag(request)))
    response.headers['ETag']=tag;response.headers['Cache-Control']='no-store'
    return value


@router.post('/approve',operation_id='approveProfile',response_model=ProfileRecord,
             dependencies=[Depends(profile_input)],responses={**EDIT_ERRORS,**ETAG},openapi_extra=MATCH)
async def approve_profile(profile_version: Version,request: Request,response: Response,service: Service):
    value,tag=await connected(request,service.approve(profile_version,edit_tag(request)))
    response.headers['ETag']=tag;response.headers['Cache-Control']='no-store'
    return value
