"""Rebuild the report with python-docx and matplotlib (document tooling only)."""
from pathlib import Path
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'docs/report-assets'
ASSETS.mkdir(exist_ok=True)
for font in Path('/System/Library/Fonts/Supplemental').glob('Times New Roman*.ttf'):
    font_manager.fontManager.addfont(str(font))
plt.rcParams.update({'font.family':'Times New Roman','font.size':11,'axes.spines.top':False,'axes.spines.right':False,'axes.labelcolor':'#233340','text.color':'#233340','axes.edgecolor':'#b4c1c9'})
data = {n:json.loads((ROOT / f'reports/{n}/results.json').read_text()) for n in ['demo','reference','batch']}

fig, ax = plt.subplots(figsize=(9,2.6)); ax.set_xlim(0,10); ax.set_ylim(-.35,3); ax.axis('off')
def box(x,y,w,h,text,color='#edf3f5'):
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.08',facecolor=color,edgecolor='#b4c1c9'))
    ax.text(x+w/2,y+h/2,text,ha='center',va='center',fontsize=12)
def arrow(a,b):
    ax.annotate('',xy=b,xytext=a,arrowprops={'arrowstyle':'->','color':'#147d92','lw':1.5})
box(.1,1,1.65,.8,'Состояние\nна шаге N');box(2.4,1.8,1.7,.8,'Сердце');box(2.4,.2,1.7,.8,'Почки')
box(4.8,1,2,.8,'Проверка\nи объединение');box(7.5,1,2.25,.8,'SQLite\nСостояние N + 1')
arrow((1.85,1.5),(2.3,2.1));arrow((1.85,1.3),(2.3,.7));arrow((4.2,2.1),(4.7,1.5));arrow((4.2,.7),(4.7,1.3));arrow((6.9,1.4),(7.4,1.4))
ax.text(5,-.27,'Оба агента читают один снимок. Незавершённый шаг не фиксируется.',ha='center',fontsize=11)
fig.tight_layout(pad=.3);fig.savefig(ASSETS/'architecture.png',dpi=220,bbox_inches='tight');plt.close(fig)

fig, axes = plt.subplots(1,2,figsize=(9,3.05))
for ax,field,title in zip(axes,['blood_volume','sodium'],['Объём крови в исходном сценарии','Натрий в исходном сценарии']):
    for name,label,col,style in [('reference','Формулы','#147d92','-'),('demo','Ollama 0.5B','#bd653c','--')]:
        hist=data[name]['results'][0]['history']
        ax.plot([h['step'] for h in hist],[h['state'][field] for h in hist],style,marker='o',markersize=4,color=col,label=label)
    ax.set_title(title,fontsize=12);ax.set_xlabel('Итерация');ax.set_xticks([0,1,2,3]);ax.grid(axis='y',color='#e2e8ec');ax.legend(frameon=False,fontsize=10)
fig.tight_layout(pad=1.1);fig.savefig(ASSETS/'baseline-comparison.png',dpi=220,bbox_inches='tight');plt.close(fig)

D=Document();s=D.sections[0];s.page_width=Inches(8.5);s.page_height=Inches(11)
s.top_margin=s.bottom_margin=Inches(.78);s.left_margin=s.right_margin=Inches(.83)
for style in D.styles:
    if style.type in (1,2):
        style.font.name='Times New Roman'
        style.font.color.rgb=RGBColor(0,0,0)
        style.element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'),'Times New Roman')
    for border in list(style.element.iter(qn('w:pBdr'))):border.getparent().remove(border)
normal=D.styles['Normal'];normal.font.size=Pt(11.5);normal.paragraph_format.line_spacing=1.12;normal.paragraph_format.space_after=Pt(7)
for name,size in [('Title',27),('Heading 1',20),('Heading 2',14)]:
    D.styles[name].font.size=Pt(size);D.styles[name].font.color.rgb=RGBColor(0,0,0)
    D.styles[name].paragraph_format.space_after=Pt(12)
D.styles['Caption'].font.size=Pt(10);D.styles['Caption'].font.italic=False;D.styles['Caption'].font.bold=False
footer=s.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.RIGHT
r=footer.add_run();r.font.size=Pt(10);r.text='MAS Sim  •  '
f=OxmlElement('w:fldSimple');f.set(qn('w:instr'),'PAGE');footer._p.append(f)
D.core_properties.title='Фреймворк многоагентных симуляций MAS Sim'
D.core_properties.subject='Архитектура, пример сердца и почек, результаты проверок'
D.core_properties.author=''

def p(text,style=None):return D.add_paragraph(text,style)
def h(text):D.add_heading(text,2)
def page(title):
    heading=D.add_heading(title,1);heading.paragraph_format.page_break_before=True
def table(headers,rows,widths):
    t=D.add_table(rows=1,cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
    for col,w in zip(t.columns,widths):col.width=Inches(w)
    for i,v in enumerate(headers):t.rows[0].cells[i].text=v
    for row in rows:
        cells=t.add_row().cells
        for c,v in zip(cells,row):c.text=str(v)
    for ri,row in enumerate(t.rows):
        for i,c in enumerate(row.cells):
            c.width=Inches(widths[i]);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            pr=c._tc.get_or_add_tcPr();m=OxmlElement('w:tcMar')
            for side in ('top','bottom','left','right'):
                e=OxmlElement('w:'+side);e.set(qn('w:w'),'100');e.set(qn('w:type'),'dxa');m.append(e)
            pr.append(m);borders=OxmlElement('w:tcBorders')
            for side in ('top','bottom','left','right'):
                b=OxmlElement('w:'+side);b.set(qn('w:val'),'single');b.set(qn('w:sz'),'4');b.set(qn('w:color'),'D9D9D9');borders.append(b)
            pr.append(borders)
            shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'DFEAF0' if ri==0 else ('F5F7F8' if ri%2==0 else 'FFFFFF'));pr.append(shade)
            for para in c.paragraphs:
                para.paragraph_format.space_after=Pt(0);para.paragraph_format.line_spacing=1.05
                for run in para.runs:run.font.size=Pt(10.5);run.bold=ri==0
            cant=OxmlElement('w:cantSplit');row._tr.get_or_add_trPr().append(cant)
    repeat=OxmlElement('w:tblHeader');t.rows[0]._tr.get_or_add_trPr().append(repeat)
    spacer=p('');spacer.paragraph_format.space_after=Pt(6);spacer.paragraph_format.line_spacing=Pt(1)
    spacer.add_run(' ').font.size=Pt(1)
    return t

def code(text):
    para=p(text);para.paragraph_format.space_after=Pt(9)
    for r in para.runs:r.font.size=Pt(10.5)

p('ОТЧЁТ О РЕАЛИЗАЦИИ  •  28 НОЯБРЯ 2026', 'Subtitle')
D.add_heading('Фреймворк многоагентных\nсимуляций MAS Sim',0)
p('Архитектура и учебный пример взаимодействия сердца и почек','Subtitle')
p('Создан работающий Python-пакет, который запускает независимые симуляции, собирает предложения агентов и сохраняет историю расчёта. Пример сердца и почек отделён от движка. Для другого проекта можно заменить состояние, правила и агентов, сохранив механизм исполнения.')
p('Проверены расчёты по формулам и реальные обращения к небольшой локальной модели через Ollama. Добавлен адаптер DeepSeek; его протокол проверен автоматическими тестами без обращения к платному API. Исходная библиотека и пользовательские тесты остаются отдельной частью проекта.')
h('Как проходит одна итерация')
D.add_picture(str(ASSETS/'architecture.png'),width=Inches(6.65))
p('Рисунок 1. Барьер между наблюдением и изменением состояния.', 'Caption')
p('Это похоже на совместное обсуждение одного отчёта: сердце и почки получают одну версию данных, каждый предлагает изменения в своей области. Движок проверяет оба ответа, разрешает пересечение полномочий и сохраняет общий результат. Ни один агент не может незаметно поменять исходные данные другого.')
h('Что уже можно использовать')
p('Есть ограничение числа одновременно работающих симуляций, общий лимит запросов к LLM, контроль допустимых полей и чисел, отмена незавершённого шага, SQLite checkpoints и продолжение после ошибки. Каждый эксперимент получает HTML-отчёт с графиками и полный JSON с историей.')
p('Реализация рассчитана на локальный запуск в macOS и Linux. Версия 0.1 не включает распределённый кластер или клинически проверенную модель органов.')

page('Пример сердца и почек')
p('Состояние организма здесь представляет собой словарь из 13 числовых полей. Это общий лист показателей, который обновляется после каждой итерации. Агент видит только необходимые ему поля; перечень разрешённых изменений задаётся отдельно.')
table(['Участник','Что предлагает','Общее поле'],[
 ('Сердце','Частоту, ударный объём, сократимость, насыщение кислородом','Давление'),
 ('Почки','Объём крови, натрий, калий, фильтрацию, ренин, альдостерон, диурез','Давление'),
 ('Движок','Пересчитывает сердечный выброс из частоты и ударного объёма','Проверяет итоговое состояние')],[1.05,4.1,1.65])
p('Если оба органа предлагают давление, используются веса полномочий: 0,4 для сердца и 0,6 для почек. Каждый вес дополнительно умножается на confidence из ответа агента. Это способ договориться о совместном поле, а не доказанная физиологическая закономерность. Самооценка уверенности модели не измеряет точность её предложения.')
h('Три начальных сценария')
p('Исходный сценарий начинается с условного давления 120, объёма крови 4,5 и насыщения кислородом 0,94. Во втором давление снижено до 90, а объём до 3,8. В третьем насыщение кислородом составляет 0,88. Остальные поля одинаковы. Значения выбраны для демонстрации поведения программы.')
p('Житейская аналогия для второго сценария — водоснабжение дома, в котором уменьшился запас воды и упал напор. Насос и регулирующие клапаны реагируют на один дефицит, но управляют разными параметрами. Такая аналогия помогает понять роли агентов; она не заменяет описание работы органов.')
h('Что делает локальная модель')
p('Сначала выполняются зарегистрированные расчётные функции. Затем орган получает наблюдения, вычисленные ориентиры и свою память, а LLM возвращает JSON с числовым предложением и объяснением. На один орган и шаг приходится один запрос, если не потребовался повтор после сетевой ошибки.')
p('В режиме rules используются непосредственно результаты формул. В режиме ollama решение действительно формирует модель; неверный ответ приводит к ошибке, а не к скрытому переходу на формулы. Динамический выбор инструментов через MCP в эту версию не включён.')
p('Шаг не соответствует физическому времени. Формулы не откалиброваны на данных, не обеспечивают сохранение массы и не описывают все обратные связи. Диапазоны полей не являются клиническими нормами.')

page('Измеренные результаты')
m=data['demo']['metadata'];b=data['batch']['metadata'];r=data['reference']['metadata']
p('Измерения выполнены на Apple M4, macOS 15.8.3, Python 3.11.9. Для Ollama использовалась уже установленная qwen2.5:0.5b, около 397 МБ на диске. Модель была прогрета предыдущими проверками. В таблице приведён один финальный прогон каждого режима, без статистической оценки разброса.')
table(['Эксперимент','Запуски и шаги','Время','Пик RSS Python'],[
 ('Формулы','3 × до 3',f"{r['wall_seconds']:.4f} с",f"{r['python_peak_rss_mib']:.1f} МиБ"),
 ('Ollama 0.5B','3 × до 3',f"{m['wall_seconds']:.2f} с",f"{m['python_peak_rss_mib']:.1f} МиБ"),
 ('Пакет формул','100 × до 8',f"{b['wall_seconds']:.3f} с",f"{b['python_peak_rss_mib']:.1f} МиБ")],[1.8,1.8,1.15,2.05])
tokens=sum(x['usage']['input_tokens']+x['usage']['output_tokens'] for x in data['demo']['results'])
calls=sum(x['usage']['calls'] for x in data['demo']['results'])
p(f"Все 100 запусков по формулам завершились. В LLM-эксперименте завершились 3 из 3 запусков: выполнено {calls} запросов, API сообщил о {tokens:,} входных и выходных токенах. Работали три симуляции одновременно, но к модели допускался один HTTP-запрос за раз.".replace(f'{tokens:,}',f'{tokens:,}'.replace(',',' ')))
p(f"CPU-время Python составило {m['python_cpu_seconds']:.3f} с для Ollama и {b['python_cpu_seconds']:.3f} с для пакета из 100 запусков. Эти числа не включают CPU/GPU и память сервера Ollama. Время эксперимента включает сохранение шагов, но не создание итоговых HTML и JSON. Прямое измерение ABOM не проводилось.")
D.add_picture(str(ASSETS/'baseline-comparison.png'),width=Inches(6.65))
p('Рисунок 2. Сохранённые значения исходного сценария в двух режимах.', 'Caption')
p('Маленькая LLM оставила объём крови и натрий неизменными, хотя расчётные ориентиры постепенно меняли их. На втором шаге исходного сценария весь вектор состояния повторился, и сработал критерий converged. Это корректное срабатывание программного условия остановки, но не подтверждение физиологического равновесия.')
p('Повторения сценариев в пакете из 100 запусков служат проверкой исполнителя. Они не образуют независимую выборку пациентов. Seed фиксирует параметр генерации, но не гарантирует идентичность ответа другой версии модели или сервера.')

page('Надёжность и проверка ошибок')
p('Состояние и память всех агентов сохраняются одной транзакцией после успешного шага. Если один ответ не прошёл проверку, новая версия состояния не появляется в базе. После исправления причины можно продолжить с последней завершённой итерации.')
table(['Проверка','Подтверждённое поведение'],[
 ('Общий снимок и веса','Агенты видят одинаковое начало шага; итог учитывает authority и confidence.'),
 ('Изоляция запусков','Раздельные состояние и память; ошибка одного запуска не останавливает соседние.'),
 ('Невалидные предложения','Неизвестные поля, NaN, bool вместо числа и выход за диапазон отклоняются.'),
 ('Таймаут и отмена','Незавершённый шаг не фиксируется; отмена получает отдельный статус.'),
 ('Восстановление','Успешные шаги не дублируются; несовместимая конфигурация отклоняется.'),
 ('Доступ и запросы','Блокировка одного запуска, бюджет попыток, общий предел HTTP-параллелизма.'),
 ('Протокол провайдера','Повтор после 503, JSON-режим DeepSeek, отсутствие ключа в журнале.')],[1.8,5.0])
p('Автоматический набор содержит 14 тестов и проходит с предупреждениями, превращёнными в ошибки. Он проверяет программные свойства; оценка качества физиологических решений в него не входит.')
h('Какие гарантии ограничены')
p('Транзакция защищает сохранение шага, но не гарантирует однократное выполнение внешнего запроса. Если процесс аварийно завершился после отправки запроса, при продолжении он может отправиться снова. Расход токенов у оборванного запроса бывает неизвестен; бюджет считает все начатые попытки.')
p('Отмена HTTP-клиента не обязательно останавливает вычисление на сервере. Лимит действует внутри одного Gateway. При запуске нескольких процессов для общего лимита понадобится отдельный сервис или координация через хранилище.')
h('Безопасность данных и кода')
p('В ответе LLM не исполняется произвольный код. Разрешённые поля и числовые границы проверяются, DeepSeek требует HTTPS, API-ключ исключён из аудита. Однако сами наблюдения и ответы сохраняются открытым текстом. Доверенные Python-инструменты работают внутри процесса без песочницы; шифрование, роли пользователей и сетевой доступ к базе не реализованы.')

page('Архитектурный выбор')
p('Из ABOM взята общая схема взаимодействия органов: общий снимок, отдельные предложения, объединение с весами, пересчёт производных величин и остановка по изменению состояния. MAS Sim написан как самостоятельное ядро. Для фиксированного шага использован asyncio без Redis и LangGraph. Сравнение ниже относится к рассмотренной версии ABOM, а не ко всем возможностям LangGraph или MCP [1].')
table(['Вопрос','MAS Sim 0.1','Рассмотренный ABOM'],[
 ('Много запусков','Очередь с пределом активных симуляций; общий Gateway','Пример сосредоточен на цикле одной модели организма'),
 ('Инструменты','Доверенные функции перед LLM; один запрос на орган и шаг','LangGraph и MCP подходят для более свободного взаимодействия с инструментами'),
 ('Сохранение','SQLite, история шагов, конфигурация и аудит попыток','В рассмотренном примере checkpointing не включён'),
 ('Сложность','Мало слоёв, проще проследить фиксированный цикл','Больше готовых возможностей экосистемы и интеграций'),
 ('Цена развития','Миграции, кластер, сложные графы и MCP предстоит писать','Можно использовать готовые механизмы зависимостей')],[1.2,2.8,2.8])
p('Для серий однотипных симуляций текущая архитектура удобнее как контролируемая основа: ресурсы ограничены в одном месте, предметная модель заменяется отдельно, каждый шаг можно проверить. Для агентов, которые сами выбирают инструменты и строят длинные неодинаковые цепочки действий, готовая экосистема ABOM может сократить объём собственной разработки.')
p('Меньшее число слоёв и запросов может уменьшить накладные расходы. Нельзя утверждать, что весь проект быстрее или экономнее ABOM: в этой работе нет сопоставимого замера двух систем, а основная нагрузка LLM находится вне Python-процесса.')
h('Что развивать следующим')
p('Первый приоритет — определить, какие процессы почек и сердца проект должен моделировать, выбрать единицы, временной шаг и проверяемые зависимости. Затем добавить эталонные сценарии и измерять отклонение LLM от расчётных ограничений. Уверенность модели не стоит использовать как единственный источник веса.')
p('После этого имеет смысл измерить сотни LLM-симуляций с учётом сервера, выгружать историю потоково и добавлять кластер только при подтверждённой потребности. Так сложность системы будет расти вместе с реальной нагрузкой.')

page('Запуск и состав проекта')
p('Полная инструкция и минимальный пример собственной модели находятся в README.md. Основной пакет устанавливается командой ниже из корня проекта; для существующего окружения повторное создание venv не требуется.')
code('python3 -m venv .venv\n.venv/bin/python -m pip install -e .')
h('Повторить пример')
code('.venv/bin/python -m mas_sim --provider rules --output reports/new-rules')
p('Для локальной LLM запустите Ollama, если она ещё не работает. При отсутствии модели выполните ollama pull qwen2.5:0.5b. Затем:')
code('.venv/bin/python -m mas_sim --provider ollama --model qwen2.5:0.5b\n  --runs 3 --steps 3 --parallel 3 --llm-parallel 1 --rpm 600\n  --agent-timeout 240 --output reports/new-ollama')
p('Перенесённые строки команды выше нужно объединить в одну строку. Для продолжения повторите ту же команду с --resume. Параметры и исходный код должны совпадать с сохранённым запуском; для нового эксперимента выбирайте новую папку.')
table(['Где искать','Содержимое'],[
 ('mas_sim/model.py и engine.py','Контракты модели и исполнитель симуляций'),
 ('mas_sim/providers.py и policies.py','Провайдеры, лимиты, правила и LLM-политика'),
 ('mas_sim/examples/body.py','Предметный пример и три начальных сценария'),
 ('mas_sim/store.py','Состояние, память, шаги и аудит запросов SQLite'),
 ('tests_sim/test_sim.py','14 автоматических проверок'),
 ('reports/demo/','Реальная Ollama: HTML, JSON, SQLite'),
 ('reports/reference/ и reports/batch/','Сравнительный запуск формул и пакет 100 симуляций')],[2.9,3.9])
h('Источники и воспроизводимость')
p('[1] xangsten/ABOM. Рассмотренный commit: 1a84f5d7433a9245bb6e0907448d7389a304a55f.\nhttps://github.com/xangsten/ABOM', 'Caption')
p('[2] Ollama API Chat и Structured outputs.\nhttps://docs.ollama.com/api/chat\nhttps://docs.ollama.com/capabilities/structured-outputs', 'Caption')
p('[3] DeepSeek Chat Completion API.\nhttps://api-docs.deepseek.com/api/create-chat-completion/', 'Caption')
# Remove theme fonts as well as assigning explicit fonts to all script variants.
for root in (D.styles.element, D.element):
    for fonts in root.iter(qn('w:rFonts')):
        for attr in list(fonts.attrib):
            if 'Theme' in attr or 'theme' in attr:
                del fonts.attrib[attr]
        for script in ('ascii','hAnsi','eastAsia','cs'):
            fonts.set(qn('w:'+script),'Times New Roman')
D.save(ROOT/'docs/mas-sim-report.docx')
print(ROOT/'docs/mas-sim-report.docx')
