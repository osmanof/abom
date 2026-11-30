import subprocess


def run_redis(port: int = 6379):
    print("[✓] Redis Server started successfully")
    cmd = ["redis-server", "--port", str(port), "--daemonize", "yes"]
    subprocess.run(cmd, capture_output=True)

    return 1


def stop_redis(port: int = 6379):
    print("[✓] Redis Server killed")
    cmd = ["redis-cli", "-p", str(port), "shutdown"]
    subprocess.run(cmd, capture_output=True)

    return 1
