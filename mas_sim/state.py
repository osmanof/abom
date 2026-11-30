"""Typed state for computational agents. No medical concepts live here."""
from dataclasses import asdict, dataclass
from copy import deepcopy
import math

@dataclass(frozen=True)
class Field:
    unit: str
    minimum: float
    maximum: float
    kind: str = 'number'

    def __post_init__(self):
        if not isinstance(self.unit,str) or not self.unit or self.kind not in ('number','integer'):
            raise ValueError('Invalid field type/unit')
        if not math.isfinite(self.minimum) or not math.isfinite(self.maximum) or self.minimum>self.maximum:
            raise ValueError('Invalid field bounds')

    def validate(self, value):
        if self.kind == 'integer' and type(value) is not int:
            raise ValueError('Expected integer')
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError('Expected finite number')
        if not self.minimum <= value <= self.maximum:
            raise ValueError(f'{value} outside [{self.minimum}, {self.maximum}]')

@dataclass(frozen=True)
class Value:
    value: float
    unit: str
    time: float
    source: str
    quality: str = 'simulated'

@dataclass(frozen=True)
class Update:
    agent: str
    values: dict[str, Value]

class State:
    def __init__(self, fields: dict[str, Field], values: dict[str, Value]):
        self.fields = deepcopy(fields)
        if set(fields) != set(values):
            raise ValueError('State fields do not match schema')
        self._history = {k: [deepcopy(v)] for k, v in values.items()}
        for k,v in values.items():
            self._validate(k,v)

    def _validate(self, key, value):
        if not isinstance(value, Value) or value.unit != self.fields[key].unit:
            raise ValueError(f'Invalid unit or value for {key}')
        self.fields[key].validate(value.value)
        if type(value.time) not in (int,float) or not math.isfinite(value.time) or not isinstance(value.source,str) or not value.source or value.quality not in ('observed','simulated','derived'):
            raise ValueError('Invalid provenance')

    def get(self, key):
        return self._history[key][-1].value

    def history(self, key):
        return tuple(self._history[key])

    def view(self, keys):
        result = State({k:self.fields[k] for k in keys}, {k:self._history[k][-1] for k in keys})
        result._history = {k:list(self._history[k]) for k in keys}
        return result

    def copy(self):
        return self.view(self.fields)

    def dump(self):
        return {k:asdict(v[-1]) for k,v in self._history.items()}

    def apply(self, updates, writers, time):
        candidate = {}
        for update in updates:
            for key,value in update.values.items():
                if key not in self.fields or writers.get(key) != update.agent or key in candidate:
                    raise ValueError(f'Forbidden or duplicate write: {update.agent}/{key}')
                self._validate(key,value)
                if value.source != update.agent or value.time != time or value.time <= self._history[key][-1].time:
                    raise ValueError('Invalid update source or timestamp')
                candidate[key] = value
        # Apply only when the whole step has passed validation.
        for key,value in candidate.items():
            self._history[key].append(deepcopy(value))
