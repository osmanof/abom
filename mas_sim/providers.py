"""Ollama / DeepSeek adapters with shared admission control and request audit."""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from .store import Store
from .model import StepContext, number


def parse_json(text: str):
    def pairs(items):
        result = {}
        for k, v in items:
            if k in result:
                raise ValueError(f'Duplicate JSON key: {k}')
            result[k] = v
        return result

    def invalid(value):
        raise ValueError(f'Non-finite JSON number: {value}')
    result = json.loads(text, object_pairs_hook=pairs, parse_constant=invalid)
    if not isinstance(result, dict):
        raise ValueError('Expected JSON object')
    return result


@dataclass(frozen=True)
class Limits:
    parallel: int = 1
    requests_per_minute: float = 60
    timeout: float = 120
    retries: int = 1
    calls_per_run: int = 100
    max_tokens: int = 512

    def __post_init__(self):
        integers = (self.parallel, self.calls_per_run, self.max_tokens, self.retries)
        if any(type(v) is not int for v in integers) or min(integers[:3]) <= 0 or self.retries < 0:
            raise ValueError('Invalid integer provider limits')
        if number(self.timeout, 'timeout') <= 0 or number(self.requests_per_minute, 'rpm') <= 0:
            raise ValueError('Invalid provider limits')


class Gateway:
    """One gateway per experiment; a shared limit across all agents and runs.

    A cancelled HTTP request may still be executing on the inference server.
    Concurrency limits cover active client requests, not guaranteed server jobs.
    """
    def __init__(self, store: Store, provider: str, model: str, *,
                 base_url: str | None = None, api_key: str | None = None,
                 limits: Limits = Limits(), transport=None):
        if provider not in ('ollama', 'deepseek') or not model:
            raise ValueError('Choose ollama or deepseek and a model')
        url = base_url or ('http://127.0.0.1:11434' if provider == 'ollama' else 'https://api.deepseek.com')
        parsed = urlparse(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError('Invalid provider URL')
        if provider == 'deepseek' and (not api_key or parsed.scheme != 'https'):
            raise ValueError('DeepSeek needs an API key and HTTPS')
        if parsed.scheme == 'http' and parsed.hostname not in ('localhost', '127.0.0.1', '::1'):
            raise ValueError('Plain HTTP is allowed only for local inference')
        self.store, self.provider, self.model, self.limits = store, provider, model, limits
        self.url = url.rstrip('/')
        self.slots = asyncio.Semaphore(limits.parallel)
        self.rate_lock = asyncio.Lock()
        self.next_request = 0.0
        headers = {'Authorization': f'Bearer {api_key}'} if provider == 'deepseek' else {}
        self.client = httpx.AsyncClient(headers=headers, timeout=limits.timeout,
                                       transport=transport, trust_env=False)

    async def close(self):
        await self.client.aclose()

    async def complete(self, messages: list[dict], schema: dict, context: StepContext, agent: str) -> dict:
        endpoint = '/api/chat' if self.provider == 'ollama' else '/chat/completions'
        if self.provider == 'ollama':
            payload = {'model': self.model, 'messages': messages, 'stream': False,
                       'format': schema, 'think': False, 'keep_alive': '5m',
                       'options': {'temperature': 0, 'seed': context.seed,
                                   'num_predict': self.limits.max_tokens, 'num_ctx': 4096}}
        else:
            payload = {'model': self.model, 'messages': messages, 'stream': False,
                       'response_format': {'type': 'json_object'}, 'temperature': 0,
                       'max_tokens': self.limits.max_tokens}
        for attempt in range(self.limits.retries + 1):
            retry = False
            async with self.slots:
                async with self.rate_lock:
                    await asyncio.sleep(max(0, self.next_request - time.monotonic()))
                    self.next_request = time.monotonic() + 60 / self.limits.requests_per_minute
                call_id = self.store.begin_call(context, agent, self.provider, self.model,
                                                payload, self.limits.calls_per_run)
                started = time.perf_counter()
                try:
                    response = await self.client.post(self.url + endpoint, json=payload)
                    response.raise_for_status()
                    data = response.json()
                    if self.provider == 'ollama':
                        content = data['message']['content']
                        in_tokens, out_tokens = data.get('prompt_eval_count', 0), data.get('eval_count', 0)
                        truncated = data.get('done_reason') == 'length'
                    else:
                        choice = data['choices'][0]
                        content = choice['message']['content']
                        usage = data.get('usage', {})
                        in_tokens, out_tokens = usage.get('prompt_tokens', 0), usage.get('completion_tokens', 0)
                        truncated = choice.get('finish_reason') == 'length'
                    # Store raw content for audit before parsing; validation errors never become rule results.
                    self.store.finish_call(call_id, 'received', {'content': content},
                                           time.perf_counter() - started, in_tokens, out_tokens)
                    if truncated:
                        raise ValueError('Model response truncated; increase max_tokens')
                    result = parse_json(content)
                    self.store.finish_call(call_id, 'ok', {'content': content},
                                           time.perf_counter() - started, in_tokens, out_tokens)
                    return result
                except asyncio.CancelledError:
                    self.store.finish_call(call_id, 'cancelled', {'error': 'Cancelled'}, time.perf_counter() - started)
                    raise
                except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                    status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
                    retry = status is None or status == 429 or status >= 500
                    # Do not persist response bodies, headers or exception URLs containing secrets.
                    error = f'Provider request failed ({status or type(exc).__name__})'
                    self.store.finish_call(call_id, 'error', {'error': error}, time.perf_counter() - started)
                    if not retry or attempt == self.limits.retries:
                        raise RuntimeError(error) from None
                except Exception as exc:
                    # Preserve received body and token usage if the response was already logged.
                    with self.store.db:
                        self.store.db.execute("UPDATE calls SET status='invalid' WHERE id=?", (call_id,))
                    raise ValueError(f'Invalid model response ({type(exc).__name__})') from exc
            if retry:
                await asyncio.sleep(min(2 ** attempt, 8))
        raise RuntimeError('Unreachable provider retry state')
