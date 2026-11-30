import json
from pprint import pprint

import redis

from termcolor import colored

def get_topic_name(session_id, agent_name, in_out):
    return f"session:{session_id}:{agent_name}:{in_out}"


class IOProtocol:
    def __init__(self):
        self.pubsub = None
        self.client = None
        self.subscriptions = None
        self.thread = None

        self.iop_session_id = "test_session"
        self.port = 6379

    def init(self):
        self.client = redis.Redis(host='localhost', port=self.port, decode_responses=True)
        self.pubsub = self.client.pubsub()

        self.set_subscriptions()

    def set_subscriptions(self):
        self.subscriptions = list()

    def send(self, to_agent_name, data):
        pass

    def on_receive(self, from_channel, data):
        agent_name = "(" + ":".join(from_channel.split(':')[-2:]) + ")"
        print(f"$[{agent_name}:{self.iop_session_id[-4:]}:{self.port}]: ")
        pprint(data["data"])
        with open("file.txt", "a") as f:
            f.write(f"{from_channel}:{self.port}]:\n{data['data']}")

    def message_handler(self, message):
        try:
            payload = message["data"]
            from_channel = message["channel"]

            data = json.loads(payload)
            self.on_receive(from_channel, data)

        except Exception as e:
            print(f'tried. Ошибка: {e}')

    def start(self):
        print(
            colored("IOProtocol initialization...", color="red")
        )
        self.init()

        try:
            self.pubsub.subscribe(**self.subscriptions)

            self.thread = self.pubsub.run_in_thread(sleep_time=0.001, daemon=False)
            print(
                colored("IOProtocol started!", color=(138, 60, 0))
            )
            return self

        except redis.exceptions.ConnectionError as e:
            print(f"Не удалось подключиться к Redis: {e}")

    def end(self):
        if self.thread and self.thread.is_alive():
            self.thread.stop()
        self.pubsub.unsubscribe(*self.subscriptions)
        self.pubsub.close()
