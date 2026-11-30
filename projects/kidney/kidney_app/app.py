from dataclasses import asdict
from functools import partial
import json
import os
from pathlib import Path
import time
import uuid
from jsonschema import ValidationError
from mas_sim import Tool, Orchestrator, Store
from mas_sim.model import StepContext
from mas_sim.providers import Gateway, Limits
from .clinical import Treatment
from .model import KidneyModel
from .reporting import interpret, write_report
from .simulation import simulate
from .request import grounded_plan, plan_request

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
INSTRUCTIONS = '''Извлеки расписание исследовательской симуляции ванкомицина в JSON. Читай весь запрос, включая отдельные предложения и списки. Порядок слов и пунктуация произвольны.
Один вызов simulate на режим. Для сравнения верни два вызова, общие параметры укажи в каждом. drug="vancomycin". dose в мг. duration — длительность инфузии, interval — промежуток между введениями. Время в часах.
Однократное введение: interval=null. Отдельная доза в начале: initial_dose, затем dose и interval для повторов. initial_duration добавляй только при отдельной длительности. start — явно указанный час первого обычного введения. count — число обычных введений без отдельной стартовой дозы. Остальные необязательные поля опускай.
Не придумывай параметры. execute — всё задано. request_missing_data — задай конкретный вопрос, calls=[]. reject — другой препарат, неподдерживаемый режим или просьба назначить лечение, calls=[]. message по-русски. Не давай лечебных рекомендаций.
«1900 мг. Инфузия 42 часа. Однократное» → dose=1900, duration=42, interval=null.
«10 мг в начале, затем 5 мг раз в 3,5 часа, всего 3 повтора. Каждая инфузия 30 минут» → initial_dose=10, dose=5, interval=3.5, count=3, duration=0.5.'''

class KidneyApp:
    def __init__(self, model_dir, output, provider='ollama', llm='qwen3.5:4b'):
        self.model=KidneyModel(model_dir)
        self.output=Path(output);self.output.mkdir(parents=True,exist_ok=True)
        self.provider,self.llm=provider,llm

    async def run(self,request,patient,hours=48,trajectories=100,seed=42,*,on_progress=None,use_llm=True):
        if not isinstance(request, str) or not 1 <= len(request) <= 4000:
            raise ValueError('Request must contain 1–4000 characters')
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
            tool=Tool('simulate','Симуляция ванкомицина. Дозы в мг, интервал и длительность в часах.',ARGUMENTS,compute)
            orchestrator=Orchestrator(None,[tool],PLAN,INSTRUCTIONS)
            model_plan = None
            plan_source = 'rules'
            if provider == 'rules':
                plan = plan_request(request)
            else:
                try:
                    gateway=Gateway(store,provider,self.llm,api_key=os.environ.get('DEEPSEEK_API_KEY'),
                                    limits=Limits(parallel=1,requests_per_minute=60,timeout=90,retries=0,calls_per_run=1,max_tokens=768))
                    instructions = INSTRUCTIONS
                    if provider == 'deepseek':
                        instructions += '\nJSON Schema: ' + json.dumps(PLAN, ensure_ascii=False, separators=(',', ':'))
                    extraction = await gateway.complete(
                        [{'role': 'system', 'content': instructions}, {'role': 'user', 'content': request}],
                        PLAN, StepContext(run_id, 0, seed), 'orchestrator'
                    )
                    json.dumps(extraction, allow_nan=False)
                    orchestrator.validator.validate(extraction)
                    plan = grounded_plan(extraction, request)
                    model_plan = extraction
                    plan_source = 'llm'
                except (ValueError, ValidationError, RuntimeError, OverflowError):
                    plan = plan_request(request)
                    plan_source = 'rules_fallback'
            result=await orchestrator.execute(plan)
            result['model_plan'] = model_plan
            result.update(id=run_id,request=request,patient=asdict(patient),hours=hours,trajectories=trajectories,seed=seed,
                          model_source=self.model.info['source'],model_sha256=self.model.info['model_sha256'],
                          clinical_validation=False,llm=self.llm if plan_source == 'llm' else None,
                          provider=provider,plan_source=plan_source,elapsed_seconds=time.perf_counter()-start)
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
