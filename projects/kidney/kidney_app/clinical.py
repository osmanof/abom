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
    interval: float | None
    duration: float
    initial_dose: float | None = None
    initial_duration: float | None = None
    start: float | None = None
    count: int | None = None

    def __post_init__(self):
        doses = [self.dose]
        times = [self.duration]
        if self.interval is not None:
            times.append(self.interval)
        if self.initial_dose is not None:
            if self.interval is None:
                raise ValueError('An initial dose requires a repeating schedule')
            doses.append(self.initial_dose)
        if self.initial_duration is not None:
            if self.initial_dose is None:
                raise ValueError('An initial duration requires an initial dose')
            times.append(self.initial_duration)
        if any(type(value) not in (float, int) or not math.isfinite(value) or value < 0 for value in doses):
            raise ValueError('Doses must be finite and nonnegative')
        if any(type(value) not in (float, int) or not math.isfinite(value) or value <= 0 for value in times):
            raise ValueError('Times must be finite and positive')
        if self.start is not None and (type(self.start) not in (float, int) or not math.isfinite(self.start) or self.start < 0):
            raise ValueError('Start must be finite and nonnegative')
        if self.count is not None and (self.interval is None or type(self.count) is not int or self.count < 1):
            raise ValueError('Count must be a positive integer for a repeating schedule')

    @property
    def scheduled_start(self):
        if self.start is not None:
            return self.start
        return self.interval if self.initial_dose is not None else 0

    @property
    def effective_initial_duration(self):
        return self.initial_duration or self.duration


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
    if interval is not None and dt / interval > 10000:
        raise ValueError('Too many infusion boundaries within one simulation step')

    times = {start, end}
    scheduled_start = treatment.scheduled_start
    initial_start = scheduled_start if interval is None else 0
    initial_dose = treatment.dose if interval is None else treatment.initial_dose
    initial_duration = treatment.effective_initial_duration
    initial_end = initial_start + initial_duration
    if initial_dose is not None:
        times.update(edge for edge in (initial_start, initial_end) if start < edge < end)
    if interval is not None:
        for offset in (scheduled_start, scheduled_start + duration):
            if offset >= end:
                continue
            first = max(0, math.floor((start - offset) / interval))
            last = math.floor((end - offset) / interval)
            if treatment.count is not None:
                last = min(last, treatment.count - 1)
            for n in range(first, last + 1):
                edge = n * interval + offset
                if start < edge < end:
                    times.add(edge)

    auc = 0
    points = sorted(times)
    for a, b in zip(points, points[1:]):
        midpoint = a + (b - a) / 2
        rate = 0
        if initial_dose is not None and initial_start <= midpoint < initial_end:
            rate += initial_dose / initial_duration
        if interval is not None:
            elapsed = midpoint - scheduled_start
            started = math.floor(elapsed / interval) + 1 if elapsed >= 0 else 0
            finished = math.floor((elapsed - duration) / interval) + 1 if elapsed >= duration else 0
            if treatment.count is not None:
                started = min(started, treatment.count)
                finished = min(finished, treatment.count)
            rate += (started - finished) * (treatment.dose / duration)
        concentration, area = pk_step(concentration, cl, volume, rate, b - a)
        auc += area
    return concentration, auc
