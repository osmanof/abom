import redis
import json
import sys


def send_message():
    client = redis.Redis(host='localhost', port=6379, decode_responses=True)

    payload = {
        "sender": "agent2",
        "action": "request",
        "data": {"text": "Hello from agent2"}
    }

    try:
        client.publish("agent2", json.dumps(payload, ensure_ascii=False))
        print("JSON сообщение от agent2 успешно отправлено.")
    except redis.exceptions.ConnectionError:
        print("Ошибка: Redis сервер не доступен.")
        sys.exit(1)


if __name__ == "__main__":
    send_message()
