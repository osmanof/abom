from agents.base import BaseAgent
from agents.orchestrator import Orchestrator
from core.mas import BaseMAS

liver_agent = BaseAgent(
    name="liver"
)

orchestrator = Orchestrator()

base_mas = BaseMAS(
    orchestrator,
    agents=[liver_agent]
)

if __name__ == "__main__":
    with base_mas as mas:
        mas.run_agents()
