import json
import re
from contextlib import ExitStack

import aiohttp

from .config import Notice

LIMIT = 20_000_000


class TelegramError(Exception):
    def __init__(self, code, method, retry=0):
        self.code, self.retry = code, retry
        super().__init__(f"Telegram {method} HTTP {code}")


def button(text, action, style=None):
    value = {"text": text, "url" if action.startswith("https://") else "callback_data": action}
    if style:
        value["style"] = style
    return value


def keys(*rows):
    return {"inline_keyboard": [list(r) for r in rows if r]}


class Telegram:
    def __init__(self, token, session):
        self.api = "https://api.telegram.org/bot" + token + "/"
        self.files = "https://api.telegram.org/file/bot" + token + "/"
        self.session = session

    async def call(self, method, files=None, **data):
        with ExitStack() as stack:
            opts = {"json": data}
            if files:
                form = aiohttp.FormData()
                for key, value in data.items():
                    form.add_field(
                        key,
                        value if isinstance(value, str) else json.dumps(value, ensure_ascii=False),
                    )
                for name, path in files.items():
                    form.add_field(
                        name,
                        stack.enter_context(path.open("rb")),
                        filename=path.name,
                        content_type="video/mp4",
                    )
                opts = {"data": form}
            deadline = 100 if files else (40 if method == "getUpdates" else 9)
            try:
                async with self.session.post(
                    self.api + method,
                    **opts,
                    allow_redirects=False,
                    timeout=aiohttp.ClientTimeout(total=deadline),
                ) as r:
                    result = await r.json(content_type=None)
            except (aiohttp.ClientError, TimeoutError, ValueError) as e:
                raise TelegramError(0, method) from e
        if not result.get("ok"):
            if method == "editMessageText" and "not modified" in result.get("description", ""):
                return None
            raise TelegramError(
                result.get("error_code", 0),
                method,
                result.get("parameters", {}).get("retry_after", 0),
            )
        return result["result"]

    async def say(self, chat, text, markup=None, edit=None, silent=False):
        data = {
            "chat_id": chat,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if markup:
            data["reply_markup"] = markup
        if edit:
            try:
                return await self.call("editMessageText", **data, message_id=edit)
            except TelegramError as e:
                if e.code != 400:
                    raise
        return await self.call("sendMessage", **data, disable_notification=silent)

    async def download(self, fid, path):
        file = await self.call("getFile", file_id=fid)
        remote = file["file_path"]
        if (
            file.get("file_size", 0) > LIMIT
            or ".." in remote
            or not re.fullmatch(r"[a-zA-Z0-9_./-]+", remote)
        ):
            raise Notice("Выберите файл меньше 20 МБ.")
        async with self.session.get(
            self.files + remote, allow_redirects=False, timeout=aiohttp.ClientTimeout(total=30)
        ) as r:
            if r.status != 200:
                raise Notice("Telegram не отдал файл. Загрузите его ещё раз.")
            with path.open("wb") as stream:
                async for piece in r.content.iter_chunked(65536):
                    if stream.tell() + len(piece) > LIMIT:
                        raise Notice("Выберите файл меньше 20 МБ.")
                    stream.write(piece)
        return path

    async def album(self, uid, paths, starts, length, method):
        def stamp(t):
            return f"{t // 3600:d}:{(t // 60) % 60:02d}:{t % 60:02d}"

        media = [
            {
                "type": "video",
                "media": f"attach://clip{i}",
                "supports_streaming": True,
                "caption": f"🎬 {i + 1}/2  ·  {stamp(t)} – {stamp(t + length)}\nВыбор моментов — {method}",
            }
            for i, t in enumerate(starts)
        ]
        return await self.call(
            "sendMediaGroup",
            chat_id=uid,
            media=media,
            files={f"clip{i}": path for i, path in enumerate(paths)},
        )
