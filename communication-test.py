import secrets
import threading
import time

from agents.base import BaseAgent
from core.iop.agent import AgentIOP
from core.iop.protocol import get_topic_name
from core.mas import BaseMAS


class HandshakeAgent(BaseAgent):
    def init(self):
        self.iop_instance = AgentIOP(self.name)
        self.iop_instance.port = self.port
        self.iop_instance.iop_session_id = self.iop_session_id
        self.iop_instance.on_receive = self.on_receive

    def on_receive(self, from_channel, message):
        data = message.get("data")
        if (
            from_channel == get_topic_name(self.iop_session_id, self.name, "in")
            and message.get("sender") == "iop"
            and isinstance(data, dict)
            and data.get("type") == "handshake_request"
            and isinstance(data.get("request_id"), str)
        ):
            self.send("iop", {
                "type": "handshake_ack",
                "request_id": data["request_id"],
            })


class HandshakeMAS(BaseMAS):
    def __init__(self, agents, port=6379, timeout=5.0):
        super().__init__(agents, port=port)
        self.orch_iop.port = self.port
        self.orch_iop.on_receive = self.on_receive
        self.timeout = timeout
        self.request_id = secrets.token_urlsafe(16)
        self.confirmed = {name: threading.Event() for name in self.agents}
        self.all_connected = threading.Event()

    def on_receive(self, from_channel, message):
        sender = message.get("sender")
        data = message.get("data")
        if (
            sender in self.confirmed
            and from_channel == get_topic_name(self.session_id, sender, "out")
            and message.get("to") == "iop"
            and isinstance(data, dict)
            and data.get("type") == "handshake_ack"
            and data.get("request_id") == self.request_id
        ):
            if not self.confirmed[sender].is_set():
                print(f"[handshake] Агент {sender} подтвердил подключение.")
                self.confirmed[sender].set()
            if all(event.is_set() for event in self.confirmed.values()):
                self.all_connected.set()

    def main(self):
        deadline = time.monotonic() + self.timeout
        while not all(event.is_set() for event in self.confirmed.values()):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                missing = [name for name, event in self.confirmed.items()
                           if not event.is_set()]
                raise TimeoutError(
                    "Handshake: не ответили агенты: " + ", ".join(missing)
                )
            # Повторяем запросы: Redis Pub/Sub не хранит сообщения для
            # подписчиков, которые ещё не успели подключиться.
            for name, event in self.confirmed.items():
                if not event.is_set():
                    self.orch_iop.send(name, {
                        "type": "handshake_request",
                        "request_id": self.request_id,
                    })
            self.all_connected.wait(min(0.2, remaining))

        print(f"[handshake] Все агенты подключены: {len(self.confirmed)}. MAS готова.")

    def run(self):
        try:
            self.init()
            self.main()
        finally:
            # Завершаем тест и освобождаем потоки даже при таймауте.
            protocols = [agent.iop_instance for agent in self.agents.values()]
            protocols.append(self.orch_iop)
            for protocol in protocols:
                if protocol is None:
                    continue
                if protocol.thread is not None:
                    protocol.thread.stop()
                    protocol.thread.join()
                if protocol.pubsub is not None:
                    protocol.end()
                if protocol.client is not None:
                    protocol.client.close()


if __name__ == "__main__":
    liver_agent = HandshakeAgent("liver")
    kidney_agent = HandshakeAgent("kidney")
    heart_agent = HandshakeAgent("heart")

    mas = HandshakeMAS([liver_agent, kidney_agent, heart_agent])
    mas.run()
