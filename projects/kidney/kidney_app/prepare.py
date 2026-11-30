"""MIMIC raw-table adapter for the SCr-only branch, never a clinical cohort claim."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from .data import FEATURES


def prepare(root, output):
    root=Path(root)
    def read(name,**kw):
        for suffix in ('.csv.gz','.csv'):
            path=root/(name+suffix)
            if path.exists():return pd.read_csv(path,**kw)
        raise FileNotFoundError(f'Missing MIMIC table: {name}')
    patients=read('hosp/patients').set_index('subject_id')
    stays=read('icu/icustays')
    labs=read('hosp/labevents',usecols=['subject_id','hadm_id','itemid','charttime','storetime','valuenum','valueuom'])
    labs=labs[labs.itemid.isin([50912,51009]) & labs.valuenum.notna()].copy()
    # Use result availability, not only specimen collection time.
    labs['time']=pd.concat([pd.to_datetime(labs.charttime),pd.to_datetime(labs.storetime)],axis=1).max(axis=1)
    labs.loc[(labs.itemid==50912)&(labs.valueuom.str.lower()=='umol/l'),'valuenum']/=88.4
    valid=((labs.itemid==50912)&labs.valueuom.str.lower().isin(['mg/dl','umol/l']))|((labs.itemid==51009)&labs.valueuom.str.lower().isin(['ug/ml','mg/l']))
    labs=labs[valid & (labs.valuenum>0)]
    # Stream chartevents rather than requiring full MIMIC in memory.
    parts=[]
    reader=read('icu/chartevents',usecols=['stay_id','itemid','charttime','storetime','valuenum'],chunksize=500000)
    ids=[220045,220052,220181,226512,224639]
    for chunk in reader:
        chunk=chunk[chunk.itemid.isin(ids) & chunk.valuenum.notna()].copy()
        chunk['time']=pd.concat([pd.to_datetime(chunk.charttime),pd.to_datetime(chunk.storetime)],axis=1).max(axis=1)
        parts.append(chunk)
    chart=pd.concat(parts,ignore_index=True) if parts else pd.DataFrame(columns=['stay_id','itemid','time','valuenum'])
    rows=[];included=0
    for stay in stays.itertuples():
        person=patients.loc[stay.subject_id];start=pd.Timestamp(stay.intime).ceil('h');end=min(pd.Timestamp(stay.outtime),start+pd.Timedelta(hours=72))
        age=float(person.anchor_age+start.year-person.anchor_year)
        if not 18<=age<=100:continue
        local=labs[(labs.subject_id==stay.subject_id)&(labs.hadm_id==stay.hadm_id)].sort_values('time')
        scr=local[local.itemid==50912];vanco=local[local.itemid==51009];events=chart[chart.stay_id==stay.stay_id].sort_values('time')
        if len(scr)<2:continue
        included+=1
        def last(table,time,max_age=24):
            before=table[(table.time<=time)&(table.time>=time-pd.Timedelta(hours=max_age))]
            if before.empty:return np.nan,np.nan
            row=before.iloc[-1];return float(row.valuenum),(time-row.time).total_seconds()/3600
        for t in pd.date_range(start,end,freq='h'):
            creatinine,obs_age=last(scr,t)
            pressure,_=last(events[events.itemid.isin([220052,220181])],t,6)
            pulse,_=last(events[events.itemid==220045],t,6)
            weight,_=last(events[events.itemid.isin([226512,224639])],t,72)
            concentration,_=last(vanco,t)
            observed=int(((scr.time>t-pd.Timedelta(hours=1))&(scr.time<=t)).any())
            rows.append(dict(patient_id=str(stay.subject_id),episode_id=str(stay.stay_id),time=(t-start).total_seconds()/3600,
                             creatinine=creatinine,creatinine_age=obs_age,pressure=pressure,pulse=pulse,weight=weight,
                             concentration=concentration,auc24=np.nan,age=age,female=int(person.gender=='F'),observed=observed))
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True);pd.DataFrame(rows).to_csv(output,index=False)
    source={'kind':'mimic-scr-only','version':'read from supplied source; verify release before use','stays':included,'rows':len(rows),
            'clinical_validation':False,'scope':'Adult ICU SCr branch, NOT the vancomycin treatment cohort',
            'limitations':['No infusion reconstruction or observed AUC','No RRT exclusion implemented','No sepsis cohort selection','No interpolation of targets','Sparse hourly labels; training may correctly refuse insufficient data']}
    output.with_suffix('.source.json').write_text(json.dumps(source,indent=2))
    return source
