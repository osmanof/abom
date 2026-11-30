import secrets

from termcolor import colored

from agents.base import BaseAgent
from core.iop.orch import OrchIOP

from copy import deepcopy


class BaseMAS:
    def __init__(self, agents: list[BaseAgent], port=6379):
        self.port = port
        self.session_id = secrets.token_urlsafe(8)
        self.agents = self.get_agents(agents)
        self.mas_name = "base-mas"

        self.orch_iop = OrchIOP(
            agents_list=list(self.agents.keys())
        )
        self.orch_iop.iop_session_id = self.session_id

    def get_agents(self, agents):
        result = dict()

        for agent in agents:
            _agent = deepcopy(agent)
            _agent.name = _agent.name + secrets.token_urlsafe(4)
            _agent.iop_session_id = self.session_id
            _agent.port = self.port
            result[_agent.name] = _agent

        return result

    def run_agents(self):
        for agent in self.agents.values():
            agent.run()
            print(
                colored(f"Agent `{agent.name}` with session id `{agent.iop_session_id}` and port `{agent.port}`",
                        color="yellow",
                        attrs=['italic'])
            )
            print()

    def init(self):
        self.orch_iop.start()
        print(
            colored("OrchIOP started!", color=(78, 138, 0))
        )

        print(
            colored("OrchIOP is subscribed to\n\n\t{}\n\nwith session id `{}` and port `{}`".format(
                '\n\t'.join(list(self.orch_iop.subscriptions.keys())),
                self.session_id,
                self.orch_iop.port
            ), color="yellow", attrs=['italic'])
        )
        print()

        self.run_agents()

    def run(self):
        self.init()
        print(
            colored(f"MAS `{self.mas_name}` is ready to work!", color="green", attrs=['bold', 'italic'])
        )
        self.main()

    def main(self, *args, **kwargs):
        print(
            colored("This is a BaseMAS object and actually it does nothing. "
              "Implement your own MAS object inherited from BaseMAS.", color="green", attrs=['bold'])
        )
        print()



