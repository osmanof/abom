import argparse
import asyncio
import json
from pathlib import Path
from .clinical import Patient, Treatment
from .data import generate, download_demo
from .model import train, KidneyModel
from .prepare import prepare
from .simulation import simulate
from .app import KidneyApp

def main():
    p=argparse.ArgumentParser(description='Kidney research pipeline')
    sub=p.add_subparsers(dest='command',required=True)
    g=sub.add_parser('generate');g.add_argument('--output',default='data/synthetic.csv');g.add_argument('--patients',type=int,default=240)
    d=sub.add_parser('download');d.add_argument('--output',default='data/mimic-demo')
    a=sub.add_parser('prepare');a.add_argument('--input',required=True);a.add_argument('--output',default='data/mimic.csv')
    t=sub.add_parser('train');t.add_argument('--data',required=True);t.add_argument('--output',default='models/demo');t.add_argument('--iterations',type=int,default=250)
    for name in ['run','serve','simulate']:
        r=sub.add_parser(name);r.add_argument('--model',default='models/demo');r.add_argument('--output',default='runs')
        if name!='simulate':r.add_argument('--llm',default='qwen3.5:4b');r.add_argument('--provider',choices=['ollama','deepseek'],default='ollama')
        if name=='serve':r.add_argument('--port',type=int,default=8765)
        else:
            r.add_argument('--patient');r.add_argument('--hours',type=int,default=48);r.add_argument('--trajectories',type=int,default=100);r.add_argument('--seed',type=int,default=42)
        if name=='run':r.add_argument('--request',required=True)
        if name=='simulate':
            r.add_argument('--dose',type=float,default=1000);r.add_argument('--interval',type=float,default=12);r.add_argument('--duration',type=float,default=2)
    args=p.parse_args()
    try:
        if args.command=='generate':result={'rows':generate(args.output,args.patients)}
        elif args.command=='download':result=download_demo(args.output)
        elif args.command=='prepare':result=prepare(args.input,args.output)
        elif args.command=='train':result=train(args.data,args.output,args.iterations)
        elif args.command=='serve':
            import uvicorn
            from .server import create_server
            uvicorn.run(create_server(args.model,args.output,args.provider,args.llm),host='127.0.0.1',port=args.port);return
        else:
            patient=Patient(**json.loads(Path(args.patient).read_text())) if args.patient else Patient()
            if args.command=='run':result=asyncio.run(KidneyApp(args.model,args.output,args.provider,args.llm).run(args.request,patient,args.hours,args.trajectories,args.seed))
            else:
                result=asyncio.run(simulate(KidneyModel(args.model),patient,Treatment(args.dose,args.interval,args.duration),args.hours,args.trajectories,args.seed))
                out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
                (out/'simulation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
        if args.command in ('run','simulate'):print(result.get('report',f"Finished {args.trajectories} trajectories"))
        else:print(json.dumps(result,ensure_ascii=False,indent=2))
    except (ValueError,OSError) as exc:p.exit(2,str(exc)+'\n')

if __name__=='__main__':main()
