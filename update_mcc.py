import hashlib
import io
import json
import os
import platform
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from config import HERE, load_config, log

RELEASES = "https://api.github.com/repos/MCCTeam/Minecraft-Console-Client/releases?per_page=30"
EXE = "Mcc.Cli.exe" if os.name == "nt" else "Mcc.Cli"


def mcc_folder(config):
    return HERE / Path(config["mcc_folder"]).expanduser()


def target():
    system = {"Windows": "win", "Linux": "linux", "Darwin": "osx"}.get(platform.system())
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        arch = "x64"
    elif machine in ("aarch64", "arm64"):
        arch = "arm64"
    elif machine.startswith("arm"):
        arch = "arm"
    else:
        arch = "x86"
    if system == "linux" and any(Path("/lib").glob("ld-musl-*")):
        system = "linux-musl"
    return f"{system}-{arch}"


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "benrybot"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def find_newest():
    ending = (f"-{target()}.zip", f"-{target()}.tar.gz")
    for release in json.loads(fetch(RELEASES)):
        files = {a["name"]: a["browser_download_url"] for a in release["assets"]}
        for name in files:
            if name.startswith("Mcc-") and name.endswith(ending) and "SHA256SUMS" in files:
                return release["tag_name"], name, files
    sys.exit(f"no mcc 2.0 download for {target()}")


def unpack(name, data):
    if name.endswith(".zip"):
        return zipfile.ZipFile(io.BytesIO(data)).read(EXE)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        return next(tar.extractfile(m).read() for m in tar if Path(m.name).name == EXE)


def plugin_hash():
    files = sorted((HERE / "plugin").glob("*"))
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()


def install_plugin(folder):
    plugins, marker = folder / "plugins", folder / "plugin.txt"
    marker.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        commands = Path(temp, "commands.txt")
        # forward slashes, mcc treats a backslash in quotes as an escape
        source = (HERE / "plugin").as_posix()
        commands.write_text(
            "/plugins uninstall benrybot\n"
            f'/plugins install "{source}" yes\n'
            "/plugins enable benrybot\n"
            "/exit\n",
            encoding="utf-8",
        )
        env = {**os.environ, "MCC_FILE_INPUT": "1", "MCC_INPUT_FILE": str(commands), "MCC_PLUGINS": str(plugins)}
        command = [folder / EXE, "setup", "-", "--configurations", temp, "--connection.auto-connect=false"]
        try:
            result = subprocess.run(
                command, cwd=folder, env=env, timeout=180,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
        except subprocess.TimeoutExpired:
            log.error("mcc took too long to install the plugin")
            return False

    lock = plugins / "plugins.lock.toml"
    if result.returncode or not lock.exists() or 'id = "benrybot"' not in lock.read_text(encoding="utf-8"):
        log.error(result.stdout.decode("utf-8", "replace"))
        return False
    marker.write_text(plugin_hash())
    return True


def plugin_installed(folder):
    marker = folder / "plugin.txt"
    return marker.exists() and marker.read_text() == plugin_hash()


def update(folder):
    exe, version = folder / EXE, folder / "version.txt"
    tag, name, files = find_newest()
    if exe.exists() and version.exists() and version.read_text().strip() == tag:
        log.info("already on the newest mcc (%s)", tag)
        return

    log.info("downloading mcc %s", tag)
    data = fetch(files[name])
    sums = dict(reversed(line.split()) for line in fetch(files["SHA256SUMS"]).decode().splitlines() if line)
    if hashlib.sha256(data).hexdigest() != sums.get(name):
        sys.exit("the download doesn't match its checksum, try again")

    folder.mkdir(parents=True, exist_ok=True)
    new = folder / (EXE + ".new")
    new.write_bytes(unpack(name, data))
    new.chmod(0o755)
    if exe.exists():
        os.replace(exe, folder / (EXE + ".old"))
        if version.exists():
            os.replace(version, folder / "version.old.txt")
    os.replace(new, exe)
    version.write_text(tag)

    log.info("installing the plugin")
    if install_plugin(folder):
        log.info("mcc %s is ready", tag)
    elif (folder / (EXE + ".old")).exists():
        log.warning("the plugin doesn't work with mcc %s yet, going back", tag)
        undo(folder)
    else:
        sys.exit("couldn't install the plugin")


def undo(folder):
    old = folder / (EXE + ".old")
    if not old.exists():
        sys.exit("there's no older mcc to go back to")
    os.replace(old, folder / EXE)
    (folder / "version.txt").unlink(missing_ok=True)
    if (folder / "version.old.txt").exists():
        os.replace(folder / "version.old.txt", folder / "version.txt")
    if not install_plugin(folder):
        sys.exit("couldn't install the plugin")
    log.info("back on the previous mcc")


if __name__ == "__main__":
    folder = mcc_folder(load_config())
    try:
        undo(folder) if sys.argv[1:] == ["undo"] else update(folder)
    except PermissionError:
        sys.exit("mcc is still running, stop the bot first")
    except OSError as e:
        sys.exit(f"couldn't download mcc: {e}")
