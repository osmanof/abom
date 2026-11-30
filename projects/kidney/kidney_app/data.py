"""Training rows and automatic public-data download. Synthetic provenance is explicit."""
from pathlib import Path
import hashlib
import json
import urllib.request
import numpy as np
import pandas as pd
from .clinical import Treatment, drug_step, clearance

FEATURES=['creatinine','pressure','pulse','concentration','auc24','age','weight','female','creatinine_age']


def generate(path, patients=240, hours=72, seed=12):
    rng=np.random.default_rng(seed);rows=[]
    for i in range(patients):
        age=float(rng.integers(25,86));weight=float(rng.uniform(50,115));female=int(rng.integers(0,2))
        baseline=float(rng.uniform(.65,1.5));scr=baseline;pressure=float(rng.uniform(58,95));pulse=float(rng.uniform(65,120));c=0.;total=0.;areas=[0.]
        tr=Treatment(float(rng.choice([0,500,1000,1500])),float(rng.choice([12,24])),2.)
        for t in range(hours+1):
            auc=total-areas[max(0,t-24)]
            rows.append(dict(patient_id=f'synthetic-{i:04}',episode_id=f'synthetic-{i:04}',time=float(t),creatinine=scr,
                             pressure=pressure,pulse=pulse,concentration=c,auc24=auc,age=age,weight=weight,female=female,
                             creatinine_age=0.,observed=1))
            delta=.0015*(70-pressure)+.00003*auc-.035*(scr-baseline)+rng.normal(0,.018)
            new_scr=scr*np.exp(delta)
            c,area=drug_step(c,clearance(scr,age,weight,'female' if female else 'male'),.7*weight,t,1,tr)
            total+=area;areas.append(total);scr=float(np.clip(new_scr,.3,7.5))
            pressure=float(np.clip(pressure+.1*(75-pressure)+rng.normal(0,1.2),45,130))
            pulse=float(np.clip(pulse+.1*(85-pulse)+rng.normal(0,1),40,170))
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);pd.DataFrame(rows).to_csv(path,index=False)
    path.with_suffix('.source.json').write_text(json.dumps({'kind':'synthetic','generator':'toy-v1','patients':patients,'hours':hours,'seed':seed,'clinical_validation':False},indent=2))
    return len(rows)


def training_rows(path):
    frame=pd.read_csv(path)
    required={'patient_id','episode_id','time','observed',*FEATURES}
    if not required<=set(frame):raise ValueError('Missing columns: '+str(sorted(required-set(frame))))
    if frame[['patient_id','episode_id','time']].isna().any().any():raise ValueError('Missing identifiers/time')
    if frame.duplicated(['patient_id','episode_id','time']).any():raise ValueError('Duplicate episode timestamps')
    if not np.isfinite(frame['time']).all():raise ValueError('Invalid timestamps')
    frame=frame.sort_values(['patient_id','episode_id','time']).reset_index(drop=True)
    for name in FEATURES:
        frame[name]=pd.to_numeric(frame[name],errors='raise')
        if np.isinf(frame[name]).any():raise ValueError('Infinite feature')
    if (frame['creatinine'].dropna()<=0).any():raise ValueError('Creatinine must be positive')
    if (frame['creatinine_age'].dropna()<0).any():raise ValueError('Future observation in features')
    group=frame.groupby(['patient_id','episode_id'])
    next_scr=group['creatinine'].shift(-1);next_time=group['time'].shift(-1);observed=group['observed'].shift(-1)
    # Only actual next-hour measurements become targets. No forward-filled targets.
    valid=(np.isclose(next_time-frame['time'],1)) & (observed==1) & next_scr.notna() & frame.creatinine.notna() & (frame.creatinine_age<=24)
    result=frame.loc[valid].copy()
    result['target']=np.log(next_scr[valid]/frame.loc[valid,'creatinine'])
    if len(result)<100 or result.patient_id.nunique()<15:
        raise ValueError(f'Insufficient observed hourly targets: {len(result)} rows, {result.patient_id.nunique()} patients; need 100 rows / 15 patients')
    return result


def download_demo(root):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    base='https://physionet.org/files/mimic-iv-demo/2.2/'
    files=['LICENSE.txt','SHA256SUMS.txt','hosp/patients.csv.gz','hosp/labevents.csv.gz','icu/icustays.csv.gz','icu/chartevents.csv.gz']
    manifest={'source':base,'version':'2.2','files':{}}
    for name in files:
        target=root/name;target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists():
            tmp=target.with_suffix(target.suffix+'.part')
            try:
                with urllib.request.urlopen(base+name,timeout=30) as response,tmp.open('wb') as out:
                    while block:=response.read(1024*1024):out.write(block)
                tmp.replace(target)
            finally:
                tmp.unlink(missing_ok=True)
        manifest['files'][name]=hashlib.sha256(target.read_bytes()).hexdigest()
    expected={}
    for line in (root/'SHA256SUMS.txt').read_text().splitlines():
        digest,name=line.split(maxsplit=1);expected[name.lstrip('*').removeprefix('./')]=digest
    for name,digest in manifest['files'].items():
        if name in expected and digest!=expected[name]:raise ValueError('Checksum mismatch: '+name)
    (root/'download.json').write_text(json.dumps(manifest,indent=2))
    return manifest
