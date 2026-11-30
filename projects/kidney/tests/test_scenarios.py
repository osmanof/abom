import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient
from jsonschema import validate
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from kidney_app.app import PLAN
from kidney_app.clinical import Treatment, drug_step, pk_step
from kidney_app.request import plan_request, validate_plan
from kidney_app.server import create_server


COMPARISON = (
    'Сравни два режима ванкомицина: 1000 мг каждые 12 часов и 1500 мг каждые 12 часов. '
    'Для обоих длительность инфузии 2 часа.'
)
MIXED = (
    'Симулируй ванкомицин 10 мг в начале, затем 5 мг раз в 3,5 часа, '
    'всего 3 повтора. Длительность каждой инфузии 30 минут.'
)
ONCE_42 = 'Симулируй введение ванкомицина. 1900 мг. инфузия 42 часа. однократное.'
UNPUNCTUATED = 'Сравни ванкомицин 1000 мг каждые 12 часов инфузия 2 часа 1500 мг каждые 8 часов инфузия 30 минут'
MODEL = Path(__file__).resolve().parents[1] / 'models' / 'demo'


def arguments(dose, interval, duration, **schedule):
    return dict(drug='vancomycin', dose=dose, interval=interval, duration=duration, **schedule)


class ScenarioRequestTests(unittest.TestCase):
    def test_supported_scenarios(self):
        cases = [
            (COMPARISON, [arguments(1000, 12, 2), arguments(1500, 12, 2)]),
            (ONCE_42, [arguments(1900, None, 42)]),
            ('Ванкомицин 10 мг 1 раз вначале, инфузия 30 минут.', [arguments(10, None, .5)]),
            ('Ванкомицин однократно 10 mg, длительностью 0.5 ч.', [arguments(10, None, .5)]),
            ('Ванкомицин 10 мг разово через 2 часа, инфузия 30 мин.', [arguments(10, None, .5, start=2)]),
            ('Ванкомицин 10 мг однократно через 2 дня, инфузия 30 минут.', [arguments(10, None, .5, start=48)]),
            ('Ванкомицин 10 мг 1 раз в 3,5 часа, инфузия 30 мин.', [arguments(10, 3.5, .5)]),
            ('Ванкомицин 1 000 мг каждые 210 минут, инфузия 1 час 30 минут.', [arguments(1000, 3.5, 1.5)]),
            ('Ванкомицин 1,5 г раз в 3 часа 30 минут, инфузия 0,5 ч.', [arguments(1500, 3.5, .5)]),
            ('Ванкомицин 10 мг каждые 4 часа, начиная с 2 часов, всего 3 введения. Инфузия 1 час.',
             [arguments(10, 4, 1, start=2, count=3)]),
            ('Ванкомицин 10 мг каждые 3,5 часа, всего 1 введение, инфузия 1 час.',
             [arguments(10, 3.5, 1, count=1)]),
            (MIXED, [arguments(5, 3.5, .5, initial_dose=10, count=3)]),
            ('Ванкомицин 10 мг 1 раз вначале, инфузия 1 час, затем 5 мг каждые 3,5 часа, инфузия 30 минут.',
             [arguments(5, 3.5, .5, initial_dose=10, initial_duration=1)]),
            ('Ванкомицин 10 мг на старте, затем 5 мг раз в 3.5 часа, первый повтор через 5 часов, '
             'всего 4 введения. Инфузия 30 минут.',
             [arguments(5, 3.5, .5, initial_dose=10, start=5, count=3)]),
            ('Сравни ванкомицин 10 мг однократно, инфузия 30 минут; 5 мг каждые 3,5 часа, инфузия 1 час.',
             [arguments(10, None, .5), arguments(5, 3.5, 1)]),
            ('Сравни ванкомицин 10 мг в начале, затем 5 мг каждые 3,5 часа; '
             '15 мг в начале, затем 8 мг каждые 4 часа. Для обоих длительность инфузии 30 минут.',
             [arguments(5, 3.5, .5, initial_dose=10), arguments(8, 4, .5, initial_dose=15)]),
            ('Сравни два режима ванкомицина 1 г и 1,5 г каждые 12 часов, инфузия 120 минут.',
             [arguments(1000, 12, 2), arguments(1500, 12, 2)]),
        ]
        for request, expected in cases:
            with self.subTest(request=request):
                plan = plan_request(request)
                validate(plan, PLAN)
                self.assertEqual(plan['status'], 'execute', plan)
                self.assertEqual([item['arguments'] for item in plan['calls']], expected)

    def test_incomplete_and_ambiguous_scenarios(self):
        cases = [
            ('Ванкомицин 10 мг в начале.', 'request_missing_data'),
            ('Ванкомицин 10 мг в начале, затем раз в 3,5 часа, инфузия 30 минут.', 'request_missing_data'),
            ('Ванкомицин 10 мг в начале, затем 5 мг, инфузия 30 минут.', 'request_missing_data'),
            ('Ванкомицин 10 мг однократно через 2 смены, инфузия 30 минут.', 'request_missing_data'),
            ('Ванкомицин 10 мг однократно в начале, затем 5 мг каждые 3,5 часа.', 'request_missing_data'),
            ('Ванкомицин 10 мг однократно каждые 3,5 часа, инфузия 30 минут.', 'reject'),
            ('Ванкомицин 10 мг однократно в начале через 2 часа, инфузия 30 минут.', 'reject'),
            ('Ванкомицин 10 мг каждые 4 часа, инфузия 30 минут, всего 0 введений.', 'reject'),
            ('Ванкомицин 10 мг каждые 4 часа, инфузия 30 минут, всего 2,5 введения.', 'reject'),
            ('Ванкомицин 10 мг каждые 4 часа, инфузия 0 минут.', 'reject'),
            ('Ванкомицин -10 мг каждые 4 часа, инфузия 1 час.', 'reject'),
            ('Ванкомицин 10 мг однократно, инфузия 1 час, и 15 мг каждые 2 часа.', 'reject'),
            ('Сравни ванкомицин и диализ.', 'reject'),
            ('Не симулируй ванкомицин 10 мг однократно, инфузия 30 минут.', 'reject'),
            ('Ванкомицин 10 мг/кг каждые 4 часа, инфузия 30 минут.', 'reject'),
            ('Ванкомицин 10 мг каждые 4 часа, инфузия 30 минут, до 16 часов.', 'request_missing_data'),
            ('Сравни ванкомицин: 10 мг, 15 мг и 20 мг каждые 4 часа, инфузия 30 минут.', 'request_missing_data'),
        ]
        for request, expected in cases:
            with self.subTest(request=request):
                plan = plan_request(request)
                self.assertEqual(plan['status'], expected, plan)
                self.assertEqual(plan['calls'], [])

    def test_model_cannot_change_schedule(self):
        expected = plan_request(MIXED)
        for field, value in [('interval', 4), ('initial_dose', 11), ('count', 4), ('start', 2)]:
            with self.subTest(field=field):
                plan = plan_request(MIXED)
                plan['calls'][0]['arguments'][field] = value
                self.assertEqual(validate_plan(plan, MIXED, {}), expected)

    def test_comparison_without_a_required_separator(self):
        first = '1000 мг каждые 12 часов инфузия 2 часа'
        second = '1500 мг каждые 8 часов инфузия 30 минут'
        expected = [arguments(1000, 12, 2), arguments(1500, 8, .5)]
        for separator in (' ', ' и ', ', а ', '. ', '\n', ' против ', ' — ', '; ', ','):
            with self.subTest(separator=separator):
                result = plan_request(f'Сравни ванкомицин {first}{separator}{second}')
                self.assertEqual(result['status'], 'execute', result)
                self.assertEqual([item['arguments'] for item in result['calls']], expected)

    def test_natural_word_order_and_expression(self):
        cases = [
            ('Ванкомицин. В первом варианте каждые 12 часов по 1000мг, капать за 2 часа. '
             'Во втором каждые 8 часов по 1500мг, инфузия длится час.',
             [arguments(1000, 12, 2), arguments(1500, 8, 1)]),
            ('Сравни ванкомицин\n1) 1000 мг каждые 12 ч, 2 часа на инфузию\n'
             '2) 1500 мг, интервал 8 ч, вводить за полчаса.',
             [arguments(1000, 12, 2), arguments(1500, 8, .5)]),
            ('Сравни ванкомицин 1000 и 1500 мг каждые 12 ч, инфузия 2 ч',
             [arguments(1000, 12, 2), arguments(1500, 12, 2)]),
            ('Сравни ванкомицин: для обоих инфузия полчаса. 1000 мг каждые 12 ч и 1500 мг каждые 8 ч.',
             [arguments(1000, 12, .5), arguments(1500, 8, .5)]),
            ('Ванкомицин десять мг сначала, потом пять мг каждые три с половиной часа, повторить три раза, капать полчаса.',
             [arguments(5, 3.5, .5, initial_dose=10, count=3)]),
            ('Ванкомицин 10 мг в начале, дальше ту же дозу каждые 3 часа и 30 минут. Инфузия 30 минут.',
             [arguments(10, 3.5, .5, initial_dose=10)]),
            ('Ванкомицин тысяча пятьсот мг раз в сутки, инфузия полтора часа.',
             [arguments(1500, 24, 1.5)]),
            ('Compare vancomycin 1000 mg every 12 hours infusion over 2 hours versus '
             '1500 mg every 8 hours infusion over 1 hour.',
             [arguments(1000, 12, 2), arguments(1500, 8, 1)]),
        ]
        for request, expected in cases:
            with self.subTest(request=request):
                plan = plan_request(request)
                self.assertEqual(plan['status'], 'execute', plan)
                self.assertEqual([item['arguments'] for item in plan['calls']], expected)


class ScenarioWebTests(unittest.IsolatedAsyncioTestCase):
    async def test_ollama_uses_a_short_prompt_and_extracts_before_the_rules(self):
        prose = 'Ванкомицин 5 мг. Ритм терапии — 3,5 часа. Время на подачу — 30 минут.'
        self.assertEqual(plan_request(prose)['status'], 'request_missing_data')
        candidate = plan_request('Ванкомицин 5 мг каждые 3,5 часа, инфузия 30 минут.')
        cases = [(ONCE_42, plan_request(ONCE_42)), (MIXED, plan_request(MIXED)),
                 (UNPUNCTUATED, plan_request(UNPUNCTUATED)), (prose, candidate)]
        with tempfile.TemporaryDirectory() as output, patch('kidney_app.app.Gateway') as gateway:
            gateway.return_value.complete = AsyncMock(side_effect=[plan for _, plan in cases])
            gateway.return_value.close = AsyncMock()
            server = create_server(MODEL, output, provider='ollama')
            async with AsyncClient(transport=ASGITransport(app=server), base_url='http://test') as client:
                for request, expected in cases:
                    response = await client.post('/api/run', json={'request': request, 'patient': {}, 'hours': 8, 'trajectories': 2})
                    result = response.raise_for_status().json()
                    self.assertEqual(result['plan_source'], 'llm')
                    self.assertEqual(result['plan'], expected)
                    self.assertEqual(len(result['results']), len(expected['calls']))
                    self.assertEqual(result['model_plan'], expected)
            for call, (request, _) in zip(gateway.return_value.complete.await_args_list, cases, strict=True):
                messages, schema, *_ = call.args
                self.assertEqual(messages[1], {'role': 'user', 'content': request})
                self.assertIs(schema, PLAN)
                self.assertNotIn('JSON Schema', messages[0]['content'])
                self.assertLess(len(messages[0]['content']), 1500)

    async def test_model_clarification_and_fallback_for_bad_extractions(self):
        clear = 'Ванкомицин 5 мг каждые 3,5 часа, инфузия 30 минут.'
        invented = plan_request('Ванкомицин 7 мг каждые 3,5 часа, инфузия 30 минут.')
        incomplete = {'status': 'request_missing_data', 'message': 'Сколько длится инфузия?', 'calls': []}
        with tempfile.TemporaryDirectory() as output, patch('kidney_app.app.Gateway') as gateway:
            gateway.return_value.complete = AsyncMock(side_effect=[incomplete, invented, RuntimeError('unavailable')])
            gateway.return_value.close = AsyncMock()
            server = create_server(MODEL, output, provider='ollama')
            async with AsyncClient(transport=ASGITransport(app=server), base_url='http://test') as client:
                body = {'request': 'Ванкомицин 5 мг каждые 3,5 часа.', 'patient': {}, 'hours': 8, 'trajectories': 2}
                result = (await client.post('/api/run', json=body)).raise_for_status().json()
                self.assertEqual(result['plan_source'], 'llm')
                self.assertEqual(result['plan'], incomplete)
                self.assertEqual(result['results'], [])
                body['request'] = clear
                for _ in range(2):
                    fallback = (await client.post('/api/run', json=body)).raise_for_status().json()
                    self.assertEqual(fallback['plan_source'], 'rules_fallback')
                    self.assertEqual(fallback['plan'], plan_request(clear))
                    self.assertEqual(fallback['results'][0]['arguments']['dose'], 5)
            self.assertEqual(gateway.return_value.complete.await_count, 3)


class ScenarioTimingTests(unittest.TestCase):
    def test_delayed_single_infusion(self):
        treatment = Treatment(10, None, .5, start=1.25)
        concentration, area = drug_step(0, 0, 1, 0, 2, treatment)
        self.assertAlmostEqual(concentration, 10)
        self.assertAlmostEqual(area, 5)
        self.assertEqual(drug_step(concentration, 0, 1, 2, 4, treatment), (10, 40))

    def test_initial_dose_and_finite_fractional_repeats(self):
        treatment = Treatment(5, 3.5, .5, initial_dose=10, count=2)
        expected = {1: 10, 3: 10, 4: 15, 6: 15, 7: 15, 8: 20, 12: 20}
        concentration = 0
        for hour in range(12):
            concentration, _ = drug_step(concentration, 0, 1, hour, 1, treatment)
            if hour + 1 in expected:
                self.assertAlmostEqual(concentration, expected[hour + 1])

    def test_overlapping_initial_and_repeating_infusions(self):
        treatment = Treatment(5, 3.5, 1, initial_dose=10, initial_duration=2, start=1.5, count=1)
        calculated = drug_step(0, 2, 20, 0, 3, treatment)
        concentration, area = 0, 0
        for rate, duration in [(5, 1.5), (10, .5), (5, .5), (0, .5)]:
            concentration, segment = pk_step(concentration, 2, 20, rate, duration)
            area += segment
        self.assertAlmostEqual(calculated[0], concentration)
        self.assertAlmostEqual(calculated[1], area)
        self.assertTrue(math.isclose(20 * calculated[0] + 2 * calculated[1], 15))


class ScenarioProgressTests(unittest.IsolatedAsyncioTestCase):
    async def test_quick_mode_skips_llm_and_preserves_simulation(self):
        body = {'request': COMPARISON, 'patient': {}, 'hours': 3, 'trajectories': 2}
        with tempfile.TemporaryDirectory() as output, patch('kidney_app.app.Gateway') as gateway:
            gateway.return_value.complete = AsyncMock(return_value=plan_request(COMPARISON))
            gateway.return_value.close = AsyncMock()
            server = create_server(MODEL, output)
            async with AsyncClient(transport=ASGITransport(app=server), base_url='http://test') as client:
                stream = await client.post('/api/run/stream', json={**body, 'use_llm': False})
                stream.raise_for_status()
                first, *_, final = map(json.loads, stream.text.splitlines())
                self.assertEqual(first['type'], 'progress')
                self.assertEqual(final['type'], 'result')
                fast = final['result']
                self.assertEqual(fast['provider'], 'rules')
                self.assertIsNone(fast['llm'])
                gateway.assert_not_called()

                ordinary = await client.post('/api/run', json=body)
                ordinary.raise_for_status()
                self.assertEqual(ordinary.json()['llm'], 'qwen3.5:4b')
                gateway.return_value.complete.assert_awaited_once()
                self.assertEqual(fast['results'], ordinary.json()['results'])


class ScenarioMcpTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_tool_executes_scenarios(self):
        with tempfile.TemporaryDirectory() as output:
            server = StdioServerParameters(
                command=sys.executable,
                args=['-X', 'utf8', '-m', 'kidney_app', 'mcp', '--model', str(MODEL), '--output', output, '--provider', 'rules'],
            )
            async with stdio_client(server) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    self.assertIn('simulate_scenario', [tool.name for tool in (await session.list_tools()).tools])
                    for request in (COMPARISON, MIXED, ONCE_42, UNPUNCTUATED):
                        payload = await session.call_tool(
                            'simulate_scenario', {'request': request, 'hours': 8, 'trajectories': 2}
                        )
                        self.assertFalse(payload.isError, payload.content)
                        result = payload.structuredContent
                        self.assertEqual(result['plan'], plan_request(request))
                        self.assertEqual(len(result['results']), len(result['plan']['calls']))
                        self.assertEqual(result['results'][0]['result']['hours'][-1], 8)
                        self.assertTrue((Path(output) / result['id'] / 'runs.sqlite').is_file())
                        summary = result['interpretation']
                        first = summary['scenarios'][0]
                        if request in (COMPARISON, UNPUNCTUATED):
                            comparison = summary['comparison']
                            expected = ['dose'] if request == COMPARISON else ['dose', 'interval', 'duration']
                            self.assertEqual(comparison['changed_parameters'], expected)
                            self.assertGreater(comparison['end_median_delta']['auc24'], 0)
                            second = summary['scenarios'][1]
                            self.assertAlmostEqual(
                                comparison['aki_percentage_point_delta'],
                                100 * (second['aki_fraction'] - first['aki_fraction']),
                            )
                        elif request == MIXED:
                            self.assertIsNone(summary['comparison'])
                            self.assertEqual(first['regimen']['start'], 3.5)
                            self.assertEqual(first['regimen']['count'], 3)
                            self.assertEqual(first['regimen']['initial_duration'], .5)
                        else:
                            self.assertIsNone(summary['comparison'])
                            self.assertEqual(first['regimen']['count'], 1)
                            self.assertEqual(first['regimen']['duration'], 42)
