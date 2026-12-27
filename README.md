# benrybot

minecraft to discord chat bridge with [minecraft console client 2.0](https://github.com/MCCTeam/Minecraft-Console-Client/releases/tag/v2.0.0-early-access.13)  
doesn't need op, two-way chat, joins, deaths, advancements, live player list, tps in presence

this only works with mcc 2.0, which is still in early access

## requirements

- python 3.10+ ([windows](https://www.python.org/downloads/), ubuntu/debian: `sudo apt install python3-venv`)
- a server that allows bots
- an extra minecraft account

## quick setup

1. make a discord bot and invite it to your server (steps below)
2. download the zip from [releases](../../releases) and unzip it
3. open the setup wizard: on windows open `start.bat`, on linux type `bash start.sh` in the folder
4. paste the bot token (you won't see it when you paste), then the channel id and your minecraft server address
5. answer the rest of the questions, you'll probably want to customize it a bit (more info below)
6. sign in with the bot's microsoft account and you're good

after that, step 3 just starts the bot

don't share `.env` or the `mcc` folder, your tokens are in there

<details>
<summary>making the discord bot</summary>

1. go to the [discord developer portal](https://discord.com/developers/applications) and click New Application
2. go to Bot, turn on Message Content Intent and save
3. click Reset Token and copy the token (don't share it!!)
4. go to OAuth2, check `bot`, then check these perms: View Channels, Send Messages, Pin Messages, Read Message History, Add Reactions
5. open the link at the bottom to invite it to your server
6. copy the id of whatever channel you want it to post in. (turn developer mode on in discord and right click + copy the channel id)

</details>

<details>
<summary>more info</summary>

- prefix: when a player sends a message in discord, it shows up in minecraft as `[DC] player: hi`. you can change the `[DC]` to whatever you want
- player list: pinned in the chat channel, in its own channel, or off
- emoji: the ones on joins, deaths, advancements etc
- tps: puts the server tps in the bot's presence
- words to censor: turns them into `***`. minecraft's tos for servers and discord's tos are different, so depending on your chat you might need this
- mcc folder: leave it alone unless you already have mcc 2.0

</details>

<details>
<summary>link filter</summary>

only for links sent in minecraft. tries to block invites, ip loggers, shorteners, downloads and ips by default (list's in `linkfilter.py`), add your own or just block every link

</details>

<details>
<summary>custom emojis</summary>

type `\:emoji_name:` in discord, send it, paste what you get in the wizard (`<:emoji_name:1234567890>`)

</details>

<details>
<summary>setting the minecraft version</summary>

mcc gets it from your server (1.8.9 to 26.3 right now). to set it yourself change `Version = "auto"` in `mcc/configurations/client.toml`

</details>

<details>
<summary>changing settings and updating</summary>

settings: `python3 wizard.py` or edit `config.json`, then restart

new minecraft version: wait for mcc to update too, stop the bot, `python3 update_mcc.py` (add `undo` if that breaks it)

windows: `py` instead of `python3`

</details>

<details>
<summary>why did it react to my message</summary>

❌ bot's not on the minecraft server  
🚫 too many messages waiting, that one didn't go through

</details>
