import json

from core.iop.protocol import IOProtocol, get_topic_name


class OrchIOP(IOProtocol):
    def __init__(self, agents_list):
        super().__init__()
        self.agents_list = agents_list

    def set_subscriptions(self):
        self.subscriptions = {
            get_topic_name(
                self.iop_session_id,
                agent_name, "out"
            ): self.message_handler
            for agent_name in self.agents_list
        }

    def send(self, to_agent_name, data):
        try:
            payload = {
                "sender": "iop",
                "data": data
            }

            self.client.publish(
                get_topic_name(
                    self.iop_session_id,
                    to_agent_name, "in"),
                json.dumps(payload)
            )

        except Exception:
            pass

    #def on_receive(self, from_channel, data):
    #    print(f"[iop:{self.iop_session_id}] Получил сообщение от агента: {data}")


if __name__ == "__main__":
    iop = OrchIOP(["AGENT1", "agent2"])
    iop.start()

    iop.send("agent2", "This is a new message for agent2!")

