from core.iop.agent import AgentIOP

agent = AgentIOP("liver")
agent.start()
agent.send(
    to_agent_name="iop",
    data={
        "message": "hello world"
    }
)
