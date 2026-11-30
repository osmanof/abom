"""Ground schedules in the amounts, units and timing stated in the request."""
import re
import unicodedata

from .clinical import Treatment


NUMBER = r'(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,]\d+)?'
NUMBER_START = r'(?<!\w)(?<!\d[.,])'
MASS_UNIT = r'(?:мг|mg|г|g|(?:милли)?грамм(?:а|ов|ы)?|(?:milli)?grams?)\b'
MINUTES = r'(?:минут(?:а|у|ы)?|мин|minutes?|mins?)\b'
DAYS = r'(?:сут(?:ки|ок)?|день|дня|дней|days?)\b'
TIME_UNIT = rf'(?:час(?:а|ов)?|ч|h|hrs?|hours?)\b|{MINUTES}|{DAYS}'
TIME = rf'{NUMBER_START}({NUMBER})\s*({TIME_UNIT})(?:(?:\s+|\.\s*)(?:и\s+)?({NUMBER})\s*{MINUTES}(?!\s+на\s+(?:инфузию|дозу)))?'
DOSE = re.compile(rf'{NUMBER_START}({NUMBER})\s*({MASS_UNIT})')
TIME_VALUE = re.compile(TIME)
INTERVAL = re.compile(
    rf'\b(?:кажд\w*|раз\s+в|every|с\s+интервалом|периодичностью|'
    rf'(?:интервал(?:ом)?|пауза)\s+между\s+(?:введениями|дозами)|интервал)'
    rf'\s*[:–—]?\s*(?:в\s+)?{TIME}'
)
INTERVAL_AFTER = re.compile(rf'{TIME}\s+(?:между\s+(?:дозами|введениями|инфузиями)|интервал)\b')
DURATION = re.compile(
    rf'\b(?:длительнос(?:ть|тью)\s+(?:(?:каждой|первой)\s+)?(?:инфузии|введения)|'
    rf'инфузи[яию]|длительностью|капать|капельница|(?:ввод\w*|введени\w*)\s+(?:за|в\s+течение)|'
    rf'(?:кажд\w+\s+)?(?:дозу|введение)\s+(?:длится\s+|проводить\s+)?(?:за|по)|infusion(?:\s+over)?)'
    rf'\s*[:–—-]?\s*(?:(?:по|за|на|длится|длительностью|в\s+течение|over|for)\s+)*{TIME}'
)
DURATION_AFTER = re.compile(rf'{TIME}\s+(?:на\s+инфузию|длительность\s+инфузии|на\s+дозу)\b')
START = re.compile(rf'\b(?:через|спустя|начиная\s+с|со\s+сдвигом\s+на|after)\s+{TIME}')
COUNT = re.compile(
    r'\b(?:всего\s+(\d+)\s*(введени\w*|повтор\w*|раз\w*)|'
    r'(?:повторить|повтори|повторяем)\s+(\d+)\s+раз\w*)\b'
)
AT_START = re.compile(
    r'\b(?:сначала|в\s*начале|на\s+старте|стартов\w+\s+доз\w*|нагрузоч\w+\s+доз\w*|'
    r'перв(?:ая|ую|ое)\s+(?:доз\w+|введение)|в\s+нулев\w+\s+час\w*)\b'
)
ONCE = re.compile(r'\b(?:(?:1|один)\s+раз\b(?!\s+в\b)|однократно|разово|однократн\w+|once)\b')
THEN = re.compile(r'\b(?:затем|потом|дальше|далее|после\s+(?:чего|этого)|поддерживающ\w+\s+доз\w*|then)\b')
COMPARE = re.compile(r'\b(?:сравн\w*|сопостав\w*|разниц\w*\s+между|отлича\w*|два\s+(?:режим\w*|вариант\w*|сценари\w*)|против|vs|versus|compare)\b')
CASE_LABEL = re.compile(
    r'\b(?:(?:в\s+)?(?:перв\w+|втор\w+)\s+(?:режим\w*|вариант\w*|сценари\w*|случа\w*)|'
    r'(?:режим|вариант|сценарий)\s*(?:№\s*)?[12]\b|(?:в|во)\s+(?:первом|втором))\b|'
    r'\b(?:первый|второй)\s*[:–—)]|'
    r'(?m:^[ \t]*[12](?:[):]|\.(?!\d))\s*)'
)
SEPARATOR = re.compile(r'\b(?:и\s+(?:сравни\w*\s+)?с|и|а|или|либо|против|vs|versus|and)\b[ \t]*[.,:]?|[;\n]+|(?<!\d)[.,/]|[–—]')
SHARED = re.compile(r'\b(?:(?:для|в|у)\s+обоих|для\s+каждого\s+(?:варианта|режима|сценария)|об[ае]\s+(?:вариант\w*|режим\w*|инфузи\w*)|в\s+обоих\s+случаях)\b')
PAIRED_DOSES = re.compile(rf'({NUMBER})(\s*(?:\b(?:и|или|против|vs)\b|/)\s*)({NUMBER})\s*({MASS_UNIT})')
WORD_NUMBERS = {
    'ноль': 0, 'один': 1, 'одна': 1, 'одну': 1, 'два': 2, 'две': 2, 'три': 3,
    'четыре': 4, 'пять': 5, 'шесть': 6, 'семь': 7, 'восемь': 8, 'девять': 9,
    'десять': 10, 'одиннадцать': 11, 'двенадцать': 12, 'тринадцать': 13,
    'четырнадцать': 14, 'пятнадцать': 15, 'шестнадцать': 16, 'семнадцать': 17,
    'восемнадцать': 18, 'девятнадцать': 19, 'двадцать': 20, 'тридцать': 30,
    'сорок': 40, 'пятьдесят': 50, 'шестьдесят': 60, 'семьдесят': 70, 'восемьдесят': 80, 'девяносто': 90,
    'сто': 100, 'двести': 200, 'триста': 300, 'четыреста': 400, 'пятьсот': 500, 'шестьсот': 600,
    'семьсот': 700, 'восемьсот': 800, 'девятьсот': 900, 'тысяча': 1000, 'тысячи': 1000, 'тысяч': 1000,
    'полтора': 1.5, 'полторы': 1.5,
}
WORD_NUMBER = rf"(?:{'|'.join(WORD_NUMBERS)})\b"
WORD_QUANTITY = re.compile(rf"\b{WORD_NUMBER}(?:[ \t]+{WORD_NUMBER})*(?=\s+(?:{MASS_UNIT}|{TIME_UNIT}|раз(?:а)?\b|повтор\w*\b|введений\b))")
HALF_QUANTITY = re.compile(rf"\b(\d+|{WORD_NUMBER})\s+с\s+половиной(?=\s+(?:{MASS_UNIT}|{TIME_UNIT}))")
UNIT_WITHOUT_NUMBER = re.compile(
    r'\b((?:кажд(?:ый|ую|ые)|раз\s+в|через|спустя|инфузия\s+длится|'
    r'инфузия|капать\s+за|вводить\s+за)\s+)(час|минуту|сутки|день)\b'
)


def stop(status, message):
    return {'status': status, 'message': message, 'calls': []}


class MissingParameter(ValueError):
    pass


def numeric_words(match):
    values = [WORD_NUMBERS[word] for word in match[0].split()]
    if len(values) > 1 and values[1] == 1000 and 1 <= values[0] <= 999:
        values = [values[0] * 1000, *values[2:]]
    if len(values) == 1 or all(left > right and right > 0 for left, right in zip(values, values[1:])):
        return str(sum(values))
    return match[0]


def normalize(request):
    text = unicodedata.normalize('NFKC', request).lower().replace('ё', 'е')
    text = re.sub(r'\bполчаса\b', '30 минут', text)
    text = re.sub(r'\bчерез\s+(?=кажд\w*\b)', '', text)
    text = HALF_QUANTITY.sub(lambda match: f'{WORD_NUMBERS.get(match[1], match[1])}.5', text)
    text = WORD_QUANTITY.sub(numeric_words, text)
    return UNIT_WITHOUT_NUMBER.sub(r'\g<1>1 \g<2>', text)


def number(value):
    return float(''.join(value.split()).replace(',', '.'))


def dose_value(value, unit):
    return number(value) * (1000 if unit in ('г', 'g') or unit.startswith(('грамм', 'gram')) else 1)


def time_value(match):
    value, unit, minutes = match.groups()
    amount = number(value)
    if re.fullmatch(MINUTES, unit):
        if minutes:
            raise ValueError('Укажите время в минутах или в часах с минутами.')
        return amount / 60
    if re.fullmatch(DAYS, unit):
        if minutes:
            raise ValueError('Укажите длительность в сутках или в часах.')
        return amount * 24
    return amount + (number(minutes) / 60 if minutes else 0)


def parameter_matches(pattern, text):
    forms = {INTERVAL: (INTERVAL, INTERVAL_AFTER), DURATION: (DURATION, DURATION_AFTER)}
    # A time surrounded by equivalent cues still occupies a single position.
    return {match.span(1): match for form in forms.get(pattern, (pattern,)) for match in form.finditer(text)}


def parameter(pattern, text, label):
    matches = parameter_matches(pattern, text)
    if len(matches) > 1:
        raise ValueError(f'Укажите однозначно {label} для каждого введения или режима.')
    if not matches:
        return None
    match = next(iter(matches.values()))
    if pattern is DOSE:
        return dose_value(*match.groups())
    return time_value(match)


def global_parameters(text):
    shared = SHARED.search(text)
    if not shared:
        return text, None, None
    tail = text[shared.end():]
    next_dose = DOSE.search(tail)
    end = shared.end() + (next_dose.start() if next_dose else len(tail))
    if next_dose:
        # A shared clause before the schedules ends at its own punctuation.
        boundary = re.search(r'[:;\n]|(?<!\d)\.(?!\d)', tail[:next_dose.start()])
        if boundary:
            end = shared.end() + boundary.start()
        else:
            return text, None, None
    clause = text[shared.end():end]
    if COUNT.search(clause) or START.search(clause):
        raise MissingParameter('Укажите число введений и время начала отдельно для каждого режима.')
    duration = parameter(DURATION, clause, 'общую длительность инфузии')
    interval = parameter(INTERVAL, clause, 'общий интервал')
    if duration is None and interval is None:
        return text, None, None
    known_times = set(parameter_matches(DURATION, clause)) | set(parameter_matches(INTERVAL, clause))
    if known_times != {match.span(1) for match in TIME_VALUE.finditer(clause)}:
        raise MissingParameter('Уточните, какие параметры относятся сразу ко всем введениям.')
    return text[:shared.start()] + ' ' + text[end:], duration, interval


def phases_of(text):
    doses = list(DOSE.finditer(text))
    if len(doses) < 2:
        return THEN.split(text)
    if len(doses) == 2:
        first, second = doses
        between = text[first.end():second.start()]
        change = THEN.search(between)
        if change:
            return [text[:first.end() + change.start()], text[first.end() + change.end():]]
        if AT_START.search(text[:second.start()]) and not INTERVAL.search(text[:first.end()]):
            cadence = INTERVAL.search(between)
            pivot = first.end() + cadence.start() if cadence else second.start()
            if cadence or INTERVAL.search(text[second.end():]):
                return [text[:pivot], text[pivot:]]
    return [text]


def scenario(text, shared_duration=None, shared_interval=None):
    phases = phases_of(text)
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
    if not counts and re.search(r'\b(?:всего|повторить|повтори)\s+\d', repeat):
        raise ValueError('Укажите целое число введений или повторов.')
    if start is None and re.search(r'\b(?:через|спустя|начиная\s+с)\b', repeat):
        raise MissingParameter('Укажите время начала введения в часах или минутах.')
    once_text = COUNT.sub('', repeat)
    once_marker = ONCE.search(once_text) or AT_START.search(once_text)
    initial = {}

    if len(phases) == 2:
        first = phases[0]
        if not (ONCE.search(first) or AT_START.search(first)) or parameter_matches(INTERVAL, first) or once_marker or START.search(first) or COUNT.search(first):
            raise MissingParameter('Укажите, какая доза вводится в начале, а какая повторяется.')
        initial_dose = parameter(DOSE, first, 'стартовую дозу')
        initial_duration = parameter(DURATION, first, 'длительность стартовой инфузии')
        if initial_dose is None:
            raise MissingParameter('Укажите стартовую дозу с единицей мг или г.')
        initial = {'initial_dose': initial_dose}
        if initial_duration is not None:
            initial['initial_duration'] = initial_duration

    once = not initial and bool(ONCE.search(once_text) or (interval is None and AT_START.search(once_text)))
    if start is not None and re.search(r'\b(?:в\s*начале|на\s+старте)\b', repeat):
        raise ValueError('Укажите один момент начала введения.')
    if interval is None and not once:
        interval = shared_interval
    if once and interval is not None:
        raise ValueError('Для однократного введения уберите интервал или укажите отдельные повторы после «затем».')
    if dose is None:
        if initial and re.search(r'\b(?:ту\s+же\s+доз\w*|столько\s+же|та\s+же\s+доз\w*)\b', repeat):
            dose = initial['initial_dose']
        else:
            label = 'дозу повторов' if initial else 'дозу'
            raise MissingParameter(f'Укажите {label} с единицей мг или г.')
    if not once and interval is None:
        raise MissingParameter('Укажите интервал между введениями или напишите, что введение однократное.')
    if duration is None:
        duration = shared_duration
    if duration is None:
        raise MissingParameter('Укажите длительность инфузии.')
    time_positions = [position for pattern in (INTERVAL, DURATION, START) for position in parameter_matches(pattern, text)]
    if len(time_positions) != len(set(time_positions)) or set(time_positions) != {match.span(1) for match in TIME_VALUE.finditer(text)}:
        raise MissingParameter('Уточните, какое время задаёт интервал, длительность инфузии или начало введения.')

    schedule = dict(initial)
    if start is not None:
        schedule['start'] = start
    if counts:
        count, unit, repeats = counts[0]
        if repeats:
            count, unit = repeats, 'повторов'
        count = int(count) - int(bool(initial) and not unit.startswith('повтор'))
        if not once or count != 1:
            schedule['count'] = count
    try:
        Treatment(dose, interval, duration, **schedule)
    except ValueError as exc:
        raise ValueError('Проверьте дозы, время начала, длительность, интервал и число повторов.') from exc
    return {'drug': 'vancomycin', 'dose': dose, 'interval': interval, 'duration': duration, **schedule}


def comparison_pair(left, right, shared_duration, shared_interval, labeled):
    first_duration = parameter(DURATION, left, 'длительность первой инфузии') if len(phases_of(left)) == 1 else None
    if shared_duration is None and first_duration is None and not labeled and len(phases_of(right)) == 1:
        # In a compact comparison, the sole trailing infusion duration applies to both.
        shared_duration = parameter(DURATION, right, 'длительность инфузии')
    if shared_interval is None and not labeled and len(phases_of(right)) == 1:
        if not (INTERVAL.search(left) or INTERVAL_AFTER.search(left) or ONCE.search(left) or AT_START.search(left)):
            shared_interval = parameter(INTERVAL, right, 'интервал')
    return [scenario(side, shared_duration, shared_interval) for side in (left, right)]


def compare_scenarios(text, labels):
    text = PAIRED_DOSES.sub(lambda m: f'{m[1]} {m[4]}{m[2]}{m[3]} {m[4]}', text)
    text, duration, interval = global_parameters(text)
    doses = list(DOSE.finditer(text))
    if len(labels) > 2 or len(doses) > 4:
        raise MissingParameter('Для одного сравнения укажите два режима введения.')
    labels = list(CASE_LABEL.finditer(text))
    if len(labels) == 2:
        split = labels[1].start()
        return comparison_pair(text[:split], text[split:], duration, interval, labeled=True)
    if len(labels) == 1 and re.search(r'втор|2\b', labels[0][0]) and DOSE.search(text[:labels[0].start()]):
        split = labels[0].start()
        return comparison_pair(text[:split], text[split:], duration, interval, labeled=True)
    if len(doses) < 2:
        raise MissingParameter('Укажите две дозы или опишите оба режима введения.')

    # Try clause boundaries first. Dose positions also support prose without separators.
    punctuated = []
    adjacent = []
    for left_dose, right_dose in zip(doses, doses[1:]):
        start, end = left_dose.end(), right_dose.start()
        middle = text[start:end]
        punctuated.extend(start + match.end() for match in SEPARATOR.finditer(middle))
        cadence = INTERVAL.search(middle)
        adjacent.append(start + cadence.start() if cadence and INTERVAL.search(text[:start]) and not INTERVAL.search(text[end:]) else end)

    for positions in (punctuated, adjacent):
        alternatives = []
        for split in positions:
            try:
                result = comparison_pair(text[:split], text[split:], duration, interval, labeled=False)
            except ValueError:
                continue
            if result not in alternatives:
                alternatives.append(result)
        if len(alternatives) == 1:
            return alternatives[0]
        if len(alternatives) > 1:
            break
    raise MissingParameter('Уточните, к какому режиму относятся дозы, интервалы и длительность инфузии.')


def unsupported_request(text, require_drug_name=True):
    if re.search(r'\b(?:не\s+(?:симулируй\w*|сравни\w*|запускай\w*|рассчитывай\w*|вводи\w*))\b', text):
        return stop('reject', 'Для расчёта укажите режим, который нужно симулировать.')
    if re.search(r'подбер|подобра|оптималь|рекоменд|назнач|безопасн\w*\s+доз', text):
        return stop(
            'reject',
            'Для выбора дозы нужны данные об эффективности лечения. '
            'Для сравнения в симуляции укажите дозу, расписание введений и длительность инфузии для каждого режима.',
        )
    if require_drug_name and 'ванкомицин' not in text and 'vancomycin' not in text:
        return stop('reject', 'Поддерживается только исследовательская симуляция ванкомицина.')
    if re.search(r'цефтриаксон|меропенем|гентамицин|фуросемид|диализ|вазопрессор', text):
        return stop('reject', 'Запрос содержит вмешательство, которое эта модель не поддерживает.')
    if re.search(r'(?:-\d|−\s*\d|(?:^|[,;:(])\s*-\s+\d)', text):
        return stop('reject', 'Отрицательные параметры не поддерживаются.')
    if re.search(rf'{MASS_UNIT}\s*(?:/|на\s+|per\s+)\s*(?:кг|kg|л|l|ч|h|мин)\b', text):
        return stop('reject', 'Укажите полную дозу в мг или г для каждого введения.')
    if re.search(r'внутримышеч|перораль|струйн|болюс|подкожн', text):
        return stop('reject', 'В этой симуляции поддерживается введение инфузией.')


def plan_request(request):
    if not isinstance(request, str) or not 1 <= len(request) <= 4000:
        raise ValueError('Request must contain 1–4000 characters')
    text = normalize(request)
    scope = unsupported_request(text)
    if scope:
        return scope
    try:
        labels = list(CASE_LABEL.finditer(text))
        alternatives = re.search(r'\b(?:или|либо)\b', text) and len(DOSE.findall(text)) == 2 and not THEN.search(text)
        if COMPARE.search(text) or len(labels) >= 2 or alternatives:
            arguments = compare_scenarios(text, labels)
        else:
            text, duration, interval = global_parameters(text)
            arguments = [scenario(text, duration, interval)]
    except MissingParameter as exc:
        return stop('request_missing_data', str(exc))
    except ValueError as exc:
        return stop('reject', str(exc))

    return {'status': 'execute', 'message': 'Режимы введения разобраны.' if len(arguments) == 2 else 'Режим введения разобран.',
            'calls': [{'tool': 'simulate', 'arguments': args} for args in arguments]}


def validate_plan(plan, request, context):
    expected = plan_request(request)
    if expected['status'] == plan['status'] == 'execute' and plan['calls'] == expected['calls']:
        return plan
    return expected


def grounded_plan(plan, request):
    """Check executable plans without requiring a matching offline interpretation."""
    if plan['status'] != 'execute':
        return plan
    text = normalize(request)
    scope = unsupported_request(text, require_drug_name=False)
    if scope:
        return scope

    # Compare explicitly recognizable dose values, not the parser's chosen schedule.
    # Other expressions can still be resolved by the model.
    text = PAIRED_DOSES.sub(lambda m: f'{m[1]} {m[4]}{m[2]}{m[3]} {m[4]}', text)
    stated_doses = {dose_value(amount, unit) for amount, unit in DOSE.findall(text)}
    extracted_doses = set()
    calls = []
    for call in plan['calls']:
        args = dict(call['arguments'])
        if 'count' in args:
            # JSON Schema also considers 3.0 an integer.
            args['count'] = int(args['count'])
        Treatment(**{key: value for key, value in args.items() if key != 'drug'})
        extracted_doses.add(args['dose'])
        if 'initial_dose' in args:
            extracted_doses.add(args['initial_dose'])
        calls.append({'tool': call['tool'], 'arguments': args})
    if (stated_doses and extracted_doses != stated_doses) or not re.search(r'\d', text):
        raise MissingParameter('Уточните, какие дозы относятся к каждому режиму.')
    return {**plan, 'calls': calls}
