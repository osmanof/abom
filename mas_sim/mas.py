"""Fixed-time simulation of trusted agents, with replayable random generators."""
import asyncio
from dataclasses import asdict
from functools import partial
import hashlib
import random
from .state import State, Value
from .store import dumps


def seed_for(seed, name):
    return int.from_bytes(hashlib.sha256(f'{seed}:{name}'.encode()).digest()[:8], 'big')

def tuples(value):
    return tuple(tuples(v) for v in value) if isinstance(value,list) else value

class BaseMAS:
    def __init__(self, agents, store=None, runtime=None):
        self.agents = sorted(agents,key=lambda a:a.name)
        if not self.agents or len({a.name for a in self.agents}) != len(self.agents):
            raise ValueError('Unique agents required')
        self.writers = {}
        for a in self.agents:
            for key in a.writes:
                if key in self.writers:
                    raise ValueError(f'One writer required for {key}')
                self.writers[key]=a.name
        self.store, self.runtime = store, runtime or {}

    async def run(self, run_id, state, steps, dt=1., seed=0, resume=False, *, on_step=None):
        if not isinstance(run_id,str) or not run_id or len(run_id)>200:
            raise ValueError('Invalid run id')
        if type(steps) is not int or steps<1 or type(seed) is not int or not 0<dt<float('inf'):
            raise ValueError('Invalid simulation parameters')
        for a in self.agents:
            if not set(a.reads+a.writes)<=state.fields.keys() or not set(a.writes)<=set(a.reads):
                raise ValueError('Agents must observe the schema of written fields')
        state=state.copy()
        config={'fields':{k:asdict(v) for k,v in state.fields.items()},'initial':state.dump(),
                'agents':[(a.name,a.reads,a.writes) for a in self.agents], 'steps':steps,'dt':dt,'seed':seed,'runtime':self.runtime}
        fingerprint=hashlib.sha256(dumps(config).encode()).hexdigest()
        generators={a.name:random.Random(seed_for(seed,a.name)) for a in self.agents}
        start=0
        import contextlib
        with self.store.lock(run_id) if self.store else contextlib.nullcontext():
            old=self.store.get(run_id) if self.store else None
            if old:
                if not resume or old['fingerprint']!=fingerprint:
                    raise ValueError('Existing run or different resume configuration')
                for row in self.store.export(run_id)['history'][1:]:
                    for k,v in row['state'].items():
                        if v['time']>state.history(k)[-1].time:
                            state._history[k].append(Value(**v))
                for k,v in old['memory'].get('random',{}).items():generators[k].setstate(tuples(v))
                start=old['step']
            elif resume:
                raise ValueError('Unknown run')
            elif self.store:
                self.store.create(run_id,fingerprint,config,state.dump())
            try:
                for index in range(start,steps):
                    time=(index+1)*dt
                    # Separate RNG per agent means scheduling order cannot change draws.
                    tasks=[asyncio.create_task(a.step(state.view(a.reads),time,dt,generators[a.name])) for a in self.agents]
                    try:
                        changes=await asyncio.wait_for(asyncio.gather(*tasks),60)
                    finally:
                        for task in tasks:
                            if not task.done():task.cancel()
                        await asyncio.gather(*tasks,return_exceptions=True)
                    for a,u in zip(self.agents,changes):
                        if u.agent!=a.name or set(u.values)!=set(a.writes):
                            raise ValueError('Agent must return exactly its declared writes')
                    state.apply(changes,self.writers,time)
                    if self.store:
                        self.store.checkpoint(run_id,index+1,state.dump(),{'random':{k:v.getstate() for k,v in generators.items()}},
                                              {u.agent:{k:asdict(v) for k,v in u.values.items()} for u in changes},0,0,
                                              'horizon' if index+1==steps else None)
                    if on_step is not None:
                        on_step(index + 1, state)
                return state
            except BaseException as exc:
                if self.store:self.store.status(run_id,'cancelled' if isinstance(exc,asyncio.CancelledError) else 'failed',type(exc).__name__+': '+str(exc))
                raise

    async def run_many(self, jobs, steps, dt=1., seed=0, parallel=4, seeds=None, *, on_step=None):
        if type(parallel) is not int or parallel<1 or len({n for n,s in jobs})!=len(jobs):
            raise ValueError('Positive parallel and unique run names required')
        results=[None]*len(jobs)
        pending=iter(enumerate(jobs))
        async def worker():
            for i,(name,state) in pending:
                options = {'on_step': partial(on_step, i)} if on_step is not None else {}
                results[i]=await self.run(name,state,steps,dt,seeds[name] if seeds is not None else seed_for(seed,name),
                                          **options)
        async with asyncio.TaskGroup() as group:
            for _ in range(min(parallel,len(jobs))):group.create_task(worker())
        return results
