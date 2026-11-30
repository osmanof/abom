import json
from typing import Union

from termcolor import colored

from core.iop.agent import AgentIOP
from core.iop.protocol import IOProtocol


class BaseAgent:
    def __init__(self, agent_name):
        self.name = agent_name

        self.iop_instance: AgentIOP | None = None
        self.port = 6379
        self.iop_session_id = "test_session"

    def init(self):
        self.iop_instance = AgentIOP(
            self.name
        )
        self.iop_instance.port = self.port
        self.iop_instance.iop_session_id = self.iop_session_id
        self.iop_instance.init()

    def run(self):
        self.init()
        print(
            colored(f"Agent `{self.name}` is running...", color="red")
        )

        self.iop_instance.start()
        print(
            colored(f"Agent `{self.name}` started!", color=(78, 138, 0))
        )

    def send(self, to_agent_name, data):
        self.iop_instance.send(
            to_agent_name,
            data
        )

    def stop(self):
        self.iop_instance.stop()
