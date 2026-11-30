import json

from core.iop.protocol import IOProtocol, get_topic_name


class AgentIOP(IOProtocol):
    def __init__(self, agent_name):
        super().__init__()
        self.agent_name = agent_name

    def set_subscriptions(self):
        self.subscriptions = {
            get_topic_name(
                self.iop_session_id,
                self.agent_name, "in"
            ): self.message_handler
        }

    def send(self, to_agent_name, data):
        try:
            payload = {
                "sender": self.agent_name,
                "to": to_agent_name,
                "data": data
            }

            self.client.publish(
                get_topic_name(
                    self.iop_session_id,
                    self.agent_name, "out"),
                json.dumps(payload)
            )

        except Exception:
            pass

    def __repr__(self) -> str:
        return f"[AgentIOP for `{self.agent_name}` at {hex(id(self))}]"


if __name__ == "__main__":
    aiop = AgentIOP("agent2")
    aiop.start()

    aiop.send("iop", "This is a new message for OrchIOP!")
