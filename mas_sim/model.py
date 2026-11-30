"""Domain-neutral contracts. Agents return proposals; only the model changes state."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol


def number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name}: expected a finite number")
    return float(value)


@dataclass(frozen=True)
class StepContext:
    run_id: str
    step: int
    seed: int


@dataclass
class Proposal:
    values: dict[str, float]
    confidence: float = 1.0
    reasoning: str = ""
    memory: dict = field(default_factory=dict)
    evidence: dict = field(default_factory=dict)


class Policy(Protocol):
    async def __call__(self, observation: Mapping[str, float], memory: dict,
                       context: StepContext) -> Proposal: ...


@dataclass(frozen=True)
class Agent:
    name: str
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    policy: Policy


@dataclass(frozen=True)
class Model:
    name: str
    version: str
    bounds: Mapping[str, tuple[float, float]]
    agents: tuple[Agent, ...]
    authority: Mapping[str, Mapping[str, float]]
    derived: Callable[[dict[str, float]], dict[str, float]] = field(default=lambda state: state)
    convergence: float = 0.001
    min_steps: int = 2

    def __post_init__(self):
        names = [a.name for a in self.agents]
        if not names or len(names) != len(set(names)):
            raise ValueError("Model needs agents with unique names")
        if not self.bounds or number(self.convergence, 'convergence') < 0 or type(self.min_steps) is not int or self.min_steps < 1:
            raise ValueError("Invalid model bounds or convergence configuration")
        for key, (lo, hi) in self.bounds.items():
            if number(lo, key) >= number(hi, key):
                raise ValueError(f"Invalid bounds: {key}")
        for a in self.agents:
            if not set(a.reads + a.writes) <= self.bounds.keys():
                raise ValueError(f"Unknown fields in agent {a.name}")
        for key, weights in self.authority.items():
            if key not in self.bounds:
                raise ValueError(f"Unknown authority field: {key}")
            for name, weight in weights.items():
                if name not in names or key not in next(a.writes for a in self.agents if a.name == name):
                    raise ValueError(f"Invalid authority: {name}/{key}")
                if number(weight, key) <= 0:
                    raise ValueError("Authority must be positive")
        for a in self.agents:
            for key in a.writes:
                if a.name not in self.authority.get(key, {}):
                    raise ValueError(f"Missing authority: {a.name}/{key}")

    def validate_state(self, state: dict) -> dict[str, float]:
        if set(state) != set(self.bounds):
            raise ValueError("State fields do not match model")
        result = {}
        for key, (lo, hi) in self.bounds.items():
            value = number(state[key], key)
            if not lo <= value <= hi:
                raise ValueError(f"{key}={value} outside [{lo}, {hi}]")
            result[key] = value
        return result

    def validate_proposal(self, agent: Agent, proposal: Proposal) -> Proposal:
        if not isinstance(proposal, Proposal) or not isinstance(proposal.values, dict):
            raise ValueError(f"Invalid proposal from {agent.name}")
        if not set(proposal.values) <= set(agent.writes):
            raise ValueError(f"Forbidden writes from {agent.name}")
        if not 0 <= number(proposal.confidence, "confidence") <= 1:
            raise ValueError("Confidence outside [0, 1]")
        if not isinstance(proposal.reasoning, str) or len(proposal.reasoning) > 8000:
            raise ValueError("Invalid reasoning")
        if not isinstance(proposal.memory, dict) or not isinstance(proposal.evidence, dict):
            raise ValueError("Memory and evidence must be objects")
        for key, value in proposal.values.items():
            lo, hi = self.bounds[key]
            if not lo <= number(value, key) <= hi:
                raise ValueError(f"Proposal {key} outside [{lo}, {hi}]")
        return proposal

    def merge(self, previous: dict, proposals: Mapping[str, Proposal]) -> dict[str, float]:
        if set(proposals) != {a.name for a in self.agents}:
            raise ValueError("A step requires exactly one proposal per agent")
        for agent in self.agents:
            self.validate_proposal(agent, proposals[agent.name])
        state = dict(previous)
        for key, weights in self.authority.items():
            pairs = [(weights[name] * p.confidence, p.values[key])
                     for name, p in proposals.items() if name in weights and key in p.values]
            total = sum(w for w, _ in pairs)
            if total > 0:
                state[key] = sum(w * v for w, v in pairs) / total
        # Validate AFTER recomputing derived quantities: never hide inconsistent physics by clipping.
        return self.validate_state(self.derived(state))

    def difference(self, before: dict, after: dict) -> float:
        return sum(abs(after[k] - before[k]) / (hi - lo) for k, (lo, hi) in self.bounds.items())
