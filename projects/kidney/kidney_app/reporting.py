"""Explain simulated outcomes using the values returned by the numerical model."""

from .clinical import Treatment

REGIMEN_LABELS = {
    'dose': 'доза за введение', 'interval': 'интервал между введениями',
    'duration': 'длительность инфузии', 'start': 'время первого введения указанной дозы',
    'count': 'число введений указанной дозы', 'initial_dose': 'стартовая доза',
    'initial_duration': 'длительность стартовой инфузии',
}


def interpret(results):
    scenarios = []
    for item in results:
        stats = item['result']
        treatment = Treatment(**{key: value for key, value in item['arguments'].items()
                                 if key != 'drug'})
        regimen = {
            'dose': treatment.dose, 'interval': treatment.interval, 'duration': treatment.duration,
            'start': treatment.scheduled_start, 'count': 1 if treatment.interval is None else treatment.count,
            'initial_dose': treatment.initial_dose,
            'initial_duration': (None if treatment.initial_dose is None
                                 else treatment.effective_initial_duration),
        }
        scenarios.append({
            'regimen': regimen,
            'trajectories': stats['trajectories'],
            'initial_stage': stats['initial_stage'],
            'aki_count': round(stats['aki_event_fraction'] * stats['trajectories']),
            'aki_fraction': stats['aki_event_fraction'],
            'aki_interval95': stats['monte_carlo_interval95'],
            'end': {
                field: {quantile: stats['curves'][field][quantile][-1]
                        for quantile in ('median', 'low', 'high')}
                for field in ('creatinine', 'concentration', 'auc24')
            },
        })

    comparison = None
    if len(scenarios) == 2:
        first, second = scenarios
        changed = [field for field in REGIMEN_LABELS
                   if first['regimen'][field] != second['regimen'][field]]
        comparison = {
            'changed_parameters': changed,
            'aki_percentage_point_delta': (
                (second['aki_fraction'] - first['aki_fraction']) * 100
            ),
            'end_median_delta': {
                field: values['median'] - first['end'][field]['median']
                for field, values in second['end'].items()
            },
        }
    return {'scenarios': scenarios, 'comparison': comparison}


def format_number(value, digits=1, signed=False):
    rounded = round(value, digits) or 0
    return format(rounded, f'{"+" if signed and rounded else ""}.{digits}f').replace('.', ',')


def describe_regimen(regimen):
    label = f"{regimen['dose']:g} мг"
    if regimen['interval'] is None:
        label += ' однократно'
    else:
        label += f" каждые {regimen['interval']:g} ч"
    if regimen['start']:
        start_hour = f"{regimen['start']:g}".replace('.', ',')
        label += f" начиная через {start_hour} ч после старта"
    else:
        label += ' с начала расчёта'
    if regimen['interval'] is not None and regimen['count'] is not None:
        label += f", число введений {regimen['count']}"
    if regimen['initial_dose'] is not None:
        label = (f"{regimen['initial_dose']:g} мг в начале "
                 f"(инфузия {regimen['initial_duration']:g} ч), затем {label}")
    return f"{label}. Инфузия {regimen['duration']:g} ч."


def write_report(result):
    if result['plan']['status'] != 'execute':
        return result['plan']['message']

    hours = result['hours']
    summary = result['interpretation'] if 'interpretation' in result else interpret(result['results'])
    window = min(hours, 24)
    paragraphs = []
    for index, scenario in enumerate(summary['scenarios'], 1):
        regimen = scenario['regimen']
        fraction = format_number(scenario['aki_fraction'] * 100)
        interval = '–'.join(format_number(value * 100) for value in scenario['aki_interval95'])
        end = scenario['end']
        paragraphs.extend([
            f"Сценарий {index} · {describe_regimen(regimen)}",
            f"Вывод. За {hours} ч признаки ОПП по креатинину наблюдались "
            f"в {scenario['aki_count']} из {scenario['trajectories']} траекторий "
            f"({fraction}%, 95% интервал Монте-Карло {interval}%).",
            f"Медианы на {hours}-м часу: креатинин "
            f"{format_number(end['creatinine']['median'], 2)} мг/дл, концентрация ванкомицина "
            f"{format_number(end['concentration']['median'], 2)} мг/л, "
            f"AUC за последние {window} ч {format_number(end['auc24']['median'])} мг·ч/л.",
        ])

    comparison = summary['comparison']
    if comparison is not None:
        changed = comparison['changed_parameters']
        if changed:
            parameters = 'Изменились параметры: ' + ', '.join(REGIMEN_LABELS[field] for field in changed) + '.'
        else:
            parameters = 'Параметры введения совпали.'
        delta = comparison['end_median_delta']
        pp = format_number(comparison['aki_percentage_point_delta'], signed=True)
        paragraphs.append(
            f"Вывод. Сценарий 2 относительно сценария 1. {parameters} "
            f"Разница по доле ОПП {pp} п. п., по медианам креатинина "
            f"{format_number(delta['creatinine'], 2, signed=True)} мг/дл, по концентрации "
            f"{format_number(delta['concentration'], 2, signed=True)} мг/л, по "
            f"AUC: {format_number(delta['auc24'], signed=True)} мг·ч/л."
        )

    initial_stage = summary['scenarios'][0]['initial_stage']
    if initial_stage > 0:
        paragraphs.append(
            f"На старте SCr-KDIGO {initial_stage}. В долю траекторий с признаками ОПП "
            "входят сценарии, где признаки сохранились после начала расчёта."
        )
    paragraphs.extend([
        "Интервал Монте-Карло отражает разброс из-за конечного числа траекторий. "
        "Для оценки ошибки модели нужны клинические данные.",
        f"Источник обучения: {result['model_source']['kind']}. "
        "Для подбора дозы нужны данные об эффективности лечения и клиническая валидация модели.",
    ])
    return '\n\n'.join(paragraphs)
