"""Bounded scheduling, step barriers, isolated memory and resumable commits."""
from __future__ import annotations

import asyncio
import copy
import hashlib
import time
from collections import deque
from dataclasses import asdict, dataclass

from .model import Model, StepContext, number
from .store import Store, dumps


@dataclass(frozen=True)
class RunConfig:
    max_steps: int = 8
    agent_timeout: float = 180
    seed: int = 0

    def __post_init__(self):
        if type(self.max_steps) is not int or self.max_steps < 1 or number(self.agent_timeout, 'agent_timeout') <= 0:
            raise ValueError('max_steps and agent_timeout must be positive')
        if type(self.seed) is not int:
            raise ValueError('seed must be an integer')


class Engine:
    def __init__(self, model: Model, store: Store, config: RunConfig = RunConfig(),
                 runtime: dict | None = None):
        self.model, self.store, self.config = model, store, config
        # Caller includes provider, prompt/tool revision and sampling configuration.
        self.runtime = copy.deepcopy(runtime or {})

    async def run(self, run_id: str, initial: dict, *, resume: bool = False) -> dict:
        if not isinstance(run_id, str) or not run_id or len(run_id) > 200:
            raise ValueError('Invalid run id')
        initial = self.model.validate_state(copy.deepcopy(initial))
        calculated = self.model.validate_state(self.model.derived(dict(initial)))
        if calculated != initial:
            raise ValueError('Initial derived fields are inconsistent')
        manifest = {'model': self.model.name, 'version': self.model.version,
                    'bounds': dict(self.model.bounds), 'authority': dict(self.model.authority),
                    'agents': [{'name': a.name, 'reads': a.reads, 'writes': a.writes} for a in self.model.agents],
                    'convergence': self.model.convergence, 'min_steps': self.model.min_steps,
                    'run': asdict(self.config), 'runtime': self.runtime, 'initial': initial}
        fingerprint = hashlib.sha256(dumps(manifest).encode()).hexdigest()
        with self.store.lock(run_id):
            record = self.store.get(run_id)
            if record:
                if not resume:
                    raise ValueError(f'Run already exists: {run_id}; use resume')
                if record['fingerprint'] != fingerprint:
                    raise ValueError('Resume configuration differs from saved run')
                if record['status'] == 'completed':
                    return self.store.export(run_id)
                self.store.status(run_id, 'running')
                state, memory, step = record['state'], record['memory'], record['step']
            else:
                if resume:
                    raise ValueError(f'Cannot resume unknown run: {run_id}')
                self.store.create(run_id, fingerprint, manifest, initial)
                state, memory, step = initial, {}, 0
            try:
                while step < self.config.max_steps:
                    start = time.perf_counter()
                    context = StepContext(run_id, step + 1, self.config.seed)

                    async def evaluate(agent):
                        # No shared mutable observation or memory between branches/runs.
                        view = {key: state[key] for key in agent.reads}
                        proposal = await asyncio.wait_for(
                            agent.policy(view, copy.deepcopy(memory.get(agent.name, {})), context),
                            self.config.agent_timeout)
                        self.model.validate_proposal(agent, proposal)
                        dumps(asdict(proposal))  # enforce serializable finite memory/evidence too
                        return proposal

                    tasks = [asyncio.create_task(evaluate(a)) for a in self.model.agents]
                    try:
                        replies = await asyncio.gather(*tasks)
                    finally:
                        for task in tasks:
                            if not task.done():
                                task.cancel()
                        await asyncio.gather(*tasks, return_exceptions=True)
                    proposals = dict(zip((a.name for a in self.model.agents), replies))
                    new_state = self.model.merge(state, proposals)
                    difference = self.model.difference(state, new_state)
                    new_memory = {name: copy.deepcopy(p.memory) for name, p in proposals.items()}
                    step += 1
                    reason = None
                    if step >= self.model.min_steps and difference < self.model.convergence:
                        reason = 'converged'
                    elif step == self.config.max_steps:
                        reason = 'max_steps'
                    self.store.checkpoint(run_id, step, new_state, new_memory,
                                          {name: asdict(p) for name, p in proposals.items()},
                                          difference, time.perf_counter() - start, reason)
                    state, memory = new_state, new_memory
                    if reason:
                        break
            except asyncio.CancelledError:
                self.store.status(run_id, 'cancelled', 'Execution cancelled; last completed step retained')
                raise
            except Exception as exc:
                self.store.status(run_id, 'failed', f'{type(exc).__name__}: {exc}')
                raise
            return self.store.export(run_id)

    async def experiment(self, jobs: list[tuple[str, dict]], parallel: int = 4,
                         resume: bool = False) -> list[dict]:
        if type(parallel) is not int or parallel < 1 or len({name for name, _ in jobs}) != len(jobs):
            raise ValueError('Positive concurrency and unique run ids required')
        pending = deque(enumerate(jobs))
        results = [None] * len(jobs)

        async def worker():
            while pending:
                index, (name, state) = pending.popleft()
                try:
                    results[index] = await self.run(name, state, resume=resume)
                except Exception as exc:
                    results[index] = {'id': name, 'status': 'failed', 'error': f'{type(exc).__name__}: {exc}'}

        # Number of tasks is bounded by parallel, not the number of simulations.
        async with asyncio.TaskGroup() as group:
            for _ in range(min(parallel, len(jobs))):
                group.create_task(worker())
        return results
