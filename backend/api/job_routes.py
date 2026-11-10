import re
from typing import Annotated

from fastapi import APIRouter,Depends,Path,Query,Request,Response

from api.catalog_routes import connected
from api.errors import ApiError
from api.job_models import JobCreate,JobFilePage,JobProgress,JobListPage,Mode,Status
from api.models import ErrorResponse
from api.runtime import get_runtime
from api.settings_service import invalid

router=APIRouter(prefix='/api/jobs')
ERRORS={code:{'model':ErrorResponse} for code in (401,403,404,409,422,500,503)}


async def job_input(request:Request):
    allowed=({'module_id','date_from','date_to','status','mode','limit','cursor'} if request.url.path=='/api/jobs'
             else {'limit','cursor'} if request.url.path.endswith('/files') else set()) if request.method=='GET' else {'detach_baselines'} if request.method=='DELETE' else set()
    for name in request.query_params:
        if name not in allowed or len(request.query_params.getlist(name))!=1:invalid('query')
    if 'limit' in request.query_params and re.fullmatch('[0-9]+',request.query_params['limit']) is None:invalid('limit')
    if request.method in ('GET','DELETE') or request.url.path.endswith('/cancel'):
        async for chunk in request.stream():
            if chunk:invalid('body')


def service(request:Request):
    jobs=getattr(get_runtime(request),'jobs',None)
    if jobs is None:raise ApiError(503,'NOT_READY','작업 서비스가 준비되지 않았습니다.',retryable=True)
    return jobs


Service=Annotated[object,Depends(service)]
JobId=Annotated[str,Path(min_length=1)]


def history(request:Request):
    value=getattr(get_runtime(request),'history',None)
    if value is None:raise ApiError(503,'NOT_READY','이력 서비스가 준비되지 않았습니다.',retryable=True)
    return value


History=Annotated[object,Depends(history)]


@router.get('',operation_id='listJobs',response_model=JobListPage,
            dependencies=[Depends(job_input)],responses={**{k:v for k,v in ERRORS.items() if k!=404},400:{'model':ErrorResponse}})
def list_jobs(response:Response,history:History,module_id:str|None=None,date_from:str|None=None,date_to:str|None=None,
              status:Status|None=None,mode:Mode='full',limit:Annotated[int,Query(ge=1,le=500)]=100,
              cursor:Annotated[str|None,Query(min_length=1)]=None):
    response.headers['Cache-Control']='no-store'
    return history.list(dict(module_id=module_id,date_from=date_from,date_to=date_to,status=status,mode=mode),limit,cursor)


@router.delete('/{job_id}',operation_id='deleteJob',status_code=204,
               dependencies=[Depends(job_input)],responses=ERRORS)
def delete_job(job_id:JobId,history:History,detach_baselines:bool=False):
    history.delete(job_id,detach_baselines)
    return Response(status_code=204,headers={'Cache-Control':'no-store'})


@router.post('',operation_id='createJob',status_code=202,response_model=JobProgress,
             dependencies=[Depends(job_input)],responses={**ERRORS,202:{'headers':{'Location':{'schema':{'type':'string'}}}}})
async def create_job(body:JobCreate,request:Request,response:Response,jobs:Service):
    result=await connected(request,jobs.create(body))
    response.headers['Location']='/api/jobs/'+result.job_id;response.headers['Cache-Control']='no-store'
    return result


@router.get('/{job_id}',operation_id='getJob',response_model=JobProgress,dependencies=[Depends(job_input)],responses=ERRORS)
def get_job(job_id:JobId,response:Response,jobs:Service):
    response.headers['Cache-Control']='no-store'
    return jobs.repository.get(job_id)


@router.post('/{job_id}/cancel',operation_id='cancelJob',response_model=JobProgress,status_code=202,
             dependencies=[Depends(job_input)],responses={**ERRORS,200:{'model':JobProgress}})
async def cancel_job(job_id:JobId,response:Response,jobs:Service):
    value,response.status_code=await jobs.cancel(job_id)
    response.headers['Cache-Control']='no-store'
    return value


@router.get('/{job_id}/files',operation_id='listJobFiles',response_model=JobFilePage,
            dependencies=[Depends(job_input)],responses={**ERRORS,400:{'model':ErrorResponse}})
def list_files(job_id:JobId,response:Response,jobs:Service,
               limit:Annotated[int,Query(ge=1,le=500)]=100,cursor:Annotated[str|None,Query(min_length=1)]=None):
    response.headers['Cache-Control']='no-store'
    return jobs.files(job_id,limit,cursor)
