from agents.base import BaseAgent


class Orchestrator(BaseAgent):
    def __init__(self,
                 name= 'orch-agent',
                 *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.name = name


    def initialize(self):
        return 1


