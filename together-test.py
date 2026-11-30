from core.iop.orch import OrchIOP

orch_iop = OrchIOP(["liver"])
orch_iop.start()

from core.iop.agent import AgentIOP

agent = AgentIOP("liver")
agent.start()
agent.send(
    to_agent_name="iop",
    data={
        "message": "hello world"
    }
)

orch_iop.send(
    to_agent_name="liver",
    data={
        "message": "hi!!!"
    }
)
