"""Heart/kidney demonstration inspired by ABOM, not a validated physiological model.

A step is an algorithmic iteration, not a second/minute of biological time.
The simple relaxation rules intentionally make no clinical predictions.
"""
from __future__ import annotations

from ..model import Agent, Model
from ..policies import LLMPolicy, RulesPolicy, Tool

BOUNDS = {
    'heart_rate': (30., 200.), 'stroke_volume': (20., 150.),
    'contractility': (0.2, 2.5), 'blood_pressure': (40., 200.),
    'blood_volume': (3., 8.), 'sodium': (120., 160.), 'potassium': (2., 7.),
    'gfr': (5., 180.), 'renin': (0., 10.), 'aldosterone': (0., 5.),
    'oxygen_saturation': (0.5, 1.), 'urine_output': (0., 10.),
    'cardiac_output': (1., 15.),
}
INITIAL = dict(heart_rate=60., stroke_volume=70., contractility=1., blood_pressure=120.,
               blood_volume=4.5, sodium=145., potassium=4.5, gfr=90., renin=1.,
               aldosterone=1., oxygen_saturation=0.94, urine_output=1.5, cardiac_output=4.2)
HEART_WRITES = ('heart_rate', 'stroke_volume', 'contractility', 'blood_pressure', 'oxygen_saturation')
KIDNEY_WRITES = ('blood_pressure', 'blood_volume', 'sodium', 'potassium', 'gfr', 'renin', 'aldosterone', 'urine_output')
HEART_READS = HEART_WRITES + ('blood_volume', 'cardiac_output')
KIDNEY_READS = KIDNEY_WRITES + ('oxygen_saturation',)


def clip(key, value):
    lo, hi = BOUNDS[key]
    return max(lo, min(hi, value))


def heart_tools(s):
    target_hr = clip('heart_rate', s['heart_rate'] + (0.97 - s['oxygen_saturation']) * 40 + (100 - s['blood_pressure']) * 0.05)
    target_sv = clip('stroke_volume', s['stroke_volume'] + (70 - s['stroke_volume']) * 0.15)
    co = target_hr * target_sv / 1000
    return {'cardiac_output_estimate': round(co, 4), 'targets': {
        'heart_rate': round(target_hr, 4), 'stroke_volume': round(target_sv, 4),
        'contractility': round(s['contractility'] + (1 - s['contractility']) * 0.15, 4),
        'blood_pressure': round(clip('blood_pressure', s['blood_pressure'] + (110 - s['blood_pressure']) * 0.1), 4),
        'oxygen_saturation': round(s['oxygen_saturation'] + (0.98 - s['oxygen_saturation']) * 0.2, 4)}}


def kidney_tools(s):
    gfr = clip('gfr', 90 * max(0.3, min(1.5, s['blood_pressure'] / 100)) * max(0.5, min(1.3, s['blood_volume'] / 5)))
    renin = clip('renin', s['renin'] + (5 - s['blood_volume']) * 0.08)
    aldosterone = clip('aldosterone', s['aldosterone'] + (renin - s['aldosterone']) * 0.1)
    urine = clip('urine_output', 1.5 * gfr / 90 / max(1, aldosterone))
    return {'filtration_estimate': round(gfr, 4), 'targets': {
        'blood_pressure': round(s['blood_pressure'] + (110 - s['blood_pressure']) * 0.08, 4),
        'blood_volume': round(s['blood_volume'] + (5 - s['blood_volume']) * 0.08, 4),
        'sodium': round(s['sodium'] + (140 - s['sodium']) * 0.12, 4),
        'potassium': round(s['potassium'] + (4.2 - s['potassium']) * 0.1, 4),
        'gfr': round(gfr, 4), 'renin': round(renin, 4),
        'aldosterone': round(aldosterone, 4), 'urine_output': round(urine, 4)}}


def derive(state):
    state['cardiac_output'] = state['heart_rate'] * state['stroke_volume'] / 1000
    return state


def build_model(gateway=None):
    agents = []
    for name, reads, writes, fn in [('heart', HEART_READS, HEART_WRITES, heart_tools),
                                    ('kidney', KIDNEY_READS, KIDNEY_WRITES, kidney_tools)]:
        tools = (Tool(name + '_model', 'Numerical target estimates for this organ', fn),)
        policy = (LLMPolicy(name, 'Prefer the calculated targets; do not invent unsupported changes.',
                            writes, BOUNDS, tools, gateway) if gateway else RulesPolicy(tools))
        agents.append(Agent(name, reads, writes, policy))
    authority = {k: {a.name: 1. for a in agents if k in a.writes}
                 for k in BOUNDS if k != 'cardiac_output'}
    authority['blood_pressure'] = {'heart': 0.4, 'kidney': 0.6}
    return Model('heart-kidney', '1.0.0', BOUNDS, tuple(agents), authority, derive, 0.001, 2)


def scenarios(count):
    if count < 1:
        raise ValueError('Scenario count must be positive')
    variants = [('baseline', {}), ('low-volume', {'blood_volume': 3.8, 'blood_pressure': 90.}),
                ('low-oxygen', {'oxygen_saturation': 0.88})]
    return [(f'{variants[i % 3][0]}-{i + 1:03d}', dict(INITIAL, **variants[i % 3][1])) for i in range(count)]
