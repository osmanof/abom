import asyncio
from dataclasses import asdict
import json
from pathlib import Path
import time
import uuid
from mas_sim import Tool, Orchestrator, Store
from mas_sim.providers import Gateway, Limits
from .clinical import Patient, Treatment
from .model import KidneyModel
from .simulation import simulate
from .request import validate_plan

ARGUMENTS={'type':'object','additionalProperties':False,'properties':{
 'drug':{'const':'vancomycin'},'dose':{'type':'number','minimum':0},
 'interval':{'type':'number','exclusiveMinimum':0},'duration':{'type':'number','exclusiveMinimum':0}},
 'required':['drug','dose','interval','duration']}
PLAN={'type':'object','additionalProperties':False,'properties':{
 'status':{'enum':['execute','request_missing_data','reject']},'message':{'type':'string','maxLength':1000},
 'calls':{'type':'array','maxItems':2,'items':{'type':'object','additionalProperties':False,
          'properties':{'tool':{'const':'simulate'},'arguments':ARGUMENTS},'required':['tool','arguments']}}},
 'required':['status','message','calls'],
 'allOf':[{'if':{'properties':{'status':{'const':'execute'}}},'then':{'properties':{'calls':{'minItems':1}}},
           'else':{'properties':{'calls':{'maxItems':0}}}}]}
INSTRUCTIONS='''Ты оркестратор исследовательской симуляции почек. Отвечай JSON. Пользователь задаёт сценарий, а не просит назначить лечение.
Доступен только ванкомицин. Разрешено один сценарий или сравнение двух. Для каждого нужны dose (мг), interval (часов между началами введения), duration (часов инфузии).
Переводи явно заданные граммы в мг, минуты в часы. Если доза, интервал или длительность отсутствуют — status=request_missing_data, calls=[], перечисли отсутствующее. Ничего не выдумывай и не меняй профиль пациента.
Если запрос требует подобрать, рекомендовать, оптимизировать дозу или другой препарат — status=reject,calls=[].
Если всё задано, status=execute, calls с tool=simulate. Не добавляй действия, отсутствующие в запросе. Не оценивай эффективность или безопасность терапии. message — краткое описание запрошенного действия по-русски. Часы прогноза и число траекторий уже заданы интерфейсом.'''

class KidneyApp:
    def __init__(self, model_dir, output, provider='ollama', llm='qwen3.5:4b'):
        self.model=KidneyModel(model_dir)
        self.output=Path(output);self.output.mkdir(parents=True,exist_ok=True)
        self.provider,self.llm=provider,llm

    async def run(self,request,patient,hours=48,trajectories=100,seed=42,progress=None):
        run_id=uuid.uuid4().hex[:16];folder=self.output/run_id;folder.mkdir()
        start=time.perf_counter()
        # Store created and used on the same event-loop thread.
        store=Store(folder/'runs.sqlite')
        import os
        gateway=Gateway(store,self.provider,self.llm,api_key=os.environ.get('DEEPSEEK_API_KEY'),
                        limits=Limits(parallel=1,requests_per_minute=60,timeout=180,retries=1,calls_per_run=4,max_tokens=768))
        async def compute(drug,dose,interval,duration):
            treatment=Treatment(dose,interval,duration)
            prefix=f'scenario-{len(completed)}'
            async def publish(snapshot):
                await progress({'type': 'progress', 'scenario': len(completed),
                                'arguments': {'dose': dose, 'interval': interval, 'duration': duration},
                                'result': snapshot, 'hours': hours, 'trajectories': trajectories})
            result=await simulate(self.model,patient,treatment,hours,trajectories,seed,store,prefix,progress=publish if progress is not None else None)
            completed.append(result)
            return result
        completed=[]
        tool=Tool('simulate','Симулировать явно заданный режим ванкомицина; дозировка мг, интервал и длительность часы.',ARGUMENTS,compute)
        orchestrator=Orchestrator(gateway,[tool],PLAN,INSTRUCTIONS,validate_plan=validate_plan)
        try:
            result=await orchestrator.run(request,{'patient':asdict(patient),'hours':hours,'trajectories':trajectories},run_id)
            result.update(id=run_id,request=request,patient=asdict(patient),hours=hours,trajectories=trajectories,seed=seed,
                          model_source=self.model.info['source'],model_sha256=self.model.info['model_sha256'],
                          clinical_validation=False,llm=self.llm,provider=self.provider,elapsed_seconds=time.perf_counter()-start)
            result['report']=self.report(result)
            (folder/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
            (folder/'report.txt').write_text(result['report'])
            return result
        except BaseException as exc:
            (folder/'error.json').write_text(json.dumps({'id':run_id,'error':type(exc).__name__+': '+str(exc),'completed_scenarios':len(completed)},ensure_ascii=False))
            raise
        finally:
            await gateway.close();store.close()

    def report(self, result):
        if result['plan']['status'] != 'execute':
            return result['plan']['message']

        paragraphs = []
        for index, item in enumerate(result['results'], 1):
            args = item['arguments']
            stats = item['result']
            percent = f"{stats['aki_event_fraction']:.1%}".replace('.', ',')
            creatinine = f"{stats['curves']['creatinine']['median'][-1]:.2f}".replace('.', ',')
            paragraphs.append(
                f"Сценарий {index} · {args['dose']:g} мг каждые {args['interval']:g} ч. "
                f"Инфузия длится {args['duration']:g} ч."
            )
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
