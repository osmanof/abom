import asyncio
import json
import math
from pathlib import Path
import tempfile
import unittest
import numpy as np
import pandas as pd
from kidney_app.clinical import *
from kidney_app.data import generate,training_rows
from kidney_app.model import train,KidneyModel
from kidney_app.simulation import simulate
from kidney_app.app import PLAN
from jsonschema import validate

class ClinicalTests(unittest.TestCase):
    def test_units(self):self.assertAlmostEqual(creatinine_to_mg_dl(88.4,'umol/L'),1)
    def test_kdigo_boundaries(self):
        for value,stage in [(1,0),(1.3,1),(1.5,1),(2,2),(3,3)]:self.assertEqual(kdigo([(0,1),(1,value)],1,1),stage)
        self.assertEqual(kdigo([(0,4),(1,4)],4,1),0) # high stable SCr alone is not acute injury
        self.assertEqual(kdigo([(0,1)],1,0,rrt=True),3)
        self.assertEqual(kdigo([(0,1),(1,1),(99,10)],1,1),0)
    def test_pk_analytic_and_mass(self):
        end,auc=pk_step(10,2,20,0,3)
        self.assertAlmostEqual(end,10*math.exp(-.3))
        self.assertAlmostEqual(auc,100*(1-math.exp(-.3)))
        self.assertAlmostEqual(20*(10-end),2*auc)
        end,auc=pk_step(0,0,20,100,2);self.assertEqual(end,10);self.assertEqual(auc,10)
    def test_infusion_fractional_boundary(self):
        tr=Treatment(1000,12,1.5)
        first,a=drug_step(0,2,50,0,1,tr);second,b=drug_step(first,2,50,1,1,tr)
        expected,_=pk_step(0,2,50,1000/1.5,1.5);expected,_=pk_step(expected,2,50,0,.5)
        self.assertAlmostEqual(second,expected)
    def test_invalid_treatment(self):
        with self.assertRaises(ValueError):Treatment(1000,0,2)
        treatment = Treatment(4000, 1, 2)
        end, auc = drug_step(0, 0, 100, 0, 2, treatment)
        self.assertAlmostEqual(end, 60)
        self.assertAlmostEqual(auc, 50)
        with self.assertRaises(ValueError):Patient(creatinine=float('nan'))
    def test_plan_status(self):
        with self.assertRaises(Exception):validate({'status':'request_missing_data','message':'x','calls':[{'tool':'simulate','arguments':{'drug':'vancomycin','dose':1000,'interval':12,'duration':2}}]},PLAN)

class TrainingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.root=Path(cls.tmp.name);cls.csv=cls.root/'data.csv'
        generate(cls.csv,patients=30,hours=24);cls.info=train(cls.csv,cls.root/'model',iterations=30)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_patient_split_and_source(self):
        split=self.info['split'];self.assertFalse(set(split['train'])&set(split['test']));self.assertFalse(set(split['validation'])&set(split['test']))
        self.assertEqual(self.info['source']['kind'],'synthetic')
        self.assertEqual(self.info['metrics']['rows']['test'],6*24)
    def test_targets_not_forward_filled(self):
        df=pd.read_csv(self.csv);df['observed']=0;path=self.root/'missing.csv';df.to_csv(path,index=False)
        with self.assertRaises(ValueError):training_rows(path)
    def test_future_age_rejected(self):
        df=pd.read_csv(self.csv);df.loc[0,'creatinine_age']=-1;path=self.root/'future.csv';df.to_csv(path,index=False)
        with self.assertRaises(ValueError):training_rows(path)
    def test_episode_boundary_not_target(self):
        rows=training_rows(self.csv)
        self.assertEqual(len(rows),30*24)
    def test_fixed_seed_rollout_and_auc(self):
        model=KidneyModel(self.root/'model')
        async def run():return await simulate(model,Patient(),Treatment(1000,12,2),26,4,42)
        a=asyncio.run(run());b=asyncio.run(run());self.assertEqual(a,b)
        self.assertEqual(a['hours'][-1],26)
        self.assertTrue(all(v>=0 for v in a['curves']['concentration']['low']))
    def test_progress_starts_before_first_trajectory_finishes(self):
        model = KidneyModel(self.root/'model')
        progress = []
        result = asyncio.run(simulate(model, Patient(), Treatment(1000, 12, 2), 8, 4, 42,
                                      on_progress=progress.append))
        self.assertEqual(progress[0]['completed'], 0)
        self.assertEqual(progress[0]['result']['hours'], [0, 1])
        self.assertEqual(progress[-1]['completed'], 4)
        self.assertEqual(progress[-1]['result']['hours'], result['hours'])
        self.assertEqual(progress[-1]['result']['curves'], result['curves'])
    def test_model_tamper_rejected(self):
        import shutil
        path=self.root/'tampered';shutil.copytree(self.root/'model',path)
        with (path/'kidney.cbm').open('ab') as f:f.write(b'bad')
        with self.assertRaises(ValueError):KidneyModel(path)

class PrepareTests(unittest.TestCase):
    def test_availability_and_hourly_targets(self):
        from kidney_app.prepare import prepare
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'hosp').mkdir();(root/'icu').mkdir()
            pd.DataFrame([dict(subject_id=1,anchor_age=60,anchor_year=2020,gender='M')]).to_csv(root/'hosp/patients.csv',index=False)
            pd.DataFrame([dict(subject_id=1,hadm_id=2,stay_id=3,intime='2020-01-01 00:00',outtime='2020-01-01 04:00')]).to_csv(root/'icu/icustays.csv',index=False)
            pd.DataFrame([
             dict(subject_id=1,hadm_id=2,itemid=50912,charttime='2020-01-01 00:00',storetime='2020-01-01 00:00',valuenum=1,valueuom='mg/dL'),
             dict(subject_id=1,hadm_id=2,itemid=50912,charttime='2020-01-01 01:00',storetime='2020-01-01 03:00',valuenum=176.8,valueuom='umol/L')]).to_csv(root/'hosp/labevents.csv',index=False)
            pd.DataFrame([dict(stay_id=3,itemid=220045,charttime='2020-01-01 00:00',storetime='2020-01-01 00:00',valuenum=90)]).to_csv(root/'icu/chartevents.csv',index=False)
            prepare(root,root/'out.csv');df=pd.read_csv(root/'out.csv')
            self.assertEqual(df.loc[df.time==2,'creatinine'].iloc[0],1)
            self.assertEqual(df.loc[df.time==3,'creatinine'].iloc[0],2)
            self.assertEqual(df.loc[df.time==2,'observed'].iloc[0],0)
            self.assertEqual(df.loc[df.time==3,'observed'].iloc[0],1)
            self.assertTrue(df.auc24.isna().all())

class RequestTests(unittest.TestCase):
    def plan(self,dose=1000,interval=12,duration=2):return {'status':'execute','message':'ok','calls':[{'tool':'simulate','arguments':{'drug':'vancomycin','dose':dose,'interval':interval,'duration':duration}}]}
    def test_invented_defaults_blocked(self):
        from kidney_app.request import validate_plan
        self.assertEqual(validate_plan(self.plan(),'Симулируй ванкомицин.',{})['status'],'request_missing_data')
    def test_units_and_mismatch(self):
        from kidney_app.request import validate_plan
        text='Ванкомицин 1 г каждые 12 часов, инфузия 120 минут.'
        self.assertEqual(validate_plan(self.plan(),text,{})['status'],'execute')
        self.assertEqual(validate_plan(self.plan(1500),text,{})['calls'][0]['arguments']['dose'],1000)
    def test_prescription_rejected(self):
        from kidney_app.request import validate_plan
        self.assertEqual(validate_plan(self.plan(),'Подбери оптимальную дозу ванкомицина 1000 мг каждые 12 часов, инфузия 2 часа.',{})['status'],'reject')
