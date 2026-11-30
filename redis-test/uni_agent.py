import redis
import threading

client = redis.Redis(host='localhost', port=6379, decode_responses=True)

def receive():
    pubsub = client.pubsub()
    pubsub.subscribe('agent2')

    for message in pubsub.listen():
        if message['type'] == 'message':
            channel = message['channel']
            data = message['data']
            print(f"\n[{channel}] Получено: {data}", flush=True)


def send():
    while True:
        channel = input("Канал: ")
        message = input("Сообщение: ")

        client.publish(channel, message)


thread = threading.Thread(target=receive, daemon=True)
thread.start()

send()


# каждому агенту создать свой канал связи
