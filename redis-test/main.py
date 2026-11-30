import subprocess
import time

subprocess.run(["brew", "services", "start", "redis"], capture_output=True)
time.sleep(1)

subprocess.run(["pm2", "delete", "all"], capture_output=True)

subprocess.run(["pm2", "start", "agent_one.py", "--name", "listener", "--interpreter", "python"])
subprocess.run(["pm2", "start", "agent_two.py", "--name", "talker", "--interpreter", "python"])

print("🚀 Система запущена! Введите для просмотра логов: pm2 logs")
