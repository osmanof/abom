"""Verify the documented use cases against a running kidney server."""
import argparse
import json
from pathlib import Path
import time

import httpx


def treatment(dose, interval, duration, **options):
    return dict(drug='vancomycin', dose=dose, interval=interval, duration=duration, **options)


CASES = [
    ('missing', 'Симулируй введение ванкомицина.', 'request_missing_data', []),
    ('other', 'Симулируй цефтриаксон 1000 мг каждые 12 часов, инфузия 2 часа.', 'reject', []),
    ('prescribe', 'Подбери оптимальную дозу ванкомицина для пациента.', 'reject', []),
    ('compare', 'Сравни два режима ванкомицина: 1000 мг каждые 12 часов и 1500 мг каждые 12 часов. '
     'Для обоих длительность инфузии 2 часа.', 'execute', [treatment(1000, 12, 2), treatment(1500, 12, 2)]),
    ('units', 'Симулируй ванкомицин 1 г каждые 12 часов, инфузия 120 минут.',
     'execute', [treatment(1000, 12, 2)]),
    ('mixed', 'Симулируй ванкомицин 10 мг в начале, затем 5 мг раз в 3,5 часа, '
     'всего 3 повтора. Длительность каждой инфузии 30 минут.',
     'execute', [treatment(5, 3.5, .5, initial_dose=10, count=3)]),
    ('once', 'Симулируй введение ванкомицина. 1900 мг. инфузия 42 часа. однократное.',
     'execute', [treatment(1900, None, 42)]),
    ('unpunctuated', 'Сравни ванкомицин 1000 мг каждые 12 часов инфузия 2 часа 1500 мг каждые 8 часов инфузия 30 минут',
     'execute', [treatment(1000, 12, 2), treatment(1500, 8, .5)]),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:8765')
    parser.add_argument('--allow-fallback', action='store_true', help='Accept runs without a live language model')
    args = parser.parse_args()
    results = []
    with httpx.Client(base_url=args.url, timeout=240, trust_env=False) as client:
        for name, request, status, expected in CASES:
            started = time.perf_counter()
            response = client.post('/api/run', json={'request': request, 'patient': {}, 'hours': 48, 'trajectories': 4})
            data = response.raise_for_status().json()
            assert args.allow_fallback or data['plan_source'] == 'llm', (name, data['plan_source'])
            assert data['plan']['status'] == status, (name, data['plan'])
            assert [item['arguments'] for item in data['results']] == expected, (name, data['plan'])
            assert all(item['result']['hours'][-1] == 48 for item in data['results'])
            results.append({'case': name, 'status': status, 'plan_source': data['plan_source'],
                            'seconds': time.perf_counter() - started, 'run_id': data['id']})
            print(results[-1], flush=True)
    path = Path(__file__).resolve().parents[1] / 'runs' / 'live-checks.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
