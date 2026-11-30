"""Conservative grounding of numeric tool arguments in explicit user text.

This supports the documented request forms; ambiguous wording is rejected rather
than filled from language-model defaults. It is not a general medical NLP parser.
"""
import re
from .clinical import Treatment

NUMBER=r'(\d+(?:[.,]\d+)?)'
HOURS=r'(час\w*|ч\b|h\b|минут\w*|мин\b)'

def stop(status,message):return {'status':status,'message':message,'calls':[]}

def validate_plan(plan,request,context):
    text=request.lower().replace('ё','е')
    if re.search(r'подбер|подобра|оптималь|рекоменд|назнач|безопасн\w*\s+доз',text):
        return stop('reject','Подбор и назначение дозы не поддерживаются. Можно исследовать явно заданный сценарий.')
    if 'ванкомицин' not in text and 'vancomycin' not in text:
        return stop('reject','Поддерживается только исследовательская симуляция ванкомицина.')
    # Reject unsupported action mixtures rather than silently dropping them.
    if re.search(r'цефтриаксон|меропенем|гентамицин|фуросемид|диализ|вазопрессор',text):
        return stop('reject','Запрос содержит вмешательство, которое эта модель не поддерживает.')
    # Negative amounts cannot be normalized into positive ones by the extractor.
    if re.search(r'[-−]\s*\d',text):return stop('reject','Отрицательные параметры не поддерживаются.')
    doses=[float(v.replace(',','.'))*(1000 if unit in ('г','g') else 1) for v,unit in re.findall(NUMBER+r'\s*(мг\b|mg\b|г\b|g\b)',text)]
    intervals=[float(v.replace(',','.'))/(60 if unit.startswith('мин') else 1) for v,unit in re.findall(r'(?:кажд\w*|раз\s+в)\s*'+NUMBER+r'\s*'+HOURS,text)]
    durations=[float(v.replace(',','.'))/(60 if unit.startswith('мин') else 1) for v,unit in re.findall(r'(?:длительность\s+инфузии|инфузи[яию]|длительностью|в\s+течение)\s*(?:по\s*)?'+NUMBER+r'\s*'+HOURS,text)]
    missing=[name for name,values in [('дозу с единицей мг или г',doses),('интервал между введениями в часах',intervals),('длительность инфузии',durations)] if not values]
    if missing:return stop('request_missing_data','Укажите '+', '.join(missing)+'. Пример: 1000 мг каждые 12 часов, инфузия 2 часа.')
    if len(doses)>2 or len(intervals)>len(doses) or len(durations)>len(doses):
        return stop('reject','Поддерживается один режим или сравнение двух. Укажите параметры однозначно.')
    if len(doses)==2 and not re.search(r'сравн|два\s+режим',text):
        return stop('reject','Два значения дозы допустимы только в явном запросе сравнения.')
    expected=[{'drug':'vancomycin','dose':d,'interval':intervals[min(i,len(intervals)-1)],'duration':durations[min(i,len(durations)-1)]} for i,d in enumerate(doses)]
    try:
        for e in expected:Treatment(e['dose'],e['interval'],e['duration'])
    except ValueError:
        return stop('reject','Укажите конечные числа, положительный интервал и положительную длительность инфузии.')
    if plan['status']=='execute':
        actual=[c['arguments'] for c in plan['calls']]
        if actual!=expected:
            return stop('reject','План языковой модели не совпал с явно заданными числами. Расчёт не выполнялся; уточните формулировку.')
    return plan
