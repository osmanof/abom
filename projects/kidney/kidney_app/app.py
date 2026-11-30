from dataclasses import asdict
from functools import partial
import json
import os
from pathlib import Path
import time
import uuid
from mas_sim import Tool, Orchestrator, Store
from mas_sim.providers import Gateway, Limits
from .clinical import Treatment
from .model import KidneyModel
from .reporting import interpret, write_report
from .simulation import simulate
from .request import plan_request, validate_plan

ARGUMENTS={'type':'object','additionalProperties':False,'properties':{
 'drug':{'const':'vancomycin'},'dose':{'type':'number','minimum':0},
 'interval':{'type':['number','null'],'exclusiveMinimum':0},
 'duration':{'type':'number','exclusiveMinimum':0},
 'initial_dose':{'type':'number','minimum':0},
 'initial_duration':{'type':'number','exclusiveMinimum':0},
 'start':{'type':'number','minimum':0},'count':{'type':'integer','minimum':1}},
 'required':['drug','dose','interval','duration'],
 'dependentRequired':{'initial_duration':['initial_dose']},
 'allOf':[{'if':{'anyOf':[{'required':['initial_dose']},{'required':['count']}]},
           'then':{'properties':{'interval':{'type':'number'}}}}]}
PLAN={'type':'object','additionalProperties':False,'properties':{
 'status':{'enum':['execute','request_missing_data','reject']},'message':{'type':'string','maxLength':1000},
 'calls':{'type':'array','maxItems':2,'items':{'type':'object','additionalProperties':False,
          'properties':{'tool':{'const':'simulate'},'arguments':ARGUMENTS},'required':['tool','arguments']}}},
 'required':['status','message','calls'],
 'allOf':[{'if':{'properties':{'status':{'const':'execute'}}},'then':{'properties':{'calls':{'minItems':1}}},
           'else':{'properties':{'calls':{'maxItems':0}}}}]}
INSTRUCTIONS='''Ты оркестратор исследовательской симуляции почек. Отвечай JSON. Пользователь задаёт сценарий, а не просит назначить лечение.
Доступен только ванкомицин. Разрешено один сценарий или сравнение двух. В каждом duration — длительность инфузии в часах, dose — доза в мг.
Для однократного введения в начале передай interval=null и не передавай initial_dose или initial_duration.
Для повторов interval — часы между началами инфузий. Если задана отдельная стартовая доза, передай initial_dose (мг), dose — доза каждого повтора. Первый повтор в час interval. Передай initial_duration только если длительность стартовой инфузии указана отдельно.
Если явно указано начало через N часов, передай start — часы от начала симуляции до введения dose. При отдельной стартовой дозе start задаёт момент первого повтора, а initial_dose остаётся в нулевой час. Передай count только для явно ограниченной серии. count — количество введений dose без отдельной стартовой дозы.
Переводи явно заданные граммы в мг, минуты в часы. Если обязательный параметр отсутствует — status=request_missing_data, calls=[], перечисли отсутствующее. Ничего не выдумывай и не меняй профиль пациента.
Если запрос требует подобрать, рекомендовать, оптимизировать дозу или другой препарат — status=reject,calls=[].
Если всё задано, status=execute, calls с tool=simulate. Не добавляй действия, отсутствующие в запросе. Не оценивай эффективность или безопасность терапии. message — краткое описание запрошенного действия по-русски. Часы прогноза и число траекторий уже заданы интерфейсом.'''

class KidneyApp:
    def __init__(self, model_dir, output, provider='ollama', llm='qwen3.5:4b'):
        self.model=KidneyModel(model_dir)
        self.output=Path(output);self.output.mkdir(parents=True,exist_ok=True)
        self.provider,self.llm=provider,llm

    async def run(self,request,patient,hours=48,trajectories=100,seed=42,*,on_progress=None,use_llm=True):
        run_id=uuid.uuid4().hex[:16];folder=self.output/run_id;folder.mkdir()
        start=time.perf_counter()
        # Store created and used on the same event-loop thread.
        store=Store(folder/'runs.sqlite')
        gateway = None
        provider = self.provider if use_llm else 'rules'
        async def compute(drug, **schedule):
            treatment=Treatment(**schedule)
            prefix=f'scenario-{len(completed)}'
            progress = partial(on_progress, len(completed)) if on_progress is not None else None
            result=await simulate(self.model,patient,treatment,hours,trajectories,seed,store,prefix,
                                  on_progress=progress)
            completed.append(result)
            return result
        completed=[]
        try:
            if provider != 'rules':
                gateway=Gateway(store,provider,self.llm,api_key=os.environ.get('DEEPSEEK_API_KEY'),
                                limits=Limits(parallel=1,requests_per_minute=60,timeout=180,retries=1,calls_per_run=4,max_tokens=768))
            tool=Tool('simulate','Симуляция ванкомицина. Дозы в мг, интервал и длительность в часах.',ARGUMENTS,compute)
            orchestrator=Orchestrator(gateway,[tool],PLAN,INSTRUCTIONS,validate_plan=validate_plan)
            if gateway is None:
                result=await orchestrator.execute(plan_request(request))
                result['model_plan']=None
            else:
                result=await orchestrator.run(request,{'patient':asdict(patient),'hours':hours,'trajectories':trajectories},run_id)
            result.update(id=run_id,request=request,patient=asdict(patient),hours=hours,trajectories=trajectories,seed=seed,
                          model_source=self.model.info['source'],model_sha256=self.model.info['model_sha256'],
                          clinical_validation=False,llm=self.llm if gateway is not None else None,
                          provider=provider,elapsed_seconds=time.perf_counter()-start)
            result['interpretation'] = interpret(result['results'])
            result['report'] = self.report(result)
            (folder/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False), encoding='utf-8')
            (folder/'report.txt').write_text(result['report'], encoding='utf-8')
            return result
        except BaseException as exc:
            (folder/'error.json').write_text(json.dumps({'id':run_id,'error':type(exc).__name__+': '+str(exc),'completed_scenarios':len(completed)},ensure_ascii=False), encoding='utf-8')
            raise
        finally:
            if gateway is not None:
                await gateway.close()
            store.close()

    def report(self, result):
        return write_report(result)
