import getpass
import re
import sys

import update_mcc
from config import CONFIG_FILE, DEFAULTS, clean_prefix, load_config, load_token, log, save_token, write_json


def ask(question, current=""):
    answer = input(f"{question} [{current}]: " if current else f"{question}: ").strip()
    return answer or current


def yes(question, current=True):
    while True:
        answer = input(f"{question} [{'Y/n' if current else 'y/N'}]: ").strip().lower()
        if not answer:
            return current
        if answer[0] in "yn":
            return answer[0] == "y"


def ask_id(question, current):
    while True:
        answer = ask(question, str(current or ""))
        if re.fullmatch(r"\d{17,20}", answer):
            return int(answer)
        log.info("  that's not an id. turn on developer mode in discord, right click the channel, copy id")


def ask_token(current):
    while True:
        hint = " [enter to keep the saved one]" if current else ""
        token = getpass.getpass(f"discord bot token, it won't show as you paste{hint}: ").strip() or current
        if token.count(".") == 2:
            return token
        log.info("  that doesn't look like a bot token")


def ask_prefix(config):
    log.info("\ndiscord messages look like this in minecraft:  %s Steve: hello", config["prefix"])
    while answer := ask("type something else to put before the name, or enter to keep it"):
        prefix = clean_prefix(answer)
        if prefix and prefix.lower() != "none":
            config["prefix"] = prefix
            return
        log.info("  it needs something there so the bot can tell which messages came from discord")


def ask_player_list(config):
    choices = {"1": "pinned", "2": "channel", "3": "off"}
    log.info("\nplayer list:\n  1. pinned message in the chat channel\n  2. its own channel\n  3. off")
    current = next(k for k, v in choices.items() if v == config["player_list"])
    while (answer := ask("which one", current)) not in choices:
        pass
    config["player_list"] = choices[answer]
    if answer == "2":
        current = config["player_list_channel"]
        if current == config["channel"]:
            current = 0
        while (channel := ask_id("player list channel id", current)) == config["channel"]:
            log.info("  that's the chat channel, the player list needs a different one")
        config["player_list_channel"] = channel


def ask_emoji(config):
    if not yes("\nuse emoji in messages?", any(config["emoji"].values())):
        config["emoji"] = dict.fromkeys(DEFAULTS["emoji"], "")
        return
    if not any(config["emoji"].values()):
        config["emoji"] = dict(DEFAULTS["emoji"])
    if not yes("change any of them?", False):
        return
    log.info("enter keeps the current one, 'none' removes it")
    log.info("for a custom emoji, type \\:its_name: in discord, send it and paste what comes out")
    for kind, current in config["emoji"].items():
        answer = ask(f"  {kind}", current)
        config["emoji"][kind] = "" if answer.lower() == "none" else answer


def add_links(question, current):
    if current:
        log.info("  on the list now: %s", ", ".join(current))
    answer = ask(f"  {question}, separated by commas. enter to skip" + (", 'clear' to empty the list" if current else ""))
    if answer.lower() == "clear":
        return []
    return list(dict.fromkeys(current + [x.strip() for x in answer.split(",") if x.strip()]))


def ask_links(config):
    links = config["link_filter"]
    links["enabled"] = yes("\nblock bad links from minecraft?", links["enabled"])
    if not links["enabled"] or not yes("change what it blocks, or add your own links?", False):
        return
    links["block_suspicious"] = yes("block suspicious links? (invites, ip loggers, link shorteners, downloads)", links["block_suspicious"])
    links["block_my_list"] = yes("block links on your own list?", links["block_my_list"])
    if links["block_my_list"]:
        links["my_list"] = add_links("links to block", links["my_list"])
    links["block_ips"] = yes("block possible ip addresses?", links["block_ips"])
    links["block_all"] = yes("block every other link too?", links["block_all"])
    if any(links[name] for name in ("block_suspicious", "block_my_list", "block_ips", "block_all")):
        links["allowed"] = add_links("links to always allow", links["allowed"])


def run():
    config = load_config()
    token = ask_token(load_token())
    config["channel"] = ask_id("chat channel id", config["channel"])
    while not (server := ask("minecraft server address", config["server"])):
        pass
    config["server"] = server
    ask_prefix(config)

    ask_player_list(config)
    ask_emoji(config)

    config["show_tps"] = yes("\nshow server tps in the bot's status?", config["show_tps"])
    ask_links(config)
    words = ask("words to censor, separated by commas, or 'none'", ", ".join(config["blocked_words"]))
    if words.lower() == "none":
        words = ""
    config["blocked_words"] = [w.strip() for w in words.split(",") if w.strip()]

    config["mcc_folder"] = ask("\nmcc 2.0 folder, it gets downloaded if it's not there", config["mcc_folder"])
    save_token(token)
    write_json(CONFIG_FILE, config)
    log.info("saved to .env and config.json\n")

    folder = update_mcc.mcc_folder(config)
    if not (folder / update_mcc.EXE).exists():
        try:
            update_mcc.update(folder)
        except OSError as e:
            sys.exit(f"couldn't download mcc: {e}. try update_mcc.py later")


def main():
    sys.stdout.reconfigure(errors="replace")
    try:
        run()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nstopped")


if __name__ == "__main__":
    main()
