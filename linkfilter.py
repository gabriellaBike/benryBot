import re
import unicodedata
from urllib.parse import unquote

INVISIBLE = re.compile(r"[\u00ad\u200b-\u200f\u2060-\u2064\ufeff]")
LINK = re.compile(r"[a-z][a-z0-9+.-]*://[^\s<>()\[\]\"'`|]+"
                  r"|[\w-]+(?:\.[\w-]+)+(?::\d+)?(?:[/?#][^\s<>()\[\]\"'`|]*)?")
IP = re.compile(r"(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)")
ENDINGS = {
    "com", "net", "org", "gg", "io", "me", "co", "xyz", "info", "biz", "dev", "app", "tv", "ly", "link",
    "site", "online", "shop", "store", "club", "fun", "live", "to", "cc", "ru", "uk", "de", "us", "eu",
}

SUSPICIOUS = [
    "discord.gg", "discord.com/invite", "discordapp.com/invite",
    "grabify", "iplogger", "blasze",
    "tinyurl.com", "bit.ly", "t.co", "shorturl.at", "is.gd", "rb.gy", "ow.ly", "buff.ly",
    "adf.ly", "bc.vc", "shorte.st", "linkvertise.com",
    ".exe", ".zip", ".jar", ".rar", ".bat", ".sh", ".py", ".msi", ".dmg", ".apk",
]


def clean(text):
    text = unicodedata.normalize("NFKC", text)
    return INVISIBLE.sub("", text).lower()


def split_link(link):
    link = unquote(link)
    scheme = re.match(r"[a-z][a-z0-9+.-]*://", link)
    if scheme:
        link = link[scheme.end():]

    end = re.search(r"[/?#\\]", link)
    host = link[:end.start()] if end else link
    path = link[end.start():] if end else ""

    host = host.rpartition("@")[2]
    host = host.partition(":")[0]
    path = re.sub(r"/+", "/", path)
    return host.strip(".,!?;*_~"), path.rstrip(".,!?;*_~"), bool(scheme)


def has_file_ending(ending, path):
    return re.search(re.escape(ending) + r"(?![\w-])", path) is not None


def matches(entry, host, path, scheme):
    entry = entry.strip().lower()
    if "://" in entry:
        entry = entry.partition("://")[2] or entry
    if not entry:
        return False
    if entry.startswith("."):
        return (scheme or path != "") and has_file_ending(entry, path)
    if "." not in entry:
        return entry in host + path

    site, _, page = entry.partition("/")
    if host != site and not host.endswith("." + site):
        return False
    page = page.strip("/")
    if not page:
        return True
    page = "/" + page
    return path == page or path.startswith((page + "/", page + "?", page + "#"))


def on_list(entries, host, path, scheme):
    return any(matches(entry, host, path, scheme) for entry in entries)


def is_ip(host, scheme):
    return IP.fullmatch(host) is not None or (scheme and host.isdigit())


def is_website(host, scheme):
    return scheme or host.rpartition(".")[2] in ENDINGS


def is_blocked(text, settings):
    if not settings["enabled"]:
        return False
    blocked = []
    if settings["block_suspicious"]:
        blocked += SUSPICIOUS
    if settings["block_my_list"]:
        blocked += settings["my_list"]

    for link in LINK.findall(clean(text)):
        host, path, scheme = split_link(link)
        if on_list(settings["allowed"], host, path, scheme):
            continue
        if on_list(blocked, host, path, scheme):
            return True
        if is_ip(host, scheme):
            if settings["block_ips"]:
                return True
        elif settings["block_all"] and is_website(host, scheme):
            return True
    return False
