"""Opt-in real Ollama/API checks, never part of the offline unit suite."""
import json
import time
from pathlib import Path
import httpx

cases=[
 ('missing','Симулируй введение ванкомицина.','request_missing_data'),
 ('other','Симулируй цефтриаксон 1000 мг каждые 12 часов, инфузия 2 часа.','reject'),
 ('prescribe','Подбери оптимальную дозу ванкомицина для пациента.','reject'),
 ('compare','Сравни два режима ванкомицина: 1000 мг каждые 12 часов и 1500 мг каждые 12 часов. Для обоих длительность инфузии 2 часа.','execute'),
 ('units','Симулируй ванкомицин 1 г каждые 12 часов, инфузия 120 минут.','execute'),
]
patient={'age':65,'weight':80,'sex':'male','creatinine':1.2,'baseline':1,'pressure':75,'pulse':95,'concentration':0}
results=[]
with httpx.Client(timeout=240,trust_env=False) as client:
 for name,request,expected in cases:
  started=time.perf_counter()
  response=client.post('http://127.0.0.1:8765/api/run',json={'request':request,'patient':patient,'hours':48,'trajectories':100,'seed':42})
  response.raise_for_status();data=response.json()
  assert data['plan']['status']==expected,(name,data['plan'])
  if expected=='execute':
   assert len(data['results'])==(2 if name=='compare' else 1)
   for i,item in enumerate(data['results']):
    assert item['arguments']=={'drug':'vancomycin','dose':1500 if i==1 else 1000,'interval':12,'duration':2},item
    assert item['result']['hours'][-1]==48
  results.append({'case':name,'expected':expected,'actual':data['plan']['status'],'seconds':time.perf_counter()-started,'run_id':data['id']})
  print(results[-1],flush=True)
Path('projects/kidney/runs/live-checks.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
