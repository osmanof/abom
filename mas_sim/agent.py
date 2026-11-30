from .state import State, Value, Update

class BaseAgent:
    def __init__(self, name, reads, writes):
        self.name = name
        self.reads = tuple(reads)
        self.writes = tuple(writes)

    async def step(self, state: State, time: float, dt: float, random):
        raise NotImplementedError

    def update(self, state, values, time):
        return Update(self.name, {k:Value(v,state.fields[k].unit,time,self.name) for k,v in values.items()})
