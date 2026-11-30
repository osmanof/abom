import json
from jsonschema import Draft202012Validator
from .model import StepContext

class Orchestrator:
    def __init__(self, gateway, tools, schema, instructions, validate_plan=None):
        self.gateway=gateway
        self.tools={t.name:t for t in tools}
        if len(self.tools)!=len(tools):raise ValueError('Unique tool names required')
        self.schema=schema
        self.validator=Draft202012Validator(schema)
        self.instructions=instructions
        self.validate_plan=validate_plan

    async def run(self, request, context, run_id):
        if not isinstance(request,str) or not 1<=len(request)<=4000:
            raise ValueError('Request must contain 1–4000 characters')
        catalog=[{'name':t.name,'description':t.description,'parameters':t.schema} for t in self.tools.values()]
        plan=await self.gateway.complete([
            {'role':'system','content':self.instructions+'\nReturn JSON matching this schema: '+json.dumps(self.schema,ensure_ascii=False)},
            {'role':'user','content':json.dumps({'request':request,'context':context,'tools':catalog},ensure_ascii=False)}],
            self.schema,StepContext(run_id,0,0),'orchestrator')
        self.validator.validate(plan)
        model_plan=plan
        if self.validate_plan is not None:
            plan=self.validate_plan(plan,request,context)
        result = await self.execute(plan)
        return dict(result, model_plan=model_plan)

    async def execute(self, plan):
        self.validator.validate(plan)
        if plan['status']!='execute':return {'plan':plan,'results':[]}
        # Validate the complete plan before any computational action.
        for call in plan['calls']:
            if call['tool'] not in self.tools:raise ValueError('Unknown tool')
            self.tools[call['tool']].validator.validate(call['arguments'])
        outputs=[]
        for call in plan['calls']:
            outputs.append({'tool':call['tool'],'arguments':call['arguments'],
                            'result':await self.tools[call['tool']].call(call['arguments'])})
        return {'plan':plan,'results':outputs}
