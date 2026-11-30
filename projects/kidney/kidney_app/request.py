"""Ground supported schedules in the amounts and times supplied in the request."""
import re

from .clinical import Treatment


NUMBER = r'(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,]\d+)?'
MASS_UNIT = r'(?:мг|mg|г|g)\b'
TIME_UNIT = r'(?:час\w*|ч|h|минут\w*|мин)\b'
TIME = rf'({NUMBER})\s*({TIME_UNIT})(?:\s+({NUMBER})\s*(?:минут\w*|мин)\b)?'
DOSE = re.compile(rf'({NUMBER})\s*({MASS_UNIT})')
INTERVAL = re.compile(rf'(?:кажд\w*|раз\s+в)\s*{TIME}')
DURATION = re.compile(
    rf'(?:длительность\s+(?:каждой\s+)?инфузии|инфузи[яию]|длительностью|в\s+течение)'
    rf'\s*(?:по\s*)?{TIME}'
)
START = re.compile(rf'\b(?:через|спустя|начиная\s+с)\s+{TIME}')
COUNT = re.compile(r'\bвсего\s+(\d+)\s*(введени\w*|повтор\w*|раз)\b')
ONCE = re.compile(r'\b(?:(?:1|один)\s+раз\b(?!\s+в\s*\d)|однократно\b|разово\b|в\s*начале\b|на\s+старте\b)')
THEN = re.compile(r'\b(?:затем|далее|после\s+чего)\b')
COMPARE = re.compile(r'\b(?:сравн\w*|два\s+режим\w*)\b')
SEPARATOR = re.compile(rf';|\bпротив\b|(?:\bи\b|(?<!\d),)\s*(?=(?:по\s+)?{NUMBER}\s*{MASS_UNIT})')
SHARED = re.compile(r'\bдля\s+обоих\b')


def stop(status, message):
    return {'status': status, 'message': message, 'calls': []}


class MissingParameter(ValueError):
    pass


def number(value):
    return float(''.join(value.split()).replace(',', '.'))


def parameter(pattern, text, label):
    matches = pattern.findall(text)
    if len(matches) > 1:
        raise ValueError(f'Укажите однозначно {label} для каждого введения или режима.')
    if not matches:
        return None
    value, unit, *minutes = matches[0]
    result = number(value)
    if pattern is DOSE:
        return result * 1000 if unit in ('г', 'g') else result
    extra_minutes = number(minutes[0]) if minutes[0] else 0
    if minutes[0] and unit.startswith('мин'):
        raise ValueError(f'Укажите {label} в минутах или в часах с минутами.')
    return result / 60 if unit.startswith('мин') else result + extra_minutes / 60


def scenario(text, shared_duration=None, shared_interval=None):
    phases = THEN.split(text)
    if len(phases) > 2:
        raise ValueError('Укажите один старт и не более одного режима повторов.')
    repeat = phases[-1]
    dose = parameter(DOSE, repeat, 'дозу')
    interval = parameter(INTERVAL, repeat, 'интервал')
    duration = parameter(DURATION, repeat, 'длительность инфузии')
    start = parameter(START, repeat, 'начало введения')
    counts = COUNT.findall(repeat)
    if len(counts) > 1:
        raise ValueError('Укажите одно число введений.')
    if not counts and re.search(r'\bвсего\s+\d', repeat):
        raise ValueError('Укажите целое число введений или повторов.')
    if start is None and re.search(r'\b(?:через|спустя|начиная\s+с)\b', repeat):
        raise MissingParameter('Укажите время начала введения в часах или минутах.')
    once_marker = ONCE.search(COUNT.sub('', repeat))
    initial = {}

    if len(phases) == 2:
        first = phases[0]
        if not ONCE.search(first) or INTERVAL.search(first) or once_marker or START.search(first) or COUNT.search(first):
            raise ValueError('Перед «затем» укажите однократное введение в начале сценария.')
        initial_dose = parameter(DOSE, first, 'стартовую дозу')
        initial_duration = parameter(DURATION, first, 'длительность стартовой инфузии')
        if initial_dose is None:
            raise MissingParameter('Укажите стартовую дозу с единицей мг или г.')
        initial = {'initial_dose': initial_dose}
        if initial_duration is not None:
            initial['initial_duration'] = initial_duration

    once = not initial and bool(once_marker)
    if start is not None and re.search(r'\b(?:в\s*начале|на\s+старте)\b', repeat):
        raise ValueError('Укажите один момент начала введения.')
    if interval is None and not once:
        interval = shared_interval
    if once and interval is not None:
        raise ValueError('Для однократного введения уберите интервал или укажите отдельные повторы после «затем».')
    if dose is None:
        label = 'дозу повторов' if initial else 'дозу'
        raise MissingParameter(f'Укажите {label} с единицей мг или г.')
    if not once and interval is None:
        raise MissingParameter('Укажите интервал между введениями или напишите, что введение однократное.')
    if duration is None:
        duration = shared_duration
    if duration is None:
        raise MissingParameter('Укажите длительность инфузии.')

    schedule = dict(initial)
    if start is not None:
        schedule['start'] = start
    if counts:
        count, unit = counts[0]
        count = int(count) - int(bool(initial) and not unit.startswith('повтор'))
        if not once or count != 1:
            schedule['count'] = count
    try:
        Treatment(dose, interval, duration, **schedule)
    except ValueError as exc:
        raise ValueError('Проверьте дозы, время начала, длительность, интервал и число повторов.') from exc
    return {'drug': 'vancomycin', 'dose': dose, 'interval': interval, 'duration': duration, **schedule}


def plan_request(request):
    if not isinstance(request, str) or not 1 <= len(request) <= 4000:
        raise ValueError('Request must contain 1–4000 characters')
    text = request.lower().replace('ё', 'е')
    if re.search(r'подбер|подобра|оптималь|рекоменд|назнач|безопасн\w*\s+доз', text):
        return stop(
            'reject',
            'Для выбора дозы нужны данные об эффективности лечения. '
            'Для сравнения в симуляции укажите дозу, расписание введений и длительность инфузии для каждого режима.',
        )
    if 'ванкомицин' not in text and 'vancomycin' not in text:
        return stop('reject', 'Поддерживается только исследовательская симуляция ванкомицина.')
    if re.search(r'цефтриаксон|меропенем|гентамицин|фуросемид|диализ|вазопрессор', text):
        return stop('reject', 'Запрос содержит вмешательство, которое эта модель не поддерживает.')
    if re.search(r'[-−]\s*\d', text):
        return stop('reject', 'Отрицательные параметры не поддерживаются.')
    try:
        if COMPARE.search(text):
            regimen_text, *shared = SHARED.split(text, maxsplit=1)
            regimens = SEPARATOR.split(regimen_text)
            if len(regimens) != 2:
                raise ValueError('Для сравнения укажите два режима и разделите их точкой с запятой.')
            shared_duration = parameter(DURATION, shared[0], 'общую длительность инфузии') if shared else None
            shared_interval = parameter(INTERVAL, shared[0], 'общий интервал') if shared else None
            if not shared and not THEN.search(regimens[1]):
                # Preserve the compact form “1000 мг и 1500 мг каждые 12 ч, инфузия 2 ч”.
                if not DURATION.search(regimens[0]):
                    shared_duration = parameter(DURATION, regimens[1], 'длительность инфузии')
                if not INTERVAL.search(regimens[0]) and not ONCE.search(regimens[0]):
                    shared_interval = parameter(INTERVAL, regimens[1], 'интервал')
            arguments = [scenario(regimen, shared_duration, shared_interval) for regimen in regimens]
        else:
            arguments = [scenario(text)]
    except MissingParameter as exc:
        return stop('request_missing_data', str(exc))
    except ValueError as exc:
        return stop('reject', str(exc))

    return {'status': 'execute', 'message': 'Режимы введения разобраны.' if len(arguments) == 2 else 'Режим введения разобран.',
            'calls': [{'tool': 'simulate', 'arguments': args} for args in arguments]}


def validate_plan(plan, request, context):
    expected = plan_request(request)
    if expected['status'] != 'execute':
        return expected
    if plan['status'] == 'execute' and plan['calls'] != expected['calls']:
        return stop('reject', 'План языковой модели не совпал с явно заданным режимом. Уточните формулировку.')
    return plan
