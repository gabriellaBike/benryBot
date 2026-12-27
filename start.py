import os
import secrets
import signal
import socket
import subprocess
import sys
import time

import update_mcc
import wizard
from config import BAD_CONFIG, CONFIG_FILE, HERE, load_config, load_token, log, quit_with


def mcc_command(config, exe):
    host, _, port = config["server"].partition(":")
    command = [
        str(exe),
        f"--connection.host={host}",
        f"--connection.port={port or 25565}",
        "--connection.reconnect.max-attempts=-1",
        "--connection.reconnect.delay-seconds=10",
        "--connection.reconnect.backoff-factor=2",
        "--connection.reconnect.max-delay-seconds=120",
    ]
    for feature in ("terrain", "physics", "pathfinding", "inventory", "entity"):
        command.append(f"--gameplay.{feature}=false")
    return command


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Program:
    def __init__(self, name, command, cwd, env, **options):
        self.name = name
        self.command = command
        self.options = {"cwd": cwd, "env": env, **options}
        self.process = None
        self.delay = 5
        self.started = 0
        self.start_at = 0

    def check(self):
        if self.process is None:
            if time.monotonic() >= self.start_at:
                log.info("starting %s", self.name)
                self.process = subprocess.Popen(self.command, **self.options)
                self.started = time.monotonic()
            return
        code = self.process.poll()
        if code is None:
            return
        self.process = None
        if code == BAD_CONFIG and self.name == "bridge":
            sys.exit(BAD_CONFIG)
        if code == 0 and self.name == "mcc":
            sys.exit(0)
        if time.monotonic() - self.started > 60:
            self.delay = 5
        log.warning("%s stopped (code %s), restarting in %ss", self.name, code, self.delay)
        self.start_at = time.monotonic() + self.delay
        self.delay = min(self.delay * 2, 120)

    def stop(self):
        if self.process is None:
            return
        self.process.terminate()
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            self.process.kill()


def main():
    if not CONFIG_FILE.exists():
        wizard.main()
    config = load_config()
    if not load_token():
        quit_with("there's no token in .env, run wizard.py")
    if not config["server"]:
        quit_with("there's no server in config.json, run wizard.py")

    folder = update_mcc.mcc_folder(config)
    exe = folder / update_mcc.EXE
    if not exe.exists():
        quit_with(f"can't find mcc at {exe}, run update_mcc.py to download it")
    if not update_mcc.plugin_installed(folder):
        log.info("installing the plugin")
        if not update_mcc.install_plugin(folder):
            quit_with("mcc couldn't load the plugin")

    env = {**os.environ, "BENRYBOT_PORT": str(free_port()), "BENRYBOT_KEY": secrets.token_hex()}
    bridge = [sys.executable, "-u", str(HERE / "bridge.py")]
    programs = [
        Program("mcc", mcc_command(config, exe), folder, env),
        Program("bridge", bridge, HERE, env, stdin=subprocess.DEVNULL),
    ]

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    if os.name != "nt":
        signal.signal(signal.SIGHUP, lambda *_: sys.exit(0))
    try:
        while True:
            for program in programs:
                program.check()
            time.sleep(1)
    except KeyboardInterrupt:
        log.info("stopping")
    finally:
        for program in programs:
            program.stop()


if __name__ == "__main__":
    main()
