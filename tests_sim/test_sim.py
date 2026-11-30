import asyncio
import json
import tempfile
import unittest
from pathlib import Path

import httpx
from mas_sim import Agent, Model, Proposal, Engine, RunConfig, Store, StepContext
from mas_sim.providers import Gateway, Limits, parse_json
from mas_sim.examples.body import build_model, INITIAL


class SimulationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / 'runs.sqlite')

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def model(self, policy, second=None):
        agents = (Agent('a', ('x',), ('x',), policy),)
        authority = {'x': {'a': 1}}
        if second:
            agents += (Agent('b', ('x',), ('x',), second),)
            authority['x']['b'] = 3
        return Model('test', '1', {'x': (0, 100)}, agents, authority, convergence=0)

    async def test_snapshot_and_weighted_merge(self):
        seen = []
        async def first(obs, memory, ctx):
            seen.append(obs['x']); obs['x'] = 99
            await asyncio.sleep(.001)
            return Proposal({'x': 20}, confidence=.5)
        async def second(obs, memory, ctx):
            seen.append(obs['x'])
            return Proposal({'x': 40})
        result = await Engine(self.model(first, second), self.store, RunConfig(1)).run('one', {'x': 10})
        self.assertEqual(seen, [10, 10])
        self.assertAlmostEqual(result['state']['x'], 130 / 3.5)
        self.assertEqual(result['reason'], 'max_steps')

    async def test_failure_then_resume_is_atomic(self):
        failed = False
        async def policy(obs, memory, ctx):
            nonlocal failed
            if ctx.step == 2 and not failed:
                failed = True
                raise RuntimeError('transient')
            return Proposal({'x': obs['x'] + 1}, memory={'n': memory.get('n', 0) + 1})
        engine = Engine(self.model(policy), self.store, RunConfig(3))
        with self.assertRaises(RuntimeError):
            await engine.run('one', {'x': 10})
        self.assertEqual(self.store.get('one')['step'], 1)
        result = await engine.run('one', {'x': 10}, resume=True)
        self.assertEqual(result['state'], {'x': 13})
        self.assertEqual(result['memory'], {'a': {'n': 3}})
        self.assertEqual(len(result['history']), 4)
        self.assertEqual(await engine.run('one', {'x': 10}, resume=True), result)
        with self.assertRaises(ValueError):
            await Engine(self.model(policy), self.store, RunConfig(4)).run('one', {'x': 10}, resume=True)

    async def test_runs_are_isolated_and_worker_count_bounded(self):
        active = peak = 0
        async def policy(obs, memory, ctx):
            nonlocal active, peak
            active += 1; peak = max(peak, active)
            await asyncio.sleep(.002)
            active -= 1
            if ctx.run_id == 'bad':
                raise ValueError('bad job')
            return Proposal({'x': obs['x'] + 1}, memory={'n': memory.get('n', 0) + 1})
        jobs = [(str(i), {'x': i}) for i in range(10)] + [('bad', {'x': 0})]
        result = await Engine(self.model(policy), self.store, RunConfig(2)).experiment(jobs, parallel=3)
        self.assertLessEqual(peak, 3)
        self.assertEqual(result[-1]['status'], 'failed')
        for i, item in enumerate(result[:-1]):
            self.assertEqual(item['state']['x'], i + 2)
            self.assertEqual(item['memory']['a']['n'], 2)

    async def test_invalid_proposals_do_not_commit(self):
        for i, value in enumerate([{'z': 1}, {'x': float('nan')}, {'x': 101}, {'x': True}]):
            async def policy(obs, memory, ctx):
                return Proposal(value)
            with self.assertRaises(ValueError):
                await Engine(self.model(policy), self.store).run(str(i), {'x': 10})
            self.assertEqual(self.store.get(str(i))['step'], 0)

    async def test_timeout_cancels_sibling_and_preserves_state(self):
        cancelled = asyncio.Event()
        async def slow(obs, memory, ctx):
            try:
                await asyncio.sleep(10)
            finally:
                cancelled.set()
        with self.assertRaises(TimeoutError):
            await Engine(self.model(slow), self.store, RunConfig(1, .01)).run('slow', {'x': 10})
        self.assertTrue(cancelled.is_set())
        self.assertEqual(self.store.get('slow')['step'], 0)

    async def test_cancellation_recorded(self):
        started = asyncio.Event()
        async def slow(obs, memory, ctx):
            started.set(); await asyncio.sleep(10)
        task = asyncio.create_task(Engine(self.model(slow), self.store).run('cancel', {'x': 10}))
        await started.wait(); task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.store.get('cancel')['status'], 'cancelled')

    async def test_cross_connection_lock(self):
        other = Store(self.store.path)
        try:
            with self.store.lock('one'):
                with self.assertRaises(ValueError):
                    with other.lock('one'):
                        pass
            with other.lock('one'):
                pass
        finally:
            other.close()

    async def test_derived_out_of_bounds_rejected(self):
        model = build_model()
        proposals = {'heart': Proposal({'heart_rate': 200, 'stroke_volume': 150}), 'kidney': Proposal({})}
        with self.assertRaises(ValueError):
            model.merge(INITIAL, proposals)

    async def test_rules_body_scenarios(self):
        result = await Engine(build_model(), self.store).run('body', INITIAL)
        self.assertEqual(result['status'], 'completed')
        state = result['state']
        self.assertAlmostEqual(state['cardiac_output'], state['heart_rate'] * state['stroke_volume'] / 1000)
        self.assertEqual(result['usage']['calls'], 0)

    async def test_provider_concurrency_and_budget(self):
        active = peak = 0
        async def handler(request):
            nonlocal active, peak
            active += 1; peak = max(peak, active)
            await asyncio.sleep(.01); active -= 1
            body = json.loads(request.content)
            self.assertFalse(body['stream'])
            self.assertEqual(body['format'], {'type': 'object'})
            return httpx.Response(200, json={'message': {'content': '{"x":1}'}, 'prompt_eval_count': 3, 'eval_count': 2})
        gateway = Gateway(self.store, 'ollama', 'test', limits=Limits(parallel=2, requests_per_minute=600000, calls_per_run=2), transport=httpx.MockTransport(handler))
        try:
            await asyncio.gather(*(gateway.complete([], {'type': 'object'}, StepContext(str(i), 1, 0), 'a') for i in range(6)))
            self.assertEqual(peak, 2)
            # Use matching schema in the handler for both attempts.
            await gateway.complete([], {'type': 'object'}, StepContext('0', 2, 0), 'a')
            with self.assertRaises(RuntimeError):
                await gateway.complete([], {}, StepContext('0', 3, 0), 'a')
            self.assertEqual(self.store.db.execute("SELECT count(*) FROM calls WHERE run_id='0'").fetchone()[0], 2)
        finally:
            await gateway.close()

    async def test_deepseek_retry_and_no_secret_in_audit(self):
        count = 0
        def handler(request):
            nonlocal count
            count += 1
            self.assertEqual(request.headers['authorization'], 'Bearer test-secret')
            self.assertEqual(json.loads(request.content)['response_format'], {'type': 'json_object'})
            if count == 1:
                return httpx.Response(503)
            return httpx.Response(200, json={'choices': [{'message': {'content': '{"ok":true}'}, 'finish_reason': 'stop'}], 'usage': {'prompt_tokens': 5, 'completion_tokens': 4}})
        gateway = Gateway(self.store, 'deepseek', 'test', api_key='test-secret', limits=Limits(requests_per_minute=600000), transport=httpx.MockTransport(handler))
        try:
            self.assertEqual(await gateway.complete([], {}, StepContext('retry', 1, 0), 'a'), {'ok': True})
            self.assertEqual(count, 2)
            rows = [dict(r) for r in self.store.db.execute('SELECT * FROM calls')]
            self.assertEqual([r['status'] for r in rows], ['error', 'ok'])
            self.assertNotIn('test-secret', json.dumps(rows))
        finally:
            await gateway.close()

    async def test_invalid_json_fails_without_rule_fallback(self):
        def handler(request):
            return httpx.Response(200, json={'message': {'content': '{"x":NaN}'}})
        gateway = Gateway(self.store, 'ollama', 'test', transport=httpx.MockTransport(handler))
        try:
            with self.assertRaises(ValueError):
                await gateway.complete([], {}, StepContext('bad', 1, 0), 'a')
            self.assertEqual(self.store.db.execute('SELECT status FROM calls').fetchone()[0], 'invalid')
        finally:
            await gateway.close()

    def test_strict_json(self):
        for value in ['{"a":1,"a":2}', '{"a":NaN}', '[]', '```json\n{}\n```']:
            with self.assertRaises(ValueError):
                parse_json(value)

class ConfigurationTests(unittest.TestCase):
    def test_invalid_limits_rejected(self):
        for kwargs in [{'parallel': True}, {'parallel': 1.5}, {'timeout': float('nan')}, {'requests_per_minute': float('inf')}, {'retries': -1}]:
            with self.assertRaises(ValueError):
                Limits(**kwargs)
        for kwargs in [{'max_steps': 1.5}, {'agent_timeout': float('nan')}, {'seed': True}]:
            with self.assertRaises(ValueError):
                RunConfig(**kwargs)


if __name__ == '__main__':
    unittest.main()
