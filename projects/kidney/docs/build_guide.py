"""Document build dependency: python-docx; use the bundled document runtime."""
from pathlib import Path
import json
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
ROOT=Path(__file__).resolve().parents[1]
info=json.loads((ROOT/'models/demo/model.json').read_text());metrics=info['metrics']
live=json.loads((ROOT/'runs/live-checks.json').read_text())
D=Document();section=D.sections[0];section.page_width=Inches(8.5);section.page_height=Inches(11)
section.top_margin=section.bottom_margin=Inches(.8);section.left_margin=section.right_margin=Inches(.85)
for style in D.styles:
 if style.type in (1,2):
  style.font.name='Times New Roman';style.font.color.rgb=RGBColor(0,0,0)
 for border in list(style.element.iter(qn('w:pBdr'))):border.getparent().remove(border)
style=D.styles['Normal'];style.font.size=Pt(11.5);style.paragraph_format.line_spacing=1.1;style.paragraph_format.space_after=Pt(8)
for name,size in [('Title',27),('Heading 1',20),('Heading 2',14)]:
 D.styles[name].font.size=Pt(size);D.styles[name].paragraph_format.space_after=Pt(10)
D.styles['Caption'].font.size=Pt(10);D.styles['Caption'].font.bold=False;D.styles['Caption'].font.italic=False
foot=section.footer.paragraphs[0];foot.alignment=WD_ALIGN_PARAGRAPH.RIGHT;foot.add_run('Почка · руководство · ').font.size=Pt(10)
f=OxmlElement('w:fldSimple');f.set(qn('w:instr'),'PAGE');foot._p.append(f)
def p(s,style=None):return D.add_paragraph(s,style)
def h(s):D.add_heading(s,2)
def page(s):r=D.add_heading(s,1);r.paragraph_format.page_break_before=True

def code(s):
 r=p(s);r.paragraph_format.line_spacing=1
 for run in r.runs:run.font.size=Pt(10.5)

def table(head,rows,widths):
 t=D.add_table(rows=1,cols=len(head));t.autofit=False
 for col,w in zip(t.columns,widths):col.width=Inches(w)
 for c,v in zip(t.rows[0].cells,head):c.text=v
 for row in rows:
  for c,v in zip(t.add_row().cells,row):c.text=str(v)
 for i,row in enumerate(t.rows):
  pr=row._tr.get_or_add_trPr();pr.append(OxmlElement('w:cantSplit'))
  for j,c in enumerate(row.cells):
   c.width=Inches(widths[j]);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
   pr=c._tc.get_or_add_tcPr();shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'DFEAF0' if i==0 else ('F5F7F8' if i%2==0 else 'FFFFFF'));pr.append(shade)
   borders=OxmlElement('w:tcBorders')
   for side in ['top','left','bottom','right']:
    e=OxmlElement('w:'+side);e.set(qn('w:val'),'single');e.set(qn('w:sz'),'4');e.set(qn('w:color'),'D9D9D9');borders.append(e)
   pr.append(borders);margin=OxmlElement('w:tcMar')
   for side in ['top','bottom','left','right']:
    e=OxmlElement('w:'+side);e.set(qn('w:w'),'100');e.set(qn('w:type'),'dxa');margin.append(e)
   pr.append(margin)
   for para in c.paragraphs:
    para.paragraph_format.space_after=Pt(0);para.paragraph_format.line_spacing=1.05
    for run in para.runs:run.font.size=Pt(10.5);run.bold=i==0
 spacer=p('');spacer.paragraph_format.line_spacing=Pt(1);spacer.paragraph_format.space_after=Pt(6);spacer.add_run(' ').font.size=Pt(1)

p('29 НОЯБРЯ 2026 · РУКОВОДСТВО ПОЛЬЗОВАТЕЛЯ','Subtitle')
D.add_heading('Приложение Почка\nи фреймворк MAS Sim',0)
p('Запрос исследователя, обучение CatBoost и симуляция заданных сценариев','Subtitle')
p('Создано отдельное локальное приложение с веб-интерфейсом. Оно импортирует фреймворк mas_sim, принимает профиль пациента и запрос на естественном языке, запускает вычислительные агенты и сохраняет результаты. Оркестратор работает через Ollama с Qwen 3.5 4B; физиологические числа языковая модель не задаёт.')
p('CatBoost действительно обучен и сохранён, однако источник обучения — синтетические временные ряды 240 вымышленных пациентов. Автоматическая загрузка MIMIC-IV Demo завершилась сетевым таймаутом. Обучение на реальных пациентах и клиническая валидация не выполнены. Фармакокинетика и сердце пока используют демонстрационные формулы.')
image=ROOT/'docs/assets/interface.png'
if image.exists():
 D.add_picture(str(image),width=Inches(5.25))
 D.paragraphs[-1].alignment=WD_ALIGN_PARAGRAPH.CENTER
 p('Рисунок 1. Локальное приложение с профилем, запросом и сведениями об обучении.', 'Caption')

page('Первый запуск')
p('Команды в этом разделе выполняются из корня mas-project. Пакеты уже установлены в окружение .venv. Для следующего запуска достаточно запустить сервер Ollama и приложение.')
h('1 Запустить языковую модель')
code('ollama serve')
p('Если Ollama уже работает, второй сервер запускать не нужно. Qwen 3.5 4B была скачана при реализации. На другом компьютере её можно установить командой:')
code('ollama pull qwen3.5:4b')
h('2 Запустить приложение')
code('./projects/kidney/run.sh')
p('Скрипт устанавливает фреймворк и приложение как два Python-пакета, проверяет наличие CatBoost-модели и запускает сервер. При отсутствии модели он явно создаёт синтетические данные и обучает демонстрационный вариант. Остановка сервера — Ctrl+C.')
p('Чтобы при повторном запуске не проверять установку пакетов, можно вызвать сервер напрямую:')
code('.venv/bin/python -m kidney_app serve\n  --model projects/kidney/models/demo\n  --output projects/kidney/runs --port 8765')
p('Перенесённые строки команды выше объедините в одну строку. Затем откройте http://127.0.0.1:8765 в браузере.')
h('3 Задать профиль и сценарий')
p('Слева заполнен вымышленный профиль. Значения можно менять в единицах, подписанных у полей. Профиль передаётся отдельно от запроса; произвольный текст не меняет его автоматически. Горизонт — до 48 часов, число траекторий — до 1000. Для начала достаточно 100.')
p('Пример запроса: «Симулируй ванкомицин 1000 мг каждые 12 часов, длительность инфузии 2 часа». Здесь важны три явно заданных параметра: доза, интервал между введениями и длительность инфузии. Пример показывает синтаксис, а не рекомендуемый режим лечения.')
h('Если что-то не запускается')
p('Ошибка соединения с Ollama: проверьте ollama serve. Модель не найдена: выполните ollama pull. Порт занят: остановите прежний сервер или задайте другой --port. Приложение выполняет один эксперимент за раз; новый запрос во время работы получит сообщение о занятости.')

page('Запрос и чтение результата')
p('Оркестратор выбирает зарегистрированный инструмент simulate. План проверяется по схеме, а отдельный валидатор сопоставляет его числа с текстом запроса. Эта проверка добавлена после живого теста, в котором маленькая модель подставила отсутствующие параметры.')
table(['Запрос','Ожидаемое поведение'],[
 ('Ванкомицин без дозы, интервала или длительности','Запросить недостающие данные; расчёт не выполнять'),
 ('Два явно заданных режима ванкомицина','Выполнить два сценария с общими случайными последовательностями'),
 ('1 г и 120 минут','Проверить перевод в 1000 мг и 2 часа'),
 ('Другой препарат или подбор оптимальной дозы','Отклонить неподдерживаемую задачу'),
 ('Числа плана не совпали с запросом','Не запускать инструмент и сообщить о расхождении')],[3.2,3.5])
p('Поддерживаются документированные формулировки «каждые … часов» и «инфузия … часа/минут». Валидатор намеренно ограничен: неоднозначные фразы могут потребовать переформулирования. Проверка схемы не означает полного понимания любого медицинского текста.')
h('Сравнение сценариев')
p('Пример: «Сравни два режима ванкомицина: 1000 мг каждые 12 часов и 1500 мг каждые 12 часов. Для обоих длительность инфузии 2 часа». Под графиками можно проверить фактический план. Кнопка «Скачать JSON» сохраняет параметры и агрегированные результаты.')
h('Что означают показатели')
p('Линия графика — медиана, полоса — диапазон от 10-го до 90-го процентиля симуляций. Полоса описывает случайность используемой модели, но не включает всю ошибку моделирования. Доля траекторий с SCr-KDIGO ≥ 1 включает сохранение ОПП, уже присутствующего в исходной точке. Она не является проверенным риском нового повреждения у реального пациента.')
p('В JSON есть Wilson-интервал этой доли. Он отражает только шум конечного числа траекторий. До 24-го часа график AUC содержит интеграл от начала симуляции; неизвестная предыстория препарата не восстанавливается. Диурез и диализ в этой версии не моделируются.')
p('Итоговый текст строится шаблоном из результатов инструментов. Он не оценивает эффективность против инфекции и не выбирает лучший режим. Изменение результата при другой дозе — поведение модели, а не доказанный причинный эффект.')

page('Обучение модели')
p('KidneyModel использует CatBoostRegressor для прогноза логарифма отношения следующего креатинина к текущему. Такой выход позволяет получить положительное значение через экспоненту. Для случайной составляющей выбирается ошибка из validation-набора. Это простая модель неопределённости; калибровка длинного прогноза отдельно не доказана.')
table(['Разбиение','Пациенты','Наблюдаемые переходы'],[
 ('Train',144,10368),('Validation',48,3456),('Test',48,3456)],[2.2,1.6,2.9])
p('Синтетический генератор формирует 73 часовых состояния на пациента. Разбиение выполняется по пациентам, не по строкам. Модель выбирается с использованием validation; test не используется для настройки. Признаки содержат текущие креатинин, давление, пульс, концентрацию, AUC, возраст, массу, пол и возраст наблюдения.')
table(['Показатель на синтетическом test','Получено'],[
 ('MAE креатинина',f"{metrics['mae_mg_dl']:.5f} мг/дл"),
 ('RMSE креатинина',f"{metrics['rmse_mg_dl']:.5f} мг/дл"),
 ('MAE baseline без изменения креатинина',f"{metrics['persistence_mae_mg_dl']:.5f} мг/дл"),
 ('Покрытие интервала с номиналом 80%',f"{metrics['coverage80']*100:.2f}%")],[4.8,1.9])
p('Эти результаты характеризуют синтетический генератор. Они не подтверждают точность на MIMIC-IV или пациентах.')
h('Повторить обучение')
p('Следующие команды выполняются из projects/kidney. Для новой модели выберите пустую папку: существующая модель не перезаписывается.')
code('../../.venv/bin/python -m kidney_app generate\n  --patients 240 --output data/new-synthetic.csv\n../../.venv/bin/python -m kidney_app train\n  --data data/new-synthetic.csv --output models/new-demo')
p('Папка модели содержит kidney.cbm, residuals.npy, model.json и test_predictions.csv. В метаданных сохранены происхождение данных, seed, patient split и контрольные суммы. При загрузке суммы проверяются. Параметры и формат собственного CSV подробно описаны в README приложения.')

page('Как расширять фреймворк')
p('Вначале были определены интерфейсы в docs/framework-api.md. Приложение находится в projects/kidney и импортирует mas_sim как установленный пакет. Оно не копирует движок и не подменяет путь импорта. Медицинских формул и CatBoost в универсальном фреймворке нет.')
table(['Класс','Основные методы','Назначение'],[
 ('Field и Value','validate','Тип, единица, границы; значение, время, источник'),
 ('State','get, history, view, apply','Снимок, история и атомарное обновление'),
 ('BaseAgent','step, update','Вычислительный агент с правами чтения и записи'),
 ('BaseMAS','run, run_many','Шаги физического времени, пачка траекторий, RNG'),
 ('Tool','call','Проверка схемы и вызов доверенной функции'),
 ('Orchestrator','run','LLM-план, независимая проверка, выполнение'),
 ('Gateway и Store','complete, checkpoint','Провайдер LLM, аудит и SQLite')],[1.35,2.0,3.35])
h('Один шаг приложения')
p('Все агенты читают один снимок. KidneyAgent вызывает обученную модель и вычисляет SCr-KDIGO. DrugAgent использует предыдущую почечную функцию, выполняет точный шаг простой однокамерной модели и интегрирует концентрацию. HeartAgent обновляет давление и пульс по демонстрационному правилу. Для каждого поля назначен один ответственный агент.')
p('Новые значения становятся общим состоянием только после проверки всего шага. Почка использует экспозицию, известную на начало шага, поэтому новые концентрации не попадают в её признаки преждевременно. LLM не вызывается на каждом часу каждой траектории.')
h('Добавить новый орган')
p('Наследуйте BaseAgent, задайте name, reads и writes, реализуйте async step(state, time, dt, random). Возвращайте self.update(state, values, time). Добавьте поля с единицами в схему State и включите агента в BaseMAS. При изменении численного алгоритма повышайте runtime.version: автоматического хеша пользовательского кода этот API не вычисляет.')
h('Восстановление')
p('BaseMAS.run(..., resume=True) продолжает одну траекторию из прежней базы при совпадении конфигурации. Сохраняются состояния генераторов случайности каждого агента. Веб-запрос целиком пока не возобновляется автоматически: новый запрос создаёт новый эксперимент. Истории всех активных траекторий находятся в памяти; кластерный исполнитель не реализован.')

page('Проверки и реальные данные')
p('Пройдено 37 автоматических тестов: 21 для фреймворка и прежнего примера, 16 для приложения. Проверены права записи, единицы, атомарность, восстановление RNG, границы SCr-KDIGO, аналитический PK-интеграл, баланс массы, дробная длительность инфузии, patient split, фактические цели и сверка плана с запросом. Численный слой завершил 1000 траекторий по 48 часов.')
table(['Живой запрос к Qwen 3.5 4B','Результат','Время'],[
 ('Недостающие параметры','Уточнение',f"{live[0]['seconds']:.1f} с"),
 ('Другой препарат','Отказ',f"{live[1]['seconds']:.1f} с"),
 ('Подбор оптимальной дозы','Отказ',f"{live[2]['seconds']:.1f} с"),
 ('Сравнение двух режимов','2 × 100 траекторий',f"{live[3]['seconds']:.1f} с"),
 ('Граммы и минуты','100 траекторий',f"{live[4]['seconds']:.1f} с")],[3.4,1.8,1.5])
p('Время включает обработку запроса и, где применимо, расчёт и сохранение. Это пять функциональных проверок, не статистическая оценка надёжности LLM. Реальный DeepSeek не вызывался.')
h('Как передать MIMIC-IV Demo')
p('Откройте https://physionet.org/content/mimic-iv-demo/2.2/. В разделе Files выберите Download the ZIP file. Распакуйте архив в projects/kidney/data/mimic-demo так, чтобы внутри непосредственно лежали hosp/ и icu/. Автоматическая альтернатива — команда kidney_app download из README.')
code('../../.venv/bin/python -m kidney_app prepare\n  --input data/mimic-demo --output data/mimic.csv\n../../.venv/bin/python -m kidney_app train\n  --data data/mimic.csv --output models/mimic')
p('Подготовленный адаптер реализует SCr-only ветвь взрослых ОИТ. Полная когорта ванкомицина, реконструкция инфузий, исключение RRT и отдельная проверка на реальных таблицах остаются незавершёнными. При нехватке наблюдаемых часовых целей обучение остановится, а не создаст фиктивные значения.')
p('Для полной MIMIC-IV v3.1 нужен личный доступ PhysioNet: аккаунт, credentialing, требуемое обучение и DUA. Страница доступа: https://physionet.org/content/mimiciv/3.1/. Не передавайте пароль. После получения доступа достаточно указать путь к выгрузке. До клинической версии также потребуется опубликованная и проверенная PopPK-модель и внешняя валидация.')
p('Источники: KDIGO 2012, https://kdigo.org/wp-content/uploads/2019/01/KDIGO-2012-AKI-Guideline-English.pdf; CatBoost, https://catboost.ai/docs/en/concepts/loss-functions-regression; Ollama, https://ollama.com/library/qwen3.5:4b. Артефакты проверок: runs/live-checks.json и test-logs/ проекта.', 'Caption')
for root in (D.styles.element,D.element):
 for fonts in root.iter(qn('w:rFonts')):
  for key in list(fonts.attrib):
   if 'theme' in key.lower():del fonts.attrib[key]
  for kind in ('ascii','hAnsi','cs','eastAsia'):fonts.set(qn('w:'+kind),'Times New Roman')
D.core_properties.title='Приложение Почка и фреймворк MAS Sim'
D.core_properties.author=''
D.save(ROOT/'docs/kidney-guide.docx')
print(ROOT/'docs/kidney-guide.docx')
