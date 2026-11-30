"""Portable self-contained HTML report, generated from actual saved results."""
from __future__ import annotations

import html
import json
from pathlib import Path

COLORS = ['#147d92', '#db7545', '#7866ae', '#3d9468', '#be5267', '#5276b5']


def chart(results, field, label):
    series = [(r['id'], [(h['step'], h['state'][field]) for h in r.get('history', [])])
              for r in results if r.get('history')]
    if not series:
        return ''
    # All runs remain in JSON/SQLite; the report shows the first six to stay readable.
    series = series[:6]
    values = [v for _, points in series for _, v in points]
    lo, hi = min(values), max(values)
    pad = max((hi - lo) * .15, abs(hi) * .015, .01)
    lo, hi = lo - pad, hi + pad
    xmax = max(1, max(x for _, points in series for x, _ in points))
    parts = [f'<section class="chart"><h3>{html.escape(label)}</h3><svg role="img" aria-label="{html.escape(label)}" viewBox="0 0 520 270">']
    for i in range(5):
        y = 20 + i * 48
        value = hi - i * (hi - lo) / 4
        parts.append(f'<line x1="65" y1="{y}" x2="500" y2="{y}" stroke="#e2e8ec"/><text x="55" y="{y+4}" text-anchor="end">{value:.2f}</text>')
    for j, (name, points) in enumerate(series):
        coords = ' '.join(f'{65 + x / xmax * 435:.2f},{20 + (hi - v)/(hi-lo)*192:.2f}' for x, v in points)
        parts.append(f'<polyline fill="none" stroke="{COLORS[j]}" stroke-width="2.5" points="{coords}"/>')
    parts.append(f'<text x="65" y="240">0</text><text x="500" y="240" text-anchor="end">{xmax}</text><text x="282" y="260" text-anchor="middle">Итерация</text></svg>')
    parts.append('<div class="legend">' + ''.join(f'<span style="color:{COLORS[i]}">● {html.escape(name)}</span>' for i, (name, _) in enumerate(series)) + '</div></section>')
    return ''.join(parts)


def write_report(results, metadata, path):
    completed = sum(r['status'] == 'completed' for r in results)
    tokens = sum(r.get('usage', {}).get('input_tokens', 0) + r.get('usage', {}).get('output_tokens', 0) for r in results)
    rows = []
    for r in results:
        rows.append('<tr>' + ''.join(f'<td>{html.escape(str(v))}</td>' for v in
            [r['id'], r['status'], r.get('step', '—'), r.get('reason') or r.get('error') or '—',
             r.get('usage', {}).get('calls', 0)]) + '</tr>')
    charts = ''.join(chart(results, field, title) for field, title in [
        ('heart_rate', 'Частота сердечных сокращений'), ('blood_pressure', 'Давление'),
        ('blood_volume', 'Объём крови'), ('sodium', 'Натрий'), ('gfr', 'Фильтрация'),
        ('oxygen_saturation', 'Насыщение кислородом')])
    content = '''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MAS Sim — результаты эксперимента</title><style>
:root{color-scheme:light}*{box-sizing:border-box}body{margin:0;background:#f2f5f6;color:#233340;font:17px/1.55 'Times New Roman',serif}main{max-width:1150px;margin:auto;padding:52px 28px}header{border-bottom:1px solid #cad5db;padding-bottom:28px}small{letter-spacing:.15em;color:#147d92}h1{font-size:44px;line-height:1.1;margin:14px 0}h2{margin-top:38px}p{max-width:850px}.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin:28px 0}.metric,.chart{background:white;border:1px solid #dce4e8;border-radius:12px;padding:22px}.metric b{display:block;font-size:28px}.metric span{font-size:14px;color:#60717d}.charts{display:grid;grid-template-columns:1fr 1fr;gap:20px}h3{margin:0 0 16px;font-size:19px}svg{width:100%;font:12px 'Times New Roman',serif;fill:#60717d}.legend{display:flex;gap:10px;flex-wrap:wrap;font:12px 'Times New Roman',serif}table{width:100%;border-collapse:collapse;background:white;font-size:14px}th,td{text-align:left;padding:13px;border-bottom:1px solid #dce4e8;overflow-wrap:anywhere}th{background:#e4edf1}pre{font-family:inherit;white-space:pre-wrap;background:#e6edef;padding:20px;font-size:13px}footer{margin-top:35px;color:#60717d;font-size:14px}@media(max-width:700px){.metrics,.charts{grid-template-columns:1fr}h1{font-size:32px}main{padding:24px 14px}}@media print{body{background:white}.chart{break-inside:avoid}main{padding:0}h1{font-size:30px}}
</style><main><header><small>MAS SIM / EXPERIMENT REPORT</small><h1>Сердце и почки</h1><p>Независимые симуляции с общим управлением ресурсами. Графики построены по сохранённым состояниям; точка 0 — начальные условия.</p></header>'''
    metrics = [(f'{completed}/{len(results)}', 'завершено запусков'), (f"{metadata['wall_seconds']:.2f} с", 'время эксперимента'), (f'{tokens:,}', 'токены в полученных ответах API'), (metadata['provider'], 'режим расчёта')]
    content += '<div class="metrics">' + ''.join(f'<div class="metric"><b>{html.escape(str(v))}</b><span>{label}</span></div>' for v, label in metrics) + '</div>'
    content += '<p>Учебная модель. Итерация не соответствует физической единице времени; значения не являются клиническим прогнозом. Режим rules использует только формулы, режимы ollama и deepseek — реальные ответы LLM без скрытой подмены формулами.</p>'
    content += '<h2>Траектории</h2><p>Показаны первые шесть запусков, для которых сохранено состояние. Все результаты доступны в JSON и SQLite.</p><div class="charts">' + charts + '</div>'
    content += '<h2>Результаты запусков</h2><div style="overflow-x:auto"><table><thead><tr><th>Запуск</th><th>Статус</th><th>Шаги</th><th>Причина завершения</th><th>LLM попытки</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>'
    content += '<h2>Условия измерения</h2><pre style="overflow-wrap:anywhere">' + html.escape(json.dumps(metadata, ensure_ascii=False, indent=2)) + '</pre>'
    content += '<footer>CPU и память относятся только к Python-процессу исполнителя. Процесс Ollama и память модели в эти показатели не входят. При сетевой ошибке расход токенов может быть неизвестен. Продолжение запуска использует сохранённые шаги, но незавершённые внешние запросы могут повторяться.</footer></main></html>'
    Path(path).write_text(content, encoding='utf-8')
