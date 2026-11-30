"""Reusable rules and LLM policies. Tools are registered trusted Python functions."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable

from .model import Proposal, StepContext
from .providers import Gateway


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    evaluate: Callable[[dict], dict]


def evidence_for(tools: tuple[Tool, ...], observation: dict) -> dict:
    # Each tool receives a private copy of the permitted observation.
    return {t.name: t.evaluate(dict(observation)) for t in tools}


@dataclass(frozen=True)
class RulesPolicy:
    tools: tuple[Tool, ...]

    async def __call__(self, observation, memory, context):
        evidence = evidence_for(self.tools, observation)
        values = {}
        for result in evidence.values():
            values.update(result['targets'])
        return Proposal(values, 1.0, 'Deterministic tool targets',
                        {'steps': memory.get('steps', 0) + 1}, evidence)


@dataclass(frozen=True)
class LLMPolicy:
    name: str
    instructions: str
    writes: tuple[str, ...]
    bounds: dict
    tools: tuple[Tool, ...]
    gateway: Gateway

    async def __call__(self, observation, memory, context: StepContext):
        evidence = evidence_for(self.tools, observation)
        schema = {
            'type': 'object', 'additionalProperties': False,
            'properties': {
                'values': {'type': 'object', 'additionalProperties': False,
                           'properties': {k: {'type': 'number', 'minimum': self.bounds[k][0],
                                               'maximum': self.bounds[k][1]} for k in self.writes},
                           'required': list(self.writes)},
                'confidence': {'type': 'number', 'minimum': 0, 'maximum': 1},
                'reasoning': {'type': 'string', 'maxLength': 1000}},
            'required': ['values', 'confidence', 'reasoning']}
        system = (f'You are the {self.name} agent in an educational numerical simulation. '
                  f'{self.instructions} Use the provided tool results as numerical evidence. '
                  'Propose target values only for your allowed fields. Return one JSON object, no markdown. '
                  'Keep reasoning to one short sentence. JSON schema: ' + json.dumps(schema))
        user = json.dumps({'observation': observation, 'tools': evidence,
                           'previous_memory': memory, 'step': context.step}, allow_nan=False)
        data = await self.gateway.complete([{'role': 'system', 'content': system},
                                            {'role': 'user', 'content': user}], schema, context, self.name)
        if set(data) != {'values', 'confidence', 'reasoning'} or not isinstance(data['values'], dict) or set(data['values']) != set(self.writes):
            raise ValueError('Model response does not match required proposal schema')
        return Proposal(data['values'], data['confidence'], data['reasoning'],
                        {'steps': memory.get('steps', 0) + 1,
                         'last_reasoning': data['reasoning']}, evidence)
