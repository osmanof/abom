from sys import float_info
from time import monotonic
import numpy as np
from mas_sim import State, Field, Value, BaseAgent, BaseMAS
from mas_sim.mas import seed_for
from .clinical import clearance, drug_step, kdigo

FIELDS={
 'creatinine':Field('mg/dL',.05,30), 'pressure':Field('mmHg',20,250), 'pulse':Field('bpm',20,250),
 'concentration':Field('mg/L',0,float_info.max), 'auc_total':Field('mg*h/L',0,float_info.max), 'auc24':Field('mg*h/L',0,float_info.max),
 'stage':Field('stage',0,3,'integer'), 'age':Field('years',18,100), 'weight':Field('kg',30,200),
 'female':Field('flag',0,1,'integer'), 'baseline':Field('mg/dL',.2,10), 'creatinine_age':Field('h',0,24)}


def initial(patient):
    values=dict(creatinine=patient.creatinine,pressure=patient.pressure,pulse=patient.pulse,concentration=patient.concentration,
                auc_total=0.,auc24=0.,stage=kdigo([(-24,patient.baseline),(0,patient.creatinine)],patient.baseline,0),
                age=patient.age,weight=patient.weight,female=int(patient.sex=='female'),baseline=patient.baseline,creatinine_age=0.)
    return State(FIELDS,{k:Value(v,FIELDS[k].unit,0,'patient','observed') for k,v in values.items()})

class HeartAgent(BaseAgent):
    def __init__(self):super().__init__('heart',('pressure','pulse'),('pressure','pulse'))
    async def step(self,state,time,dt,random):
        # Illustrative relaxation; not an estimated cardiovascular model.
        return self.update(state,{'pressure':state.get('pressure')+.08*(75-state.get('pressure')),
                                  'pulse':state.get('pulse')+.08*(85-state.get('pulse'))},time)

class KidneyAgent(BaseAgent):
    def __init__(self,model):
        super().__init__('kidney',tuple(FIELDS),('creatinine','stage','creatinine_age'))
        self.model=model
    async def step(self,state,time,dt,random):
        values={k:state.get(k) for k in self.model.info['features']}
        scr=self.model.predict(values,random)
        history=[(v.time,v.value) for v in state.history('creatinine')]
        history=[(-24,state.get('baseline'))]+history+[(time,scr)]
        stage=kdigo(history,state.get('baseline'),time)
        return self.update(state,{'creatinine':scr,'stage':stage,'creatinine_age':0.},time)

class DrugAgent(BaseAgent):
    def __init__(self,treatment):
        super().__init__('drug',tuple(FIELDS),('concentration','auc_total','auc24'))
        self.treatment=treatment
    async def step(self,state,time,dt,random):
        cl=clearance(state.get('creatinine'),state.get('age'),state.get('weight'),'female' if state.get('female') else 'male')
        concentration,area=drug_step(state.get('concentration'),cl,.7*state.get('weight'),time-dt,dt,self.treatment)
        total=state.get('auc_total')+area
        previous=next((v.value for v in state.history('auc_total') if abs(v.time-(time-24))<1e-9),0.)
        return self.update(state,{'concentration':concentration,'auc_total':total,'auc24':total-previous},time)


def summarize(states):
    fields=['creatinine','pressure','pulse','concentration','auc24']
    curves={}
    for field in fields:
        array=np.array([[v.value for v in s.history(field)] for s in states])
        curves[field]={'median':np.median(array,axis=0).tolist(),'low':np.quantile(array,.1,axis=0).tolist(),'high':np.quantile(array,.9,axis=0).tolist(),'unit':FIELDS[field].unit}
    stages=np.array([[v.value for v in s.history('stage')] for s in states])
    event=np.any(stages[:,1:]>=1,axis=1)
    n=len(states);p=float(event.mean());z=1.96
    center=(p+z*z/(2*n))/(1+z*z/n);half=z*np.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    return {'trajectories':n,'hours':[v.time for v in states[0].history('creatinine')], 'curves':curves,
            'aki_event_fraction':p,'monte_carlo_interval95':[max(0,float(center-half)),min(1,float(center+half))],
            'initial_stage':int(stages[0,0]),'stage3_fraction':float(np.any(stages[:,1:]>=3,axis=1).mean()),
            'meaning':'Fraction of simulated paths with SCr-only KDIGO >= 1 after start, including persistent initial AKI; not validated patient risk',
            'interval_meaning':'Wilson interval for Monte Carlo sampling only; excludes model error',
            'auc_note':'Before hour 24 the plotted integral covers only time since simulation start; no prehistory of drug exposure assumed'}

async def simulate(model,patient,treatment,hours,trajectories,seed,store=None,prefix='run', progress=None):
    if type(hours) is not int or not 1<=hours<=48 or type(trajectories) is not int or not 1<=trajectories<=1000:
        raise ValueError('Hours 1..48 and trajectories 1..1000 required')
    system=BaseMAS([HeartAgent(),KidneyAgent(model),DrugAgent(treatment)],store,
                   runtime={'model':model.info['model_sha256'],'residuals':model.info['residual_sha256'],'treatment':vars(treatment),'version':'kidney-v1'})
    jobs=[(f'{prefix}-{i}',initial(patient)) for i in range(trajectories)]
    # Common random numbers reduce sampling noise when comparing two regimens.
    seeds={name:seed_for(seed,str(i)) for i,(name,_) in enumerate(jobs)}
    on_step = None
    if progress is not None:
        fields = ('creatinine', 'pressure', 'concentration', 'auc24')
        samples = {field: [[] for _ in range(hours + 1)] for field in fields}
        for field in fields:
            samples[field][0].append(jobs[0][1].get(field))
        counts = [trajectories] + [0] * hours
        last_sent = None
        dirty = set()
        curves = {field: {key: {} for key in ('low', 'median', 'high')} for field in fields}
        dirty.add(0)

        async def on_step(hour, state):
            nonlocal last_sent
            counts[hour] += 1
            for field in fields:
                samples[field][hour].append(state.get(field))
            dirty.add(hour)
            now = monotonic()
            if last_sent is not None and now - last_sent < 0.2 and counts[-1] < trajectories:
                return
            last_sent = now
            for t in dirty:
                for field in fields:
                    quantiles = np.quantile(samples[field][t], [.1, .5, .9])
                    for key, value in zip(('low', 'median', 'high'), quantiles):
                        curves[field][key][t] = float(value)
            dirty.clear()
            stop = next((i for i, n in enumerate(counts) if n == 0), hours + 1)
            timeline = list(range(stop))
            snapshot = {field: {key: [values[t] for t in timeline]
                                for key, values in stats.items()} for field, stats in curves.items()}
            await progress({'hours': timeline, 'curves': snapshot, 'counts': counts[:stop]})

    states=await system.run_many(jobs,hours,seed=seed,parallel=4,seeds=seeds,on_step=on_step)
    return summarize(states)
