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


def plot_data(states):
    fields=['creatinine','pressure','pulse','concentration','auc24']
    curves={}
    for field in fields:
        array=np.array([[v.value for v in s.history(field)] for s in states])
        curves[field]={'median':np.median(array,axis=0).tolist(),'low':np.quantile(array,.1,axis=0).tolist(),'high':np.quantile(array,.9,axis=0).tolist(),'unit':FIELDS[field].unit}
    return {'hours': [v.time for v in states[0].history('creatinine')], 'curves': curves}


def summarize(states):
    stages=np.array([[v.value for v in s.history('stage')] for s in states])
    event=np.any(stages[:,1:]>=1,axis=1)
    n=len(states);p=float(event.mean());z=1.96
    center=(p+z*z/(2*n))/(1+z*z/n);half=z*np.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    return {'trajectories':n,**plot_data(states),
            'aki_event_fraction':p,'monte_carlo_interval95':[max(0,float(center-half)),min(1,float(center+half))],
            'initial_stage':int(stages[0,0]),'stage3_fraction':float(np.any(stages[:,1:]>=3,axis=1).mean()),
            'meaning':'Fraction of simulated paths with SCr-only KDIGO >= 1 after start, including persistent initial AKI; not validated patient risk',
            'interval_meaning':'Wilson interval for Monte Carlo sampling only; excludes model error',
            'auc_note':'Before hour 24 the plotted integral covers only time since simulation start; no prehistory of drug exposure assumed'}

async def simulate(model,patient,treatment,hours,trajectories,seed,store=None,prefix='run',*,on_progress=None):
    if type(hours) is not int or not 1<=hours<=48 or type(trajectories) is not int or not 1<=trajectories<=1000:
        raise ValueError('Hours 1..48 and trajectories 1..1000 required')
    schedule = {key: value for key, value in vars(treatment).items()
                if value is not None or key == 'interval'}
    system=BaseMAS([HeartAgent(),KidneyAgent(model),DrugAgent(treatment)],store,
                   runtime={'model':model.info['model_sha256'],'residuals':model.info['residual_sha256'],'treatment':schedule,'version':'kidney-v1'})
    jobs=[(f'{prefix}-{i}',initial(patient)) for i in range(trajectories)]
    # Common random numbers reduce sampling noise when comparing two regimens.
    seeds={name:seed_for(seed,str(i)) for i,(name,_) in enumerate(jobs)}
    completed = []
    last_update = float('-inf')

    def update(index, step, state):
        nonlocal last_update
        if step == hours:
            completed.append(state)
        elif index != 0 or completed:
            return
        now = monotonic()
        milestone = step == hours and len(completed) in (1, trajectories)
        if milestone or now - last_update >= .5:
            last_update = now
            on_progress({
                'completed': len(completed), 'total': trajectories,
                'result': plot_data(completed or [state]),
            })

    states=await system.run_many(jobs,hours,seed=seed,parallel=4,seeds=seeds,
                                 on_step=update if on_progress is not None else None)
    return summarize(states)
