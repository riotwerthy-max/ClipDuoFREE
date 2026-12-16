"""Small in-host diagnostic. No Telegram token required."""

import asyncio
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import aiohttp

from . import media, source
from .config import Notice


async def diagnose(session, vid):
    start = time.monotonic()
    stage = "метаданные YouTube"
    try:
        async with asyncio.timeout(240):
            info = await source.metadata(vid)
            stage = "выборочная загрузка"
            with TemporaryDirectory() as tmp:
                folder = Path(tmp)
                tracks, starts, length, method = await source.parts_for(session, info, 8, folder)
                size = sum(f.stat().st_size for f in folder.iterdir())
                stage = "проверка монтажа FFmpeg"
                for i, pair in enumerate(tracks):
                    await media.render(pair, length, folder / f"demo{i}.mp4")
        return (
            f"✅ Тест прошёл за {round(time.monotonic() - start)} сек.\n"
            f"Исходник — {int(info['duration'])} сек. Отрезки с {starts[0]} и {starts[1]} сек.\n"
            f"Выбор — {method}. Данные дорожек на диске — {size / 1e6:.1f} МБ.\n"
            f"Собрано два пробных клипа по {length} сек. Пробные файлы удалены."
        ), True
    except Notice as e:
        return f"⚠️ Этап «{stage}». {e}", False
    except (TimeoutError, RuntimeError, aiohttp.ClientError, OSError, ValueError):
        return f"⚠️ Не выполнен этап «{stage}». Проверьте сеть и версию yt-dlp.", False


async def main():
    vid = source.video_id(sys.argv[1]) if len(sys.argv) == 2 else None
    if not vid:
        raise SystemExit("Передайте одну ссылку на открытый ролик YouTube.")
    async with aiohttp.ClientSession(trust_env=True) as session:
        message, ok = await diagnose(session, vid)
        print(message)
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
