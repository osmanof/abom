from agents.base import BaseAgent
from core.mas import BaseMAS

liver_agent = BaseAgent("liver")


test_mas = BaseMAS(
    [liver_agent],
)

test_mas.run()
