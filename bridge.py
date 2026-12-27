import asyncio
import json
import os
import re
import sys
import time
from collections import deque

import discord

from config import STATE_FILE, load_config, load_token, log, quit_with, read_json, write_json
from linkfilter import is_blocked
from spam import ChatQueue, PlayerLimit

config = load_config()
CHAT_FORMAT = re.compile(config["chat_format"])

words = sorted(filter(None, config["blocked_words"]), key=len, reverse=True)
BLOCKED = re.compile("|".join(map(re.escape, words)), re.IGNORECASE) if words else None

to_minecraft = ChatQueue()
to_discord = deque(maxlen=200)
relayed = deque(maxlen=50)
player_limit = PlayerLimit()

DISCORD_ERRORS = (discord.DiscordException, OSError)

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents, allowed_mentions=discord.AllowedMentions.none())

channel = None
mcc = None
tasks = []

online = False
online_since = 0.0
joins = 0
me = None
players = set()

list_changed = asyncio.Event()
new_lines = asyncio.Event()
last_tps = float("-inf")


def emoji(kind):
    return f"{config['emoji'][kind]} " if config["emoji"][kind] else ""


def censor(text):
    return BLOCKED.sub(lambda m: "*" * len(m[0]), text) if BLOCKED else text


def plain(text):
    return re.sub(r"(https?://[^\s\\`*|\[\]]+)|([\\`*_~|\[\]])", lambda m: m[1] or "\\" + m[2], text)


def blocked_link(name, text):
    if is_blocked(f"{name} {text}", config["link_filter"]):
        log.info("blocked link from %s: %s", name, text[:100])
        return True
    return False


async def attempt(what, action, errors=DISCORD_ERRORS):
    try:
        return await action
    except errors as e:
        log.warning("couldn't %s: %r", what, e)
        return None


def say(text):
    to_discord.append(text[:2000])
    new_lines.set()


async def send_to_discord():
    while True:
        await new_lines.wait()
        text = to_discord.popleft()
        while to_discord and len(text) + len(to_discord[0]) < 2000:
            text += "\n" + to_discord.popleft()
        if not to_discord:
            new_lines.clear()
        await attempt("send to discord", channel.send(text, suppress_embeds=True))
        await asyncio.sleep(1)


def from_discord(name, text):
    if text in relayed:
        relayed.remove(text)
        return True
    return name == me and text.startswith(config["prefix"])


def on_chat(name, text, action=False):
    if from_discord(name, text):
        return
    if not player_limit.allow(name) or blocked_link(name, text):
        return
    name = name.replace("`", "'")
    text = plain(censor(text))
    say(f"* `{name}` {text}" if action else f"**`{name}`** → {text}")


def on_system(key, text):
    chat = CHAT_FORMAT.match(text)
    if chat:
        on_chat(chat[1], chat[2])
    elif key.startswith("death."):
        if blocked_link("a death message", text):
            return
        say(emoji("death") + plain(censor(text)))
    elif key.startswith("chat.type.advancement."):
        kind = key.rsplit(".", 1)[1]
        name, _, rest = text.partition(" ")
        say(f"{emoji('advancement' if kind == 'task' else kind)}`{name}` {plain(rest)}")


async def on_status(status):
    global online, online_since, joins, me, players, last_tps

    if status["online"] != online:
        online = status["online"]
        online_since = time.monotonic()
        players = set()
        list_changed.set()
        if online:
            say(f"{emoji('online')}connected to minecraft")
        else:
            say(f"{emoji('offline')}lost connection to minecraft")
    if not online:
        return
    me = status["me"]
    if status["joins"] != joins:
        joins = status["joins"]
        online_since = time.monotonic()
        players = set()

    now = {p for p in status["players"] if re.fullmatch(r"[.*]?\w{1,16}", p)} - {me}
    joined, left = now - players, players - now
    players = now
    if joined or left:
        list_changed.set()
    if time.monotonic() - online_since > 5:
        for name in sorted(left):
            say(f"{emoji('left')}`{name}` left")
        for name in sorted(joined):
            say(f"{emoji('joined')}`{name}` joined")

    if config["show_tps"] and status["tps"] and time.monotonic() - last_tps > 60:
        last_tps = time.monotonic()
        await client.change_presence(activity=discord.Game(f"{status['tps']:.1f} tps"))


async def handle(line):
    event = json.loads(line)
    if event["type"] == "status":
        await on_status(event)
    elif event["type"] == "chat":
        on_chat(event["name"], event["text"])
    elif event["type"] == "me":
        on_chat(event["name"], event["text"], action=True)
    elif event["type"] == "system":
        on_system(event["key"], event["text"])


async def listen():
    global mcc
    waiting = False
    while True:
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", os.environ["BENRYBOT_PORT"], limit=2**20)
            writer.write(os.environ["BENRYBOT_KEY"].encode() + b"\n")
            mcc = writer
            waiting = False
            log.info("connected to mcc")
            while line := await reader.readline():
                await attempt("read that from mcc", handle(line), Exception)
            log.warning("lost mcc, reconnecting")
        except OSError:
            if not waiting:
                log.info("waiting for mcc")
            waiting = True
        mcc = None
        await on_status({"online": False})
        await asyncio.sleep(3)


async def send_to_minecraft():
    while True:
        msg, text = await to_minecraft.next()
        if mcc is None or not online:
            await attempt("react", msg.add_reaction("❌"))
        else:
            relayed.append(text)
            mcc.write(text.encode() + b"\n")


def player_list():
    text = f"{emoji('players')}players online ({len(players)})"
    if not online:
        return f"{text}\n\nbot is offline"
    names = sorted(players, key=str.lower)
    for i, name in enumerate(names):
        line = f"\n• `{name}`"
        if len(text) + len(line) > 1950:
            return f"{text}\nand {len(names) - i} more"
        text += line
    return text


async def find_player_list():
    mode = config["player_list"]
    home = channel
    if mode == "channel":
        home = client.get_channel(config["player_list_channel"])
        if home is None:
            log.error("can't see the player list channel, check player_list_channel in config.json")

    old = read_json(STATE_FILE)
    if old:
        old_channel = client.get_channel(old["channel"])
        try:
            msg = await old_channel.fetch_message(old["message"]) if old_channel else None
        except discord.NotFound:
            msg = None
        if msg and home and mode != "off" and old_channel.id == home.id:
            if mode == "pinned" and not msg.pinned:
                await msg.pin()
            elif mode == "channel" and msg.pinned:
                await msg.unpin()
            return msg
        if msg:
            await msg.delete()
        STATE_FILE.unlink()

    if mode == "off" or home is None:
        return None
    msg = await home.send(player_list())
    write_json(STATE_FILE, {"channel": home.id, "message": msg.id})
    if mode == "pinned":
        await msg.pin()
    return msg


async def update_player_list():
    try:
        msg = await find_player_list()
    except DISCORD_ERRORS as e:
        log.error("couldn't set up the player list: %s", e)
        return
    while msg:
        await list_changed.wait()
        list_changed.clear()
        try:
            await msg.edit(content=player_list())
        except discord.NotFound:
            log.warning("someone deleted the player list, restart to make a new one")
            return
        except DISCORD_ERRORS as e:
            log.warning("couldn't update the player list, trying again in a minute: %s", e)
            list_changed.set()
            await asyncio.sleep(60)
        await asyncio.sleep(5)


@client.event
async def on_ready():
    global channel
    if channel:
        return
    channel = client.get_channel(config["channel"])
    if channel is None:
        log.error("can't see channel %s, check the id and the bot's permissions", config["channel"])
        return
    log.info("logged in, watching #%s", channel.name)
    tasks.append(asyncio.create_task(listen()))
    tasks.append(asyncio.create_task(send_to_minecraft()))
    tasks.append(asyncio.create_task(send_to_discord()))
    tasks.append(asyncio.create_task(update_player_list()))


@client.event
async def on_message(msg):
    if msg.author.bot or msg.channel.id != config["channel"]:
        return
    # the server kicks for § and control characters
    text = re.sub(r"[§\x00-\x1f\x7f]", " ", msg.clean_content)
    text = re.sub(r"<a?(:\w+:)\d+>", r"\1", text)
    text = " ".join(text.split())
    if not text or text.startswith("/"):
        return

    name = re.sub(r"[§\x00-\x1f\x7f]", "", msg.author.display_name)
    text = censor(f"{config['prefix']} {name}: {text}").lstrip("/ ").rstrip()
    raw = text.encode("utf-16-le")
    if len(raw) > 512:
        text = raw[:506].decode("utf-16-le", "ignore") + "..."

    if mcc is None or not online:
        await attempt("react", msg.add_reaction("❌"))
        return
    if not to_minecraft.add(msg.author.id, (msg, text)):
        await attempt("react", msg.add_reaction("🚫"))


if __name__ == "__main__":
    if "BENRYBOT_PORT" not in os.environ:
        quit_with("run start.py instead")
    sys.stdout.reconfigure(errors="replace")
    try:
        client.run(load_token(), log_handler=None)
    except discord.LoginFailure:
        quit_with("discord didn't accept the token, run wizard.py to change it")
    except discord.PrivilegedIntentsRequired:
        quit_with("turn on Message Content Intent for the bot in the discord developer portal")
