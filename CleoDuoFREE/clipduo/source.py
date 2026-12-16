"""YouTube metadata, moment ranking and bounded DASH MP4 range reads."""

import asyncio
import json
import math
import os
import re
import signal
import struct
import sys
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

import aiohttp
from yarl import URL

from .config import Notice

BAD_SOURCE = "YouTube не отдал видео. Проверьте, что ссылка открывается без входа, или попробуйте другой ролик."
NO_PARTS = "У ролика нет доступных фрагментов нужного формата. Целиком его скачивать не буду."
HOOKS = re.compile(
    r"вдруг|оказал|неожидан|никогда|секрет|смотри|лучш|побед|финал|смешн|рекорд|ошибк|почему|[!?]|laugh|surpris|secret|best|reveal|win\b|final|amazing|why\b",
    re.I,
)
SKIP = re.compile(r"реклам|спонсор|вступлен|интро|подпиш|sponsor|intro|subscribe|outro", re.I)


def video_id(text):
    text = text.strip()
    if len(text) > 2048 or any(c.isspace() for c in text):
        return None
    try:
        u = urlsplit(text if "://" in text else "https://" + text)
        if u.scheme not in ("http", "https") or u.username or u.password or u.port:
            return None
        parts = u.path.strip("/").split("/")
        if u.hostname == "youtu.be" and len(parts) == 1:
            val = parts[0]
        elif u.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"):
            if parts == ["watch"]:
                val = parse_qs(u.query).get("v", [""])[0]
            elif len(parts) == 2 and parts[0] in ("shorts", "embed", "live", "v"):
                val = parts[1]
            else:
                return None
        else:
            return None
        return val if re.fullmatch(r"[a-zA-Z0-9_-]{11}", val) else None
    except ValueError:
        return None


async def run(*cmd, timeout=60):
    # No shell. The tool subprocess does not inherit Telegram credentials.
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        in (
            "PATH",
            "HOME",
            "LANG",
            "PYTHONPATH",
            "TMPDIR",
            "SSL_CERT_FILE",
            "DENO_DIR",
            "REQUESTS_CA_BUNDLE",
            "http_proxy",
            "HTTP_PROXY",
            "https_proxy",
            "HTTPS_PROXY",
            "NO_PROXY",
            "no_proxy",
        )
    }
    proc = await asyncio.create_subprocess_exec(
        *map(str, cmd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
        start_new_session=True,
    )
    try:
        stdout, _stderr = await asyncio.wait_for(proc.communicate(), timeout)
    finally:
        if proc.returncode is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await proc.wait()
    if proc.returncode:
        # The command and stderr may contain signed URLs.
        raise RuntimeError(f"{os.path.basename(str(cmd[0]))} exited {proc.returncode}")
    return stdout


async def metadata(vid):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{11}", vid):
        raise Notice(BAD_SOURCE)
    try:
        raw = await run(
            sys.executable,
            "-m",
            "yt_dlp",
            "--ignore-config",
            "--no-playlist",
            "--skip-download",
            "--no-cache-dir",
            "--js-runtimes",
            "node",
            "--no-warnings",
            "--compat-options",
            "no-certifi",
            "--socket-timeout",
            "9",
            "--retries",
            "1",
            "--extractor-retries",
            "1",
            "--dump-single-json",
            "--",
            "https://www.youtube.com/watch?v=" + vid,
            timeout=65,
        )
        data = json.loads(raw)
    except (RuntimeError, ValueError) as e:
        raise Notice(BAD_SOURCE) from e
    if data.get("id") != vid or data.get("live_status") in ("is_live", "is_upcoming", "post_live"):
        raise Notice("Нужна запись завершённого видео, доступная без входа.")
    if not 24 <= float(data.get("duration") or 0) <= 43200:
        raise Notice("Выберите запись длиной от 24 секунд до 12 часов.")
    return data


def trusted(url, domain):
    try:
        u = urlsplit(url)
        return (
            u.scheme == "https"
            and u.hostname
            and not u.username
            and not u.password
            and not u.port
            and (u.hostname == domain or u.hostname.endswith("." + domain))
        )
    except ValueError:
        return False


async def captions(session, data):
    for group in ("subtitles", "automatic_captions"):
        tracks = data.get(group) or {}
        for lang in dict.fromkeys([data.get("language"), "ru-orig", "ru", "en-orig", "en"]):
            url = next(
                (
                    f["url"]
                    for f in tracks.get(lang, [])
                    if f.get("ext") == "json3" and trusted(f.get("url", ""), "youtube.com")
                ),
                None,
            )
            if not url:
                continue
            try:
                async with (
                    asyncio.timeout(5),
                    session.get(URL(url, encoded=True), allow_redirects=False) as r,
                ):
                    if r.status != 200:
                        return []
                    raw = bytearray()
                    async for piece in r.content.iter_chunked(65536):
                        raw.extend(piece)
                        if len(raw) > 3_000_000:
                            return []
                    events = json.loads(raw).get("events") or []
                    return [
                        (e["tStartMs"] / 1000, "".join(s.get("utf8", "") for s in e["segs"]))
                        for e in events
                        if e.get("segs") and "tStartMs" in e
                    ]
            except (ValueError, KeyError, TypeError, aiohttp.ClientError, TimeoutError):
                return []
    return []


def moments(data, target, transcript=()):
    total = float(data["duration"])
    length = min(target, int(total * 0.30))
    maxstart = max(0, math.floor(total - length - 0.5))
    candidates = [(0.01, 0.24 * total - length / 2), (0.01, 0.72 * total - length / 2)]
    method = "разные части записи"
    for t, text in transcript:
        if text.strip() and not SKIP.search(text):
            candidates.append((0.6 + min(3, len(HOOKS.findall(text))) * 0.45, t - length * 0.25))
            method = "субтитры"
    for item in data.get("chapters") or []:
        title = item.get("title", "")
        if item.get("start_time") is not None and not SKIP.search(title):
            candidates.append((1 + bool(HOOKS.search(title)), item["start_time"]))
            method = "главы" if not transcript else "главы и субтитры"
    heat = data.get("heatmap") or []
    for i, item in enumerate(heat):
        if any(item.get(k) is None for k in ("value", "start_time", "end_time")):
            continue
        center = (item["start_time"] + item["end_time"]) / 2
        if center < min(6, total * 0.05) or item["value"] < 0.03:
            continue
        # Compare with neighbours to avoid a whole plateau or end credits.
        local = [x.get("value") or 0 for x in heat[max(i - 4, 0) : i + 5]]
        if item["value"] < max(local) or center > total - min(20, total * 0.055):
            continue
        score = 2.2 + 3 * item["value"] + 6 * (item["value"] - sum(local) / len(local))
        candidates.append((score, center - length * 0.4))
        method = "повторные просмотры"
    ranked = [(score, max(0, min(maxstart, round(t)))) for score, t in candidates]
    first = max(ranked, key=lambda x: x[0])[1]
    pool = [(s, t) for s, t in ranked if abs(first - t) >= length + 1]
    # Penalize neighbouring peaks of the same event.
    second = max(
        pool,
        key=lambda p: p[0] * min(1, abs(p[1] - first) / (length * 2)),
        default=(0, maxstart if first < maxstart / 2 else 0),
    )[1]
    return sorted([first, second]), length, method


def formats(data):
    usable = [
        f
        for f in data.get("formats", [])
        if f.get("protocol") == "https"
        and not f.get("has_drm")
        and trusted(f.get("url", ""), "googlevideo.com")
    ]
    video = [
        f
        for f in usable
        if f.get("ext") == "mp4"
        and f.get("acodec") == "none"
        and 140 <= (f.get("height") or 0) <= 1280
        and (f.get("width") or 0) <= 1920
    ]
    audio = [
        f
        for f in usable
        if f.get("ext") == "m4a"
        and f.get("vcodec") == "none"
        and (f.get("audio_channels") or 2) <= 2
    ]
    video.sort(
        key=lambda f: (
            abs(min(f.get("width") or 480, f["height"]) - 480),
            not str(f.get("vcodec")).startswith("avc"),
            (f.get("fps") or 30) > 30,
        )
    )
    audio.sort(
        key=lambda f: (
            not str(f["format_id"]).startswith("140"),
            -(f.get("language_preference") or 0),
            "drc" in f["format_id"],
        )
    )
    if not video or not audio:
        raise Notice(NO_PARTS)
    return video, audio


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    offset: int
    size: int


def index_mp4(buf):
    """Parse ISO BMFF sidx v0/v1. Preserve ftyp + moov, omit obsolete sidx."""
    pos = 0
    while pos + 8 <= len(buf):
        size, kind = struct.unpack_from(">I4s", buf, pos)
        if size < 8 or size > 1_000_000:
            raise Notice(NO_PARTS)
        if pos + size > len(buf):
            return None
        if kind == b"sidx":
            version = buf[pos + 8]
            if version not in (0, 1) or b"moov" not in buf[:pos]:
                raise Notice(NO_PARTS)
            (scale,) = struct.unpack_from(">I", buf, pos + 16)
            start, delta = struct.unpack_from(">QQ" if version else ">II", buf, pos + 20)
            p = pos + (36 if version else 28)
            (count,) = struct.unpack_from(">H", buf, p + 2)
            offset = pos + size + delta
            if not count or not scale or p + 4 + 12 * count > pos + size:
                raise Notice(NO_PARTS)
            segments = []
            for i in range(count):
                n, ticks = struct.unpack_from(">II", buf, p + 4 + i * 12)
                if n >> 31 or not n or not ticks:
                    raise Notice(NO_PARTS)
                segments.append(Segment(start / scale, (start + ticks) / scale, offset, n))
                start += ticks
                offset += n
            return buf[:pos], segments
        if kind not in (b"ftyp", b"moov", b"free", b"pdin", b"styp"):
            raise Notice(NO_PARTS)
        pos += size
    return None


async def read_range(session, fmt, start, end):
    if start < 0 or end < start or end - start >= 5_000_000:
        raise Notice(NO_PARTS)
    headers = {
        k: v
        for k, v in fmt.get("http_headers", {}).items()
        if k.lower() in ("user-agent", "accept", "accept-language", "referer", "origin")
    }
    headers.update({"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"})
    async with session.get(
        URL(fmt["url"], encoded=True),
        headers=headers,
        allow_redirects=False,
        timeout=aiohttp.ClientTimeout(total=18),
    ) as r:
        # Never accept a server's fallback to an entire file.
        cr = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", r.headers.get("Content-Range", ""))
        if (
            r.status != 206
            or not cr
            or int(cr[1]) != start
            or int(cr[2]) != end
            or end - start + 1 >= int(cr[3])
        ):
            if r.status in (403, 429):
                raise Notice(
                    f"Сервер YouTube отклонил запрос (HTTP {r.status}). Попробуйте позже или выберите другое видео."
                )
            raise Notice(NO_PARTS if r.status in (200, 206) else BAD_SOURCE)
        return await r.content.readexactly(end - start + 1)


async def parallel(*tasks):
    group = [asyncio.create_task(t) for t in tasks]
    try:
        return await asyncio.gather(*group)
    finally:
        for t in group:
            if not t.done():
                t.cancel()
        await asyncio.gather(*group, return_exceptions=True)


async def track(session, choices, starts, length, folder, kind):
    for fmt in choices[:3]:
        try:
            head = await read_range(session, fmt, 0, 8191)
            index = index_mp4(head)
            if index is None:
                head += await read_range(session, fmt, len(head), 131071)
                index = index_mp4(head)
            if not index:
                raise Notice(NO_PARTS)
            init, parts = index
            windows = [[s for s in parts if s.end > t and s.start < t + length] for t in starts]
            if any(not w for w in windows) or len(set().union(*windows)) >= len(parts):
                raise Notice(NO_PARTS)
            if any(sum(s.size for s in window) > 60_000_000 for window in windows):
                raise Notice(NO_PARTS)

            async def fetch(i, window, init=init, fmt=fmt):
                path = folder / f"{kind}{i}.mp4"
                last = window[-1].offset + window[-1].size
                with path.open("wb") as stream:
                    stream.write(init)
                    for a in range(window[0].offset, last, 4_000_000):
                        stream.write(
                            await read_range(session, fmt, a, min(last - 1, a + 3_999_999))
                        )
                return path, max(0, starts[i] - window[0].start)

            return await parallel(*(fetch(i, w) for i, w in enumerate(windows)))
        except (
            aiohttp.ClientError,
            TimeoutError,
            asyncio.IncompleteReadError,
            Notice,
            struct.error,
        ) as e:
            failure = e
            if isinstance(e, Notice) and "429" in str(e):
                break
    if isinstance(failure, Notice):
        raise failure
    raise Notice(BAD_SOURCE) from failure


async def parts_for(session, data, target, folder):
    video, audio = formats(data)
    subs = await captions(session, data) if not data.get("heatmap") else []
    starts, length, method = moments(data, target, subs)
    v, a = await parallel(
        track(session, video, starts, length, folder, "v"),
        track(session, audio, starts, length, folder, "a"),
    )
    return list(zip(v, a, strict=True)), starts, length, method
