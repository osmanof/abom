from dataclasses import asdict
import json
import os
from pathlib import Path
import time
import uuid
from mas_sim import Tool, Orchestrator, Store
from mas_sim.providers import Gateway, Limits
from .clinical import Treatment
from .model import KidneyModel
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

    async def run(self,request,patient,hours=48,trajectories=100,seed=42):
        run_id=uuid.uuid4().hex[:16];folder=self.output/run_id;folder.mkdir()
        start=time.perf_counter()
        # Store created and used on the same event-loop thread.
        store=Store(folder/'runs.sqlite')
        gateway = None
        async def compute(drug, **schedule):
            treatment=Treatment(**schedule)
            prefix=f'scenario-{len(completed)}'
            result=await simulate(self.model,patient,treatment,hours,trajectories,seed,store,prefix)
            completed.append(result)
            return result
        completed=[]
        try:
            if self.provider != 'rules':
                gateway=Gateway(store,self.provider,self.llm,api_key=os.environ.get('DEEPSEEK_API_KEY'),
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
                          provider=self.provider,elapsed_seconds=time.perf_counter()-start)
            result['report']=self.report(result)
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
        if result['plan']['status'] != 'execute':
            return result['plan']['message']

        paragraphs = []
        for index, item in enumerate(result['results'], 1):
            args = item['arguments']
            stats = item['result']
            percent = f"{stats['aki_event_fraction']:.1%}".replace('.', ',')
            creatinine = f"{stats['curves']['creatinine']['median'][-1]:.2f}".replace('.', ',')
            if args['interval'] is None:
                schedule = f"{args['dose']:g} мг однократно"
                schedule += f" через {args['start']:g} ч" if 'start' in args else " в начале"
            else:
                schedule = f"{args['dose']:g} мг каждые {args['interval']:g} ч"
                if 'start' in args:
                    schedule += f" с {args['start']:g} ч от начала сценария"
                if 'count' in args:
                    schedule += f" (число введений: {args['count']})"
            if 'initial_dose' in args:
                initial_duration = args.get('initial_duration', args['duration'])
                schedule = f"{args['initial_dose']:g} мг в начале (инфузия {initial_duration:g} ч), затем {schedule}"
            paragraphs.append(f"Сценарий {index} · {schedule}. Инфузия {args['duration']:g} ч.")
            paragraphs.append(
                f"Вывод. За {result['hours']} ч признаки острого повреждения почек "
                f"по креатинину наблюдались в {percent} симуляций."
            )
            paragraphs.append(
                f"К концу расчёта медиана креатинина составила {creatinine} мг/дл. "
                f"Выполнено {stats['trajectories']} симуляций."
            )
            if stats['initial_stage'] > 0:
                paragraphs.append(
                    "Признаки повреждения были уже на старте. "
                    "В долю входят случаи, когда они сохранились."
                )

        paragraphs.extend([
            "Вероятность, что ванкомицин поможет, неизвестна. "
            "Модель описывает концентрацию препарата и динамику креатинина. "
            "Исход инфекции она не рассчитывает.",
            "Изменение дозы. По этому расчёту нельзя обосновать повышение или снижение дозы. "
            "Для исследовательского сравнения можно задать второй режим и посмотреть, "
            "как меняются концентрация и креатинин в симуляции.",
            f"Данные обучения: {result['model_source']['kind']}. "
            "Указанная доля относится к симуляциям. Вероятность исхода для пациента неизвестна.",
        ])
        return '\n\n'.join(paragraphs)
