"""Versioned research tools. PK parameters here are illustrative, not a fitted PopPK."""
import math
from dataclasses import dataclass, asdict

@dataclass
class Patient:
    age: float = 65
    weight: float = 80
    sex: str = 'male'
    creatinine: float = 1.2
    baseline: float = 1.0
    pressure: float = 75
    pulse: float = 95
    concentration: float = 0

    def __post_init__(self):
        limits={'age':(18,100),'weight':(30,200),'creatinine':(.2,10),'baseline':(.2,10),'pressure':(40,160),'pulse':(35,180),'concentration':(0,150)}
        for key,(lo,hi) in limits.items():
            v=getattr(self,key)
            if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError(f'Invalid patient {key}')
        if self.sex not in ('male','female'):raise ValueError('sex must be male or female')

@dataclass
class Treatment:
    dose: float
    interval: float
    duration: float

    def __post_init__(self):
        for v in (self.dose,self.interval,self.duration):
            if type(v) not in (int,float) or not math.isfinite(v):raise ValueError('Invalid treatment number')
        if self.dose < 0 or self.interval <= 0 or self.duration <= 0:
            raise ValueError('Dose must be nonnegative and times must be positive')



def creatinine_to_mg_dl(value, unit):
    if unit=='mg/dL':return value
    if unit=='umol/L':return value/88.4
    raise ValueError('Unknown creatinine unit')


def kdigo(history, baseline, time, rrt=False):
    """Adult SCr-only KDIGO 2012. Baseline is assumed within preceding 7 days.

    History: (hour, mg/dL). No urine-output inference and no missing-as-zero.
    """
    values=[(t,v) for t,v in history if t<=time]
    if not values or baseline<=0:raise ValueError('Creatinine history and baseline required')
    current=max(values,key=lambda p:p[0])[1]
    if rrt:return 3
    recent=[v for t,v in values if time-48<=t<=time]
    ratio=current/baseline
    acute=ratio>=1.5 or (recent and current-min(recent)>=.3-1e-10)
    if ratio>=3 or (current>=4 and acute):return 3
    if ratio>=2:return 2
    if ratio>=1.5 or (recent and current-min(recent)>=.3-1e-10):return 1
    return 0


def clearance(creatinine, age, weight, sex):
    # Cockcroft–Gault covariate converted mL/min -> L/h.
    crcl=(140-age)*weight/(72*creatinine)*(0.85 if sex=='female' else 1)
    # An explicit illustrative mapping, not a published ICU vancomycin PopPK fit.
    return .2 + .7*crcl*.06


def pk_step(concentration, cl, volume, rate, dt):
    """Exact constant-volume one-compartment step and integral, units mg/L and h."""
    if any(not math.isfinite(v) or v<0 for v in (concentration,cl,rate,dt)) or volume<=0:
        raise ValueError('Invalid PK inputs')
    if cl==0:return concentration+rate/volume*dt,concentration*dt+rate/volume*dt*dt/2
    k=cl/volume
    factor=-math.expm1(-k*dt)
    equilibrium=rate/cl
    end=concentration+(equilibrium-concentration)*factor
    integral=equilibrium*dt+(concentration-equilibrium)*factor/k
    return end,integral


def drug_step(concentration, cl, volume, start, dt, treatment):
    end = start + dt
    interval = treatment.interval
    duration = treatment.duration
    if dt / interval > 10000:
        raise ValueError('Too many infusion boundaries within one simulation step')

    times = {start, end}
    for offset in (0, duration):
        first = max(0, math.floor((start - offset) / interval))
        last = math.floor((end - offset) / interval)
        for n in range(first, last + 1):
            edge = n * interval + offset
            if start < edge < end:
                times.add(edge)

    auc = 0
    points = sorted(times)
    for a, b in zip(points, points[1:]):
        midpoint = a + (b - a) / 2
        started = math.floor(midpoint / interval) + 1
        finished = max(0, math.floor((midpoint - duration) / interval) + 1)
        rate = (started - finished) * (treatment.dose / duration)
        concentration, area = pk_step(concentration, cl, volume, rate, b - a)
        auc += area
    return concentration, auc
