"""Local chat interface for structured kidney simulations."""
import argparse
import asyncio
import json
import logging
import math
import os
import time
from dataclasses import asdict
from pathlib import Path

from nicegui import run, ui

from .chat_model import OllamaError, SIMULATION_SKILL, extract_form, ollama_message, simulation_description
from .clinical import Patient, Treatment
from .model import KidneyModel
from .reporting import write_report
from .simulation import simulate

LOGGER = logging.getLogger(__name__)


def calculate(model_dir, patient, treatment, hours, trajectories):
    model = KidneyModel(model_dir)
    result = asyncio.run(simulate(model, patient, treatment, hours, trajectories, 42))
    regimen = asdict(treatment)
    source = model.info['source']
    report = write_report({
        'plan': {'status': 'execute'},
        'hours': hours,
        'model_source': source,
        'results': [{'arguments': regimen, 'result': result}],
    })
    result.update(patient=asdict(patient), treatment=regimen, model_source=source, report=report)
    return result


def chart_options(result, field, unit):
    curve = result['curves'][field]
    return {
        'animation': False,
        'color': ['#b2b2bd', '#e9e9ee', '#6366a0'],
        'tooltip': {'trigger': 'axis'},
        'grid': {'left': 58, 'right': 20, 'top': 25, 'bottom': 42},
        'xAxis': {'type': 'category', 'data': result['hours'], 'name': 'ч', 'boundaryGap': False},
        'yAxis': {'type': 'value', 'name': unit, 'scale': True, 'splitLine': {'lineStyle': {'color': '#f0f0f3'}}},
        'series': [
            {'name': '10%', 'type': 'line', 'data': curve['low'], 'symbol': 'none', 'lineStyle': {'width': 1, 'type': 'dashed'}},
            {'name': '90%', 'type': 'line', 'data': curve['high'], 'symbol': 'none', 'lineStyle': {'width': 1, 'type': 'dashed', 'color': '#b2b2bd'}},
            {'name': 'Медиана', 'type': 'line', 'data': curve['median'], 'symbol': 'none', 'lineStyle': {'width': 2.5}},
        ],
    }


CSS = '''

* { box-sizing: border-box; }
html, body { height: 100%; overflow: hidden; }
body { color: #242424; background: #fff; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; font-size: 14px; }
.nicegui-content { padding: 0; gap: 0; }
.shell { display: flex; width: 100%; height: 100dvh; overflow: hidden; }
.side { width: 230px; flex-shrink: 0; background: #fafafa; border-right: 1px solid #ededed; padding: 24px 12px; display: flex; flex-direction: column; gap: 24px; }
.brand { padding: 0 12px; font-size: 25px; line-height: 34px; font-weight: 750; letter-spacing: -1.5px; }
.side .q-btn { min-height: 36px; border-radius: 7px; padding: 7px 12px; justify-content: flex-start; font-size: 13px; font-weight: 400; }
.side .q-btn__content { gap: 10px; }
.side .q-icon { font-size: 18px; }
.side .q-btn:hover { background: #ededed; }
.history { width: 100%; gap: 3px; }
.history .q-btn { width: 100%; }
.history .q-btn__content { display: block; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; text-align: left; }
.history .selected { background: #ededed; }
.main { flex: 1; min-width: 0; display: flex; flex-direction: column; position: relative; }
.topbar { height: 54px; flex-shrink: 0; display: flex; align-items: center; padding: 0 18px; }
.topbar .q-btn { width: 32px; height: 32px; min-height: 32px; border-radius: 7px; color: #737373; }
.topbar .q-icon { font-size: 19px; }
.scroll { flex: 1; min-height: 0; overflow-y: auto; scrollbar-width: thin; scrollbar-color: #dedede transparent; }
.feed { width: min(820px,100%); margin: 0 auto; padding: 16px 28px 32px; gap: 24px; }
.feed > .nicegui-refreshable { width: 100%; display: flex; flex-direction: column; gap: 24px; }
.main.empty .scroll { display: flex; align-items: flex-end; overflow: hidden; }
.main.empty .feed { padding-bottom: 28px; }
.welcome { width: 100%; text-align: center; }
.welcome h1 { margin: 0; font-size: 28px; line-height: 1.3; letter-spacing: -.8px; font-weight: 550; }
.main.empty .dock { margin-bottom: max(24px, calc(50dvh - 175px)); }
.dock { width: min(820px,100%); flex-shrink: 0; margin: 0 auto; padding: 0 28px 24px; }
.composer { border: 1px solid #dedede; border-radius: 16px; padding: 9px 10px; width: 100%; gap: 4px; background: white; box-shadow: 0 2px 6px #00000003; }
.composer:focus-within { border-color: #bbb; }
.composer .q-textarea { width: 100%; }
.composer .q-field__control { padding: 0 4px; min-height: 38px!important; height: auto; }
.composer textarea { font-size: 14px; line-height: 1.5; max-height: 150px; min-height: 32px!important; padding: 6px 0!important; }
.composer-tools { width: 100%; display: flex; align-items: center; justify-content: space-between; }
.composer .q-btn { width: 30px; height: 30px; min-height: 30px; border-radius: 8px; padding: 0; }
.composer .q-icon { font-size: 19px; }
.send-button { background: #252525!important; color: white!important; }
.send-button.disabled { background: #e7e7e7!important; color: #9c9c9c!important; opacity: 1!important; }
.plus-button { color: #606060!important; }
.plus-button:hover { background: #f0f0f0; }
.q-btn:focus-visible { outline: 2px solid #999; outline-offset: 3px; }
.user-message{align-self:flex-end;background:#f3f3f5;border-radius:20px 20px 5px 20px;padding:13px 18px;font-size:14px;line-height:1.6;max-width:85%;white-space:pre-wrap}.answer{width:100%;gap:18px}.answer-name{font-size:12px;font-weight:600;color:#6b6b75;display:flex;align-items:center;gap:8px}.answer-title{font-size:21px;font-weight:600;letter-spacing:-.5px}.summary{font-size:14px;line-height:1.8;color:#555561}.metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;width:100%}.metric{border:1px solid #e8e8ed;border-radius:12px;padding:16px}.metric-value{font-size:23px;font-weight:600;letter-spacing:-.7px}.metric-label{font-size:12px;color:#8b8b94;margin-top:6px}.chart-card{border:1px solid #e8e8ed;border-radius:14px;padding:18px 12px 0;width:100%}.chart-heading{font-size:13px;font-weight:600;padding:0 10px}.chart-note{font-size:11px;color:#91919b;padding:4px 10px}.chart-grid{display:grid;grid-template-columns:1fr 1fr;gap:14px;width:100%}
.form-card{width:620px;max-width:95vw!important;border-radius:18px!important;padding:26px;gap:20px}.form-heading{font-size:20px;font-weight:600}.section-label{font-size:12px;font-weight:600;color:#898993;text-transform:uppercase;letter-spacing:.05em}.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:14px;width:100%}.form-card .q-field--outlined .q-field__control{border-radius:9px}.form-error{color:#ae3e49;background:#fff3f4;padding:12px;border-radius:9px;font-size:13px;width:100%}.error-card{background:#fff7f7;border:1px solid #f1d8da;border-radius:12px;padding:18px;width:100%}.status{border:1px solid #e8e8ed;border-radius:12px;padding:16px;width:100%;color:#777782;font-size:13px}.source-note{font-size:12px;color:#91919b;line-height:1.6}.q-focus-helper{opacity:0!important}

@media (max-width: 950px) { .chart-grid { grid-template-columns: 1fr; } }
@media (max-width: 700px) { .side { display: none; } .shell.sidebar-open .side { display: flex; position: absolute; inset: 0 auto 0 0; z-index: 20; box-shadow: 10px 0 50px #0001; } .shell.sidebar-open .topbar { padding-left: 242px; } .feed { padding: 16px 20px 24px; } .dock { padding: 0 20px 20px; } .form-grid { grid-template-columns: 1fr; } .metrics { gap: 6px; } .metric { padding: 10px; } .metric-value { font-size: 19px; } .welcome h1 { font-size: 25px; } }
@media (min-width: 701px) { .shell.sidebar-hidden .side { display: none; } }
'''


def register_page(model_dir, llm):
    @ui.page('/')
    def index():
        ui.add_css(CSS)
        ui.colors(primary='#52525d', dark='#29292f')
        chats = [{'title': 'Новый диалог', 'items': [], 'messages': []}]
        active = chats[0]
        busy = False

        def render_result(result):
            with ui.column().classes('answer'):
                ui.label('ABOM').classes('answer-name')
                ui.label('Результаты симуляции').classes('answer-title')
                ui.label(f"Режим {result['treatment']['dose']:g} мг каждые {result['treatment']['interval']:g} ч. "
                         f"Рассчитано {result['trajectories']} траекторий на {result['hours'][-1]:g} ч.").classes('summary')
                with ui.element('div').classes('metrics'):
                    for value, label in [
                        (f"{result['curves']['creatinine']['median'][-1]:.2f}", 'Креатинин, мг/дл'),
                        (f"{result['curves']['auc24']['median'][-1]:.0f}", 'AUC за окно до 24 ч, мг·ч/л'),
                        (f"{result['aki_event_fraction']:.0%}", 'Траектории с SCr-KDIGO ≥ 1'),
                    ]:
                        with ui.element('div').classes('metric'):
                            ui.label(value).classes('metric-value')
                            ui.label(label).classes('metric-label')
                with ui.element('div').classes('chart-grid'):
                    for field, title, unit in [('concentration', 'Концентрация ванкомицина', 'мг/л'), ('creatinine', 'Креатинин', 'мг/дл'), ('auc24', 'AUC за окно до 24 ч', 'мг·ч/л'), ('pressure', 'Среднее давление', 'мм рт. ст.')]:
                        with ui.element('div').classes('chart-card'):
                            ui.label(title).classes('chart-heading')
                            ui.label('Медиана и 10–90% симуляций').classes('chart-note')
                            ui.echart(chart_options(result, field, unit)).style('height:240px;width:100%')
                with ui.column().classes('w-full gap-2'):
                    ui.label('Текстовый отчёт').classes('text-base font-semibold')
                    for paragraph in result['report'].split('\n\n'):
                        line = ui.label(paragraph).classes('summary')
                        if paragraph.startswith('Вывод. '):
                            line.classes('font-semibold')
                ui.label('Клиническая валидация отсутствует. Доля SCr-KDIGO включает сохранение исходного ОПП.').classes('source-note')
                ui.button('Скачать результат', icon='download', on_click=lambda: ui.download.content(json.dumps(result, ensure_ascii=False, indent=2), 'simulation.json')).props('flat no-caps color=dark size=sm')

        @ui.refreshable
        def history():
            for chat in chats:
                if chat['items']:
                    ui.button(chat['title'], on_click=lambda c=chat: select_chat(c)).props('flat no-caps color=dark').classes('selected' if chat is active else '')

        @ui.refreshable
        def feed():
            main_panel.classes(add='empty' if not active['items'] else '', remove='empty' if active['items'] else '')
            if not active['items']:
                with ui.element('div').classes('welcome'):
                    ui.html('<h1>Чем могу помочь?</h1>', sanitize=True)
            for item in active['items']:
                if item['kind'] in ('user', 'prompt'):
                    ui.label(item['text']).classes('user-message')
                elif item['kind'] == 'result':
                    render_result(item['data'])
                elif item['kind'] == 'error':
                    with ui.column().classes('error-card'):
                        ui.label('Не удалось завершить расчёт').classes('font-medium')
                        ui.label('Проверьте параметры и повторите запуск через +.').classes('text-sm')
                        with ui.expansion('Подробности').classes('w-full text-sm'):
                            ui.label(item['text']).classes('whitespace-pre-wrap break-all')
                elif item['kind'] == 'chat_error':
                    ui.label(item['text']).classes('error-card')
                else:
                    ui.label(item['text']).classes('summary whitespace-pre-wrap')

        def select_chat(chat):
            nonlocal active
            if busy:
                ui.notify('Дождитесь завершения текущего запроса')
                return
            active = chat
            feed.refresh()
            history.refresh()

        def new_chat():
            if busy:
                ui.notify('Дождитесь завершения текущего запроса')
                return
            chat = next((item for item in chats if not item['items']), None)
            if chat is None:
                chat = {'title': 'Новый диалог', 'items': [], 'messages': []}
                chats.insert(0, chat)
            select_chat(chat)
            history.refresh()

        async def send():
            nonlocal busy
            prompt = (text.value or '').strip()
            if busy or not prompt:
                return
            busy = True
            messages = [{'role': 'system', 'content': (
                'Ты помощник проекта ABOM. Отвечай на языке пользователя. '
                'Когда пользователь просит выполнить симуляцию заданного режима, вызови инструмент расчёта. '
                'На обычный вопрос ответь текстом. Если не хватает параметров режима, задай уточняющий вопрос. '
                'Не утверждай, что расчёт выполнен, пока не получен результат. '
                'Не назначай лечение и не рекомендуй дозы конкретному пациенту.'
            )}, *active['messages'], {'role': 'user', 'content': prompt}]
            active['items'].append({'kind': 'prompt', 'text': prompt})
            if active['title'] == 'Новый диалог':
                active['title'] = prompt[:35]
            text.value = ''
            plus.disable()
            send_button.disable()
            feed.refresh()
            history.refresh()
            status_text.set_text('Ожидаем ответ Ollama…')
            status.set_visibility(True)
            try:
                answer, calls = await ollama_message(llm, messages, tools=[SIMULATION_SKILL])
                if calls:
                    result = await run_chat_simulation(calls, messages)
                    active['items'].append({'kind': 'result', 'data': result})
                    answer = result['report']
                else:
                    active['items'].append({'kind': 'assistant', 'text': answer})
                active['messages'] = [*messages[1:], {'role': 'assistant', 'content': answer}]
            except ValueError as exc:
                answer = str(exc)
                active['items'].append({'kind': 'assistant', 'text': answer})
                active['messages'] = [*messages[1:], {'role': 'assistant', 'content': answer}]
            except OllamaError as exc:
                active['items'].append({'kind': 'chat_error', 'text': str(exc)})
                if not text.value:
                    text.value = prompt
            except Exception as exc:
                LOGGER.exception('Chat simulation failed')
                active['items'].append({'kind': 'error', 'text': f'{type(exc).__name__}: {exc}'})
            finally:
                finish_request()
                feed.refresh()

        async def run_chat_simulation(calls, messages):
            scenario = simulation_description(calls, messages)
            status_text.set_text('Разбираем параметры симуляции…')
            values, notice = await extract_form(llm, scenario)
            if notice:
                raise ValueError(notice)
            dose_value = values.pop('dose')
            interval_value = values.pop('interval')
            duration_value = values.pop('duration')
            horizon = int(values.pop('hours', 24))
            count = int(values.pop('trajectories', 100))
            if not 1 <= horizon <= 48 or not 1 <= count <= 1000:
                raise ValueError('Горизонт от 1 до 48 часов, число траекторий от 1 до 1000.')
            try:
                patient = Patient(**values)
                treatment = Treatment(dose_value, interval_value, duration_value)
            except ValueError as exc:
                raise ValueError(f'Проверьте параметры пациента и режима. {exc}') from exc
            status_text.set_text('Расчёт выполняется…')
            result = await run.io_bound(calculate, model_dir, patient, treatment, horizon, count)
            if len(values) < len(result['patient']):
                result['report'] = ('Для незаданных полей пациента использован демонстрационный профиль.\n\n'
                                    + result['report'])
            return result

        def finish_request():
            nonlocal busy
            busy = False
            status.set_visibility(False)
            plus.enable()
            send_button.set_enabled(bool((text.value or '').strip()))

        with ui.element('div').classes('shell') as shell:
            with ui.element('aside').classes('side'):
                ui.label('abom').classes('brand')
                ui.button('Новый диалог', icon='o_edit', on_click=new_chat).props('flat no-caps color=dark')
                with ui.column().classes('history'):
                    history()
            with ui.element('main').classes('main empty') as main_panel:
                with ui.element('header').classes('topbar'):
                    def toggle_sidebar():
                        shell.classes(toggle='sidebar-hidden sidebar-open')
                    ui.button(icon='o_view_sidebar', on_click=toggle_sidebar).props('flat dense aria-label="Показать или скрыть панель"')
                with ui.element('div').classes('scroll'):
                    with ui.column().classes('feed'):
                        feed()
                        with ui.row().classes('status items-center') as status:
                            ui.spinner(size='18px', color='grey')
                            status_text = ui.label('Расчёт выполняется')
                        status.set_visibility(False)
                with ui.element('div').classes('dock'):
                    with ui.column().classes('composer'):
                        text = ui.textarea(placeholder='Напишите сообщение').props('borderless autogrow rows=1')
                        with ui.element('div').classes('composer-tools'):
                            with ui.button(icon='add').props('flat round dense aria-label="Выбрать скилл"').classes('plus-button') as plus:
                                with ui.menu().props('anchor="top left" self="bottom left"').classes('rounded-xl p-1'):
                                    ui.menu_item('Симуляция ванкомицина', on_click=lambda: open_form(False))
                                    ui.menu_item('Заполнить из текста', on_click=lambda: open_form(True))
                            send_button = ui.button(icon='arrow_upward', on_click=send).props('unelevated dense aria-label="Отправить"').classes('send-button')
                    send_button.bind_enabled_from(text, 'value', backward=lambda value: bool((value or '').strip()) and not busy)
                    text.on('keydown.enter', send, js_handler='(e) => { if (!e.shiftKey && !e.isComposing) { e.preventDefault(); emit(); } }')

        fields = {}
        with ui.dialog() as dialog, ui.card().classes('form-card'):
            with ui.row().classes('w-full items-center justify-between'):
                ui.label('Симуляция ванкомицина').classes('form-heading')
                ui.button(icon='close', on_click=dialog.close).props('flat round dense color=grey aria-label="Закрыть"')
            with ui.column().classes('w-full gap-2') as autofill_section:
                description = ui.textarea('Описание сценария').props('outlined autogrow maxlength=4000').classes('w-full')
                fill_button = ui.button('Заполнить форму', on_click=lambda: fill_form()).props('outline no-caps color=dark')
                fill_notice = ui.label().classes('summary').props('aria-live=polite')
            ui.label('Пациент').classes('section-label')
            with ui.element('div').classes('form-grid'):
                for key, label, default, low, high in [
                    ('age', 'Возраст, лет', 65, 18, 100), ('weight', 'Вес, кг', 80, 30, 200),
                    ('creatinine', 'Креатинин, мг/дл', 1.2, .2, 10), ('baseline', 'Исходный креатинин, мг/дл', 1, .2, 10),
                    ('pressure', 'Среднее давление, мм рт. ст.', 75, 40, 160), ('pulse', 'Пульс, уд/мин', 95, 35, 180),
                    ('concentration', 'Концентрация ванкомицина, мг/л', 0, 0, 150),
                ]:
                    fields[key] = ui.number(label, value=default, min=low, max=high).props('outlined dense hide-bottom-space').classes('w-full')
                sex = ui.select({'male': 'Мужской', 'female': 'Женский'}, label='Пол', value='male').props('outlined dense')
            ui.label('Режим и расчёт').classes('section-label')
            with ui.element('div').classes('form-grid'):
                dose = ui.number('Доза, мг', value=1000, min=0).props('outlined dense')
                interval = ui.number('Интервал, ч', value=12, min=.1).props('outlined dense')
                duration = ui.number('Инфузия, ч', value=2, min=.1).props('outlined dense')
                hours = ui.number('Горизонт, ч', value=24, min=1, max=48, step=1).props('outlined dense')
                trajectories = ui.number('Траектории', value=100, min=1, max=1000, step=1).props('outlined dense')
            error = ui.label().classes('form-error')
            error.set_visibility(False)
            with ui.row().classes('w-full justify-end gap-3'):
                ui.button('Отмена', on_click=dialog.close).props('flat no-caps color=dark')
                calculate_button = ui.button('Рассчитать', on_click=lambda: submit()).props('unelevated no-caps color=dark').classes('rounded-lg')

        numbers = {**fields, 'dose': dose, 'interval': interval, 'duration': duration,
                   'hours': hours, 'trajectories': trajectories}

        def open_form(autofill):
            error.set_visibility(False)
            autofill_section.set_visibility(autofill)
            if autofill:
                description.value = (text.value or '').strip()
                fill_notice.set_text('')
            dialog.open()

        async def fill_form():
            nonlocal busy
            scenario = (description.value or '').strip()
            if busy:
                return
            if not 1 <= len(scenario) <= 4000:
                fill_notice.set_text('Введите описание длиной от 1 до 4000 символов.')
                return
            busy = True
            fill_button.disable()
            calculate_button.disable()
            plus.disable()
            send_button.disable()
            fill_notice.set_text('Разбираем описание…')
            try:
                values, notice = await extract_form(llm, scenario)
                applied = 0
                invalid = []
                for key, value in values.items():
                    if key == 'sex':
                        sex.value = value
                    else:
                        field = numbers[key]
                        if not math.isfinite(value) or not field.min <= value <= field.max:
                            invalid.append(field.label)
                            continue
                        field.value = value
                    applied += 1
                status_message = f'Заполнено полей: {applied}. Проверьте данные.' if applied else 'Поля не заполнены.'
                if invalid:
                    status_message += ' Вне диапазона: ' + ', '.join(invalid) + '.'
                fill_notice.set_text(' '.join(filter(None, (status_message, notice))))
            finally:
                fill_button.enable()
                calculate_button.enable()
                finish_request()

        async def submit():
            nonlocal busy
            if busy:
                return
            try:
                if any(field.value is None for field in [*fields.values(), dose, interval, duration, hours, trajectories]):
                    raise ValueError('Заполните все числовые поля.')
                patient = Patient(**{key: field.value for key, field in fields.items()}, sex=sex.value)
                treatment = Treatment(dose.value, interval.value, duration.value)
                if hours.value != int(hours.value) or trajectories.value != int(trajectories.value):
                    raise ValueError('Горизонт и число траекторий должны быть целыми.')
                horizon, count = int(hours.value), int(trajectories.value)
                if not 1 <= horizon <= 48 or not 1 <= count <= 1000:
                    raise ValueError('Горизонт от 1 до 48 часов, число траекторий от 1 до 1000.')
            except (ValueError, TypeError) as exc:
                error.set_text(f'Проверьте данные. {exc}')
                error.set_visibility(True)
                return
            error.set_visibility(False)
            dialog.close()
            busy = True
            plus.disable()
            send_button.disable()
            active['title'] = f'Ванкомицин · {treatment.dose:g} мг'
            active['items'].append({'kind': 'user', 'text': f'Симуляция ванкомицина\n{treatment.dose:g} мг каждые {treatment.interval:g} ч, инфузия {treatment.duration:g} ч.\nПациент {patient.age:g} лет, {patient.weight:g} кг. Горизонт {horizon} ч.'})
            feed.refresh()
            history.refresh()
            start = time.monotonic()
            status.set_visibility(True)
            status_text.set_text('Расчёт выполняется · 0 с')
            timer = ui.timer(1, lambda: status_text.set_text(f'Расчёт выполняется · {int(time.monotonic() - start)} с'))
            try:
                result = await run.io_bound(calculate, model_dir, patient, treatment, horizon, count)
                active['items'].append({'kind': 'result', 'data': result})
            except Exception as exc:
                LOGGER.exception('Simulation failed')
                active['items'].append({'kind': 'error', 'text': f'{type(exc).__name__}: {exc}'})
            finally:
                timer.cancel()
                finish_request()
                feed.refresh()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--model', type=Path, default=Path(__file__).resolve().parents[1] / 'models' / 'demo')
    parser.add_argument('--llm', default=os.environ.get('ABOM_OLLAMA_MODEL', 'qwen3.5:4b'))
    args = parser.parse_args()
    register_page(args.model, args.llm)
    ui.run(host='127.0.0.1', port=args.port, title='ABOM', reload=False, show=False)


if __name__ == '__main__':
    main()
