#  Moon-Userbot - telegram userbot
#  Copyright (C) 2020-present Moon Userbot Organization
#
#  This program is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program.  If not, see <https://www.gnu.org/licenses/>.


import os
import shutil
from pathlib import Path

from pyrogram import Client, filters
from pyrogram.types import Message

from utils import modules_help, prefix

AUTH_COOKIE_NAMES = {
    "SAPISID",
    "SSID",
    "HSID",
    "APISID",
    "SID",
    "LSID",
    "__Secure-1PSID",
    "__Secure-3PSID",
}
COOKIES_PATH = Path.cwd() / "www.youtube.com_cookies.txt"


def _parse_cookies(content: str):
    names = []
    for line in content.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        names.append(parts[5])
    return len(names), bool(set(names) & AUTH_COOKIE_NAMES)


@Client.on_message(
    filters.command(["setytcookies"], prefix) & filters.me & filters.private
)
async def setytcookies(client: Client, message: Message):
    if not message.reply_to_message or not message.reply_to_message.document:
        return await message.edit(
            "<b>Reply to a cookies.txt file</b> with this command.\n"
            "Use Saved Messages only — never send cookies in a group."
        )
    me = await client.get_me()
    if message.chat.id != me.id:
        return await message.edit(
            "<b>Use Saved Messages only</b> for cookies.\n"
            "Delete that file message now — it is visible here."
        )
    document = message.reply_to_message.document
    if not (document.file_name or "").lower().endswith(".txt"):
        return await message.edit(
            "<b>Invalid file:</b> reply to a <code>.txt</code> cookies file."
        )
    if getattr(document, "file_size", 0) and document.file_size > 1_000_000:
        return await message.edit("<b>Invalid file:</b> file too large.")
    await message.edit("<b>Importing cookies...</b>")
    downloaded = await message.reply_to_message.download()
    try:
        content = Path(downloaded).read_text(encoding="utf-8", errors="ignore")
    finally:
        try:
            os.remove(downloaded)
        except OSError:
            pass
    try:
        await message.reply_to_message.delete()
    except Exception:
        pass
    count, has_auth = _parse_cookies(content)
    if count < 5 or not has_auth:
        return await message.edit(
            "<b>Invalid cookies.txt:</b> login cookies not found (SAPISID/SID/SSID).\n"
            "Export while logged in to youtube.com and try again. Existing file unchanged."
        )
    if COOKIES_PATH.exists():
        shutil.copy2(
            COOKIES_PATH, COOKIES_PATH.with_name(COOKIES_PATH.name + ".bak")
        )
    tmp_path = COOKIES_PATH.with_name(COOKIES_PATH.name + ".tmp")
    tmp_path.write_text(content, encoding="utf-8")
    os.chmod(tmp_path, 0o600)
    os.replace(tmp_path, COOKIES_PATH)
    await message.edit(
        f"<b>YouTube cookies updated</b> ({count} cookies, login cookies present).\n"
        "The file message was deleted. Test with <code>play</code> in a group."
    )


modules_help["ytcookies"] = {
    "setytcookies": "Reply to a cookies.txt file in Saved Messages to import YouTube cookies for musicbot yt-dlp. Never send cookies in a group.",
}
