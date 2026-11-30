import asyncio
import tempfile
from pathlib import Path
import unittest
from mas_sim import State, Field, Value, Update, BaseAgent, BaseMAS, Store, Tool, Orchestrator

class RandomAgent(BaseAgent):
    def __init__(self, fail=False):super().__init__('agent',('x',),('x',));self.fail=fail
    async def step(self,state,time,dt,random):
        value=state.get('x')+random.random()
        if self.fail and time==2:self.fail=False;raise ValueError('interrupted')
        return self.update(state,{'x':value},time)

def initial():return State({'x':Field('m',0,100)},{'x':Value(1,'m',0,'input','observed')})

class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_resume_restores_random(self):
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder)/'state.sqlite')
            try:
                engine=BaseMAS([RandomAgent(True)],store)
                with self.assertRaises(ValueError):await engine.run('a',initial(),4,seed=34)
                resumed=await engine.run('a',initial(),4,seed=34,resume=True)
                fresh=await BaseMAS([RandomAgent()]).run('a',initial(),4,seed=34)
                self.assertEqual(resumed.dump(),fresh.dump())
                self.assertEqual(resumed.history('x'),fresh.history('x'))
                with self.assertRaises(ValueError):await engine.run('a',initial(),5,seed=34,resume=True)
            finally:store.close()

    async def test_atomic_units_and_rights(self):
        state=initial()
        for update in [Update('other',{'x':Value(2,'m',1,'other')}),Update('agent',{'x':Value(2,'cm',1,'agent')}),Update('agent',{'x':Value(2,'m',0,'agent')})]:
            with self.assertRaises(ValueError):state.apply([update],{'x':'agent'},1)
            self.assertEqual(state.get('x'),1)
        view=state.view(['x']);view._history['x'].append(Value(2,'m',1,'agent'))
        self.assertEqual(state.get('x'),1)

    async def test_single_writer(self):
        with self.assertRaises(ValueError):BaseMAS([RandomAgent(),RandomAgent()])

    async def test_tool_schema_before_execution(self):
        called=[]
        tool=Tool('test','',{'type':'object','properties':{'x':{'type':'number'}},'required':['x'],'additionalProperties':False},lambda x:called.append(x))
        with self.assertRaises(Exception):await tool.call({'x':'run shell'})
        self.assertEqual(called,[])
        await tool.call({'x':2});self.assertEqual(called,[2])

    async def test_orchestrator_never_runs_unknown_tool(self):
        class Gateway:
            async def complete(self,*args):return {'status':'execute','calls':[{'tool':'shell','arguments':{}}]}
        schema={'type':'object'}
        tool=Tool('test','',{'type':'object'},lambda:None)
        with self.assertRaises(ValueError):await Orchestrator(Gateway(),[tool],schema,'').run('test',{},'a')

    async def test_fixed_horizon_not_convergence(self):
        result=await BaseMAS([RandomAgent()]).run('a',initial(),48)
        self.assertEqual(len(result.history('x')),49)

    async def test_resume_before_first_commit(self):
        class FailOnce(RandomAgent):
            async def step(self,state,time,dt,random):
                if self.fail:self.fail=False;raise ValueError('before first step')
                return await super().step(state,time,dt,random)
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder)/'s.sqlite')
            try:
                engine=BaseMAS([FailOnce(True)],store)
                with self.assertRaises(ValueError):await engine.run('x',initial(),2)
                result=await engine.run('x',initial(),2,resume=True)
                self.assertEqual(len(result.history('x')),3)
            finally:store.close()
