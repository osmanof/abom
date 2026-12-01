"""Local Ollama requests for the NiceGUI chat and form skill."""

import json
import re

import httpx
from jsonschema import ValidationError, validate

from .request import plan_request

FORM_SCHEMA = {
    'type': 'object',
    'additionalProperties': False,
    'properties': {
        **{key: {'type': 'number'} for key in (
            'age', 'weight', 'creatinine', 'baseline', 'pressure', 'pulse', 'concentration',
        )},
        'sex': {'enum': ['male', 'female']},
        'hours': {'type': 'integer'},
        'trajectories': {'type': 'integer'},
    },
}
FORM_PROMPT = '''Извлеки явно указанные параметры формы исследовательской симуляции.
Поля: age (лет), weight (кг), sex (male/female), creatinine и baseline (мг/дл, текущий и исходный креатинин отдельно),
pressure (среднее артериальное давление в мм рт. ст.), pulse (уд/мин), concentration (начальная концентрация в мг/л),
hours (горизонт симуляции в часах), trajectories (число траекторий). Не принимай интервал введения за горизонт.
Пропускай отсутствующие, неоднозначные параметры и значения в других единицах. Верни только JSON.'''
HORIZON = re.compile(r'\bгоризонт(?:\s+(?:симуляции|расч[её]та))?\s*[:=]?\s*\d+(?:[.,]\d+)?\s*(?:час(?:а|ов)?|ч)\b', re.IGNORECASE)
SIMULATION_TOOL = 'run_simulation'
SIMULATION_ARGUMENTS = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['quotes'],
    'properties': {'quotes': {
        'type': 'array', 'minItems': 1, 'maxItems': 8,
        'items': {'type': 'string', 'minLength': 1, 'maxLength': 4000},
    }},
}
SIMULATION_SKILL = {
    'type': 'function',
    'function': {
        'name': SIMULATION_TOOL,
        'description': (
            'Запускает исследовательскую симуляцию явно заданного режима ванкомицина. '
            'Вызывай при просьбе выполнить расчёт, в том числе после уточнения в диалоге. '
            'В quotes скопируй дословные фрагменты сообщений пользователя с режимом, '
            'параметрами пациента и расчёта. Используй актуальные данные. '
            'Если режим не задан полностью, уточни дозу, интервал или длительность инфузии.'
        ),
        'parameters': SIMULATION_ARGUMENTS,
    },
}


class OllamaError(RuntimeError):
    pass


async def ollama_message(model, messages, *, schema=None, tools=None):
    payload = {'model': model, 'messages': messages, 'stream': False, 'think': False}
    if schema is not None:
        payload.update(format=schema, options={'temperature': 0})
    if tools is not None:
        payload['tools'] = tools
    try:
        async with httpx.AsyncClient(timeout=90, trust_env=False) as client:
            response = await client.post('http://127.0.0.1:11434/api/chat', json=payload)
            if response.status_code == 404:
                raise OllamaError(f'В Ollama не найдена модель {model}. Загрузите её командой ollama pull {model}.')
            response.raise_for_status()
            message = response.json()['message']
            answer = message.get('content', '').strip()
            calls = message.get('tool_calls', []) if tools is not None else []
    except httpx.ConnectError as exc:
        raise OllamaError('Ollama недоступна. Запустите ollama serve и повторите отправку.') from exc
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise OllamaError('Не удалось получить ответ от Ollama. Попробуйте ещё раз.') from exc
    if not answer and not calls:
        raise OllamaError('Ollama вернула пустой ответ. Попробуйте ещё раз.')
    return answer, calls


async def ollama_reply(model, messages, schema=None):
    answer, _ = await ollama_message(model, messages, schema=schema)
    return answer


def simulation_description(calls, messages):
    try:
        if len(calls) != 1:
            raise ValueError
        function = calls[0]['function']
        if function['name'] != SIMULATION_TOOL:
            raise ValueError
        arguments = function['arguments']
        validate(arguments, SIMULATION_ARGUMENTS)
        quotes = [quote.strip() for quote in arguments['quotes']]
        sources = [message['content'] for message in messages if message['role'] == 'user']
        if any(not quote or not any(quote in source for source in sources) for quote in quotes):
            raise ValueError
        description = '\n'.join(dict.fromkeys(quotes))
        if len(description) > 4000:
            raise ValueError
    except (KeyError, TypeError, IndexError, ValueError, ValidationError) as exc:
        raise ValueError('Уточните режим прямо в сообщении: доза, интервал и длительность инфузии.') from exc
    return description


def regimen_fields(text):
    # The simulation horizon is distinct from the times in the infusion regimen.
    plan = plan_request(HORIZON.sub(' ', text).strip() or text)
    if plan['status'] != 'execute':
        return {}, plan['message']
    calls = plan['calls']
    args = calls[0]['arguments']
    supported = {'drug', 'dose', 'interval', 'duration'}
    if len(calls) != 1 or args['interval'] is None or args.keys() - supported:
        return {}, 'Форма поддерживает один периодический режим с началом в нулевой час.'
    return {key: args[key] for key in ('dose', 'interval', 'duration')}, ''


async def extract_form(model, text):
    fields, notice = regimen_fields(text)
    try:
        answer = await ollama_reply(model, [
            {'role': 'system', 'content': FORM_PROMPT},
            {'role': 'user', 'content': text},
        ], FORM_SCHEMA)
    except OllamaError as exc:
        return fields, ' '.join(filter(None, (notice, str(exc))))
    try:
        profile = json.loads(answer)
        validate(profile, FORM_SCHEMA)
    except (ValueError, ValidationError):
        message = 'Не удалось разобрать данные пациента из ответа Ollama.'
        return fields, ' '.join(filter(None, (notice, message)))
    return {**fields, **profile}, notice
