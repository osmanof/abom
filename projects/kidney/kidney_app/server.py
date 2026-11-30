from pathlib import Path
import asyncio
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from .clinical import Patient
from .app import KidneyApp

class RunRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request:str=Field(min_length=1,max_length=4000)
    patient:dict
    hours:int=Field(default=48,ge=1,le=48,strict=True)
    trajectories:int=Field(default=100,ge=1,le=1000,strict=True)
    seed:int=Field(default=42,strict=True)


def create_server(model_dir,output,provider='ollama',llm='qwen3.5:4b'):
    app=FastAPI(title='Почка — исследовательская среда')
    service=KidneyApp(model_dir,output,provider,llm)
    lock=asyncio.Lock()
    @app.middleware('http')
    async def local_only(request:Request,call_next):
        # Local UI, no wildcard CORS and no remote browser-triggered POSTs.
        origin=request.headers.get('origin')
        if request.method=='POST' and origin and origin!=str(request.base_url).rstrip('/'):
            return __import__('starlette.responses',fromlist=['JSONResponse']).JSONResponse({'detail':'Origin rejected'},status_code=403)
        return await call_next(request)
    @app.get('/')
    def index():return FileResponse(Path(__file__).parent/'static/index.html')
    @app.get('/api/model')
    def info():
        m=service.model.info
        return {k:m[k] for k in ('source','metrics','clinical_validation','model_sha256','uncertainty')}
    @app.post('/api/run')
    async def run(body:RunRequest):
        if lock.locked():raise HTTPException(409,'Уже выполняется эксперимент. Дождитесь его завершения.')
        try:
            patient=Patient(**body.patient)
            async with lock:
                return await service.run(body.request,patient,body.hours,body.trajectories,body.seed)
        except (ValueError,TypeError) as exc:raise HTTPException(422,str(exc)) from exc
        except Exception as exc:raise HTTPException(500,f'{type(exc).__name__}: {exc}') from exc
    return app
