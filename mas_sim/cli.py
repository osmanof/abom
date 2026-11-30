"""Run the heart/kidney example: python -m mas_sim --help."""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import time

if sys.platform != 'win32':
    import resource

from .engine import Engine, RunConfig
from .examples.body import build_model, scenarios
from .providers import Gateway, Limits
from .reporting import write_report
from .store import Store


def code_revision():
    digest = hashlib.sha256()
    root = Path(__file__).parent
    for path in sorted(root.rglob('*.py')):
        digest.update(str(path.relative_to(root)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


async def execute(args):
    if args.runs < 1 or args.parallel < 1:
        raise ValueError('runs and parallel must be positive')
    if args.provider == 'deepseek' and not args.model:
        raise ValueError('DeepSeek requires an explicit --model available in your account')
    if not args.model:
        args.model = 'qwen2.5:0.5b'
    config = RunConfig(args.steps, args.agent_timeout, args.seed)
    limits = Limits(args.llm_parallel, args.rpm, args.request_timeout,
                    args.retries, args.call_budget, args.max_tokens)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    store = Store(out / 'runs.sqlite')
    gateway = None
    try:
        if args.provider != 'rules':
            gateway = Gateway(store, args.provider, args.model, base_url=args.base_url,
                              api_key=os.environ.get('DEEPSEEK_API_KEY'), limits=limits)
        runtime = {'provider': args.provider, 'model': args.model if gateway else None,
                   'base_url': gateway.url if gateway else None, 'limits': asdict(limits),
                   'code_sha256': code_revision(), 'policy': 'precomputed-tools-one-json-call-v1'}
        engine = Engine(build_model(gateway), store, config, runtime)
        start, cpu = time.perf_counter(), time.process_time()
        results = await engine.experiment(scenarios(args.runs), args.parallel, args.resume)
        # Include checkpoints and usage even for failed runs.
        results = [dict(store.export(r['id']), status=r['status'], error=r.get('error'))
                   if store.get(r['id']) and r['status'] == 'failed' else r for r in results]
        peak_rss = None
        if sys.platform != 'win32':
            peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            peak_rss /= 1024**2 if sys.platform == 'darwin' else 1024
        metadata = dict(runtime, runs=args.runs, parallel=args.parallel, max_steps=args.steps,
                        seed=args.seed, wall_seconds=time.perf_counter() - start,
                        python_cpu_seconds=time.process_time() - cpu,
                        python_peak_rss_mib=peak_rss,
                        python=platform.python_version(), platform=platform.platform(),
                        resumed=args.resume)
        payload = {'metadata': metadata, 'results': results}
        temp = out / 'results.json.tmp'
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
        temp.replace(out / 'results.json')
        write_report(results, metadata, out / 'report.html')
        for r in results:
            print(f"{r['id']}: {r['status']} | step={r.get('step', 0)} | {r.get('reason') or r.get('error') or ''}")
        print(f"Report: {(out / 'report.html').resolve()}")
        return 0 if all(r['status'] == 'completed' for r in results) else 1
    finally:
        if gateway:
            await gateway.close()
        store.close()


def main():
    p = argparse.ArgumentParser(description='Heart/kidney educational multi-agent simulations')
    p.add_argument('--provider', choices=['rules', 'ollama', 'deepseek'], default='rules')
    p.add_argument('--model', help='Ollama default: qwen2.5:0.5b; for DeepSeek set a model available in your account')
    p.add_argument('--base-url')
    p.add_argument('--runs', type=int, default=3)
    p.add_argument('--steps', type=int, default=8)
    p.add_argument('--parallel', type=int, default=3)
    p.add_argument('--llm-parallel', type=int, default=1)
    p.add_argument('--rpm', type=float, default=60)
    p.add_argument('--request-timeout', type=float, default=120)
    p.add_argument('--agent-timeout', type=float, default=180)
    p.add_argument('--retries', type=int, default=1)
    p.add_argument('--call-budget', type=int, default=100)
    p.add_argument('--max-tokens', type=int, default=512)
    p.add_argument('--seed', type=int, default=0)
    p.add_argument('--output', default='reports/rules')
    p.add_argument('--resume', action='store_true')
    args = p.parse_args()
    try:
        raise SystemExit(asyncio.run(execute(args)))
    except (ValueError, RuntimeError) as exc:
        p.exit(2, f'Configuration/runtime error: {exc}\n')
    except KeyboardInterrupt:
        p.exit(130, 'Cancelled; completed steps remain in SQLite.\n')
