import json
import logging
import os
import re
import sys
from pathlib import Path

logging.basicConfig(format="%(message)s", level=logging.INFO, stream=sys.stdout)
log = logging.getLogger("benrybot")

HERE = Path(__file__).resolve().parent
ENV_FILE = HERE / ".env"
CONFIG_FILE = HERE / "config.json"
STATE_FILE = HERE / "state.json"

BAD_CONFIG = 2

DEFAULTS = {
    "channel": 0,
    "server": "",
    "mcc_folder": "mcc",
    "prefix": "[DC]",
    "player_list": "pinned",
    "player_list_channel": 0,
    "show_tps": True,
    "link_filter": {
        "enabled": True,
        "block_all": False,
        "block_suspicious": True,
        "block_ips": True,
        "block_my_list": True,
        "my_list": [],
        "allowed": [],
    },
    "blocked_words": [],
    "chat_format": r"^<([^>]+)> (.+)$",
    "emoji": {
        "players": "📋",
        "joined": "👋",
        "left": "🚪",
        "death": "☠️",
        "advancement": "⭐",
        "challenge": "🏆",
        "goal": "🌟",
        "online": "🟢",
        "offline": "🔴",
    },
}


def quit_with(message):
    log.error(message)
    sys.exit(BAD_CONFIG)


def read_json(path):
    if not path.exists():
        return {}
    try:
        # notepad likes to add a BOM
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        quit_with(f"{path.name} is broken ({e}), fix it or delete it")


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def load_token():
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "DISCORD_TOKEN":
                return value.strip().strip("\"'")
    return ""


def save_token(token):
    ENV_FILE.write_text(f"DISCORD_TOKEN={token}\n", encoding="utf-8")


def check_filters(config):
    links = config["link_filter"]
    for name in ("enabled", "block_all", "block_suspicious", "block_ips", "block_my_list"):
        if type(links[name]) is not bool:
            quit_with(f"link_filter {name} in config.json has to be true or false")
    for name in ("my_list", "allowed"):
        if not isinstance(links[name], list) or not all(isinstance(x, str) for x in links[name]):
            quit_with(f"link_filter {name} in config.json has to be a list of text")


def clean_prefix(text):
    return re.sub(r"[§\x00-\x1f\x7f]", "", str(text)).strip().lstrip("/ ")


def load_config():
    saved = read_json(CONFIG_FILE)
    config = {**DEFAULTS, **saved}
    for name in ("emoji", "link_filter"):
        if not isinstance(saved.get(name, {}), dict):
            quit_with(f"{name} in config.json has to look like {{...}}")
        config[name] = {**DEFAULTS[name], **saved.get(name, {})}
    if config.pop("block_links", True) is False and "link_filter" not in saved:
        config["link_filter"]["enabled"] = False
    check_filters(config)
    config["prefix"] = clean_prefix(config["prefix"]) or DEFAULTS["prefix"]
    try:
        re.compile(config["chat_format"])
    except re.error as e:
        quit_with(f"chat_format in config.json isn't valid: {e}")
    if config["player_list"] not in ("pinned", "channel", "off"):
        quit_with("player_list in config.json has to be pinned, channel or off")
    return config
