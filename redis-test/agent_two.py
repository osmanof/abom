import redis
import time

client = redis.Redis(host='localhost', port=6379, decode_responses=True)
print("[Агент 2] Запущен и готов к отправке...", flush=True)

counter = 1
while True:
    message = input()
    client.publish('main_bus', message)
    print(f"[Агент 2] Отправил: {message}", flush=True)
    counter += 1
