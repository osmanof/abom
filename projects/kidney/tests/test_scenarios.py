import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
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


def arguments(dose, interval, duration, **schedule):
    return dict(drug='vancomycin', dose=dose, interval=interval, duration=duration, **schedule)


class ScenarioRequestTests(unittest.TestCase):
    def test_supported_scenarios(self):
        cases = [
            (COMPARISON, [arguments(1000, 12, 2), arguments(1500, 12, 2)]),
            ('Ванкомицин 10 мг 1 раз вначале, инфузия 30 минут.', [arguments(10, None, .5)]),
            ('Ванкомицин однократно 10 mg, длительностью 0.5 ч.', [arguments(10, None, .5)]),
            ('Ванкомицин 10 мг разово через 2 часа, инфузия 30 мин.', [arguments(10, None, .5, start=2)]),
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
            ('Ванкомицин 10 мг однократно через 2 дня, инфузия 30 минут.', 'request_missing_data'),
            ('Ванкомицин 10 мг однократно в начале, затем 5 мг каждые 3,5 часа.', 'request_missing_data'),
            ('Ванкомицин 10 мг однократно каждые 3,5 часа, инфузия 30 минут.', 'reject'),
            ('Ванкомицин 10 мг однократно в начале через 2 часа, инфузия 30 минут.', 'reject'),
            ('Ванкомицин 10 мг каждые 4 часа, инфузия 30 минут, всего 0 введений.', 'reject'),
            ('Ванкомицин 10 мг каждые 4 часа, инфузия 30 минут, всего 2,5 введения.', 'reject'),
            ('Ванкомицин 10 мг каждые 4 часа, инфузия 0 минут.', 'reject'),
            ('Ванкомицин -10 мг каждые 4 часа, инфузия 1 час.', 'reject'),
            ('Ванкомицин 10 мг однократно, инфузия 1 час, и 15 мг каждые 2 часа.', 'reject'),
            ('Сравни ванкомицин и диализ.', 'reject'),
        ]
        for request, expected in cases:
            with self.subTest(request=request):
                plan = plan_request(request)
                self.assertEqual(plan['status'], expected, plan)
                self.assertEqual(plan['calls'], [])

    def test_model_cannot_change_schedule(self):
        for field, value in [('interval', 4), ('initial_dose', 11), ('count', 4), ('start', 2)]:
            with self.subTest(field=field):
                plan = plan_request(MIXED)
                plan['calls'][0]['arguments'][field] = value
                self.assertEqual(validate_plan(plan, MIXED, {})['status'], 'reject')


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


class ScenarioWebTests(unittest.TestCase):
    def test_quick_mode_skips_llm_and_preserves_simulation(self):
        model = Path(__file__).resolve().parents[1] / 'models' / 'demo'
        body = {'request': COMPARISON, 'patient': {}, 'hours': 3, 'trajectories': 2}
        with tempfile.TemporaryDirectory() as output, patch('kidney_app.app.Gateway') as gateway:
            gateway.return_value.complete = AsyncMock(return_value=plan_request(COMPARISON))
            gateway.return_value.close = AsyncMock()
            with TestClient(create_server(model, output)) as client:
                stream = client.post('/api/run/stream', json={**body, 'use_llm': False})
                stream.raise_for_status()
                first, *_, final = map(json.loads, stream.text.splitlines())
                self.assertEqual(first['type'], 'progress')
                self.assertEqual(final['type'], 'result')
                fast = final['result']
                self.assertEqual(fast['provider'], 'rules')
                self.assertIsNone(fast['llm'])
                gateway.assert_not_called()

                ordinary = client.post('/api/run', json=body)
                ordinary.raise_for_status()
                self.assertEqual(ordinary.json()['llm'], 'qwen3.5:4b')
                gateway.return_value.complete.assert_awaited_once()
                self.assertEqual(fast['results'], ordinary.json()['results'])


class ScenarioMcpTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_tool_executes_scenarios(self):
        model = Path(__file__).resolve().parents[1] / 'models' / 'demo'
        with tempfile.TemporaryDirectory() as output:
            server = StdioServerParameters(
                command=sys.executable,
                args=['-X', 'utf8', '-m', 'kidney_app', 'mcp', '--model', str(model), '--output', output],
            )
            async with stdio_client(server) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    self.assertIn('simulate_scenario', [tool.name for tool in (await session.list_tools()).tools])
                    for request in (COMPARISON, MIXED):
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
                        if request == COMPARISON:
                            comparison = summary['comparison']
                            self.assertEqual(comparison['changed_parameters'], ['dose'])
                            self.assertGreater(comparison['end_median_delta']['auc24'], 0)
                            second = summary['scenarios'][1]
                            self.assertAlmostEqual(
                                comparison['aki_percentage_point_delta'],
                                100 * (second['aki_fraction'] - first['aki_fraction']),
                            )
                        else:
                            self.assertIsNone(summary['comparison'])
                            self.assertEqual(first['regimen']['start'], 3.5)
                            self.assertEqual(first['regimen']['count'], 3)
                            self.assertEqual(first['regimen']['initial_duration'], .5)
