"""FFmpeg pipeline. Only local MP4 tracks enter the encoder."""

import json
from pathlib import Path

from .config import Notice
from .source import run


async def probe(path):
    raw = await run(
        "ffprobe",
        "-v",
        "error",
        "-protocol_whitelist",
        "file",
        "-format_whitelist",
        "mov,image2,png_pipe,jpeg_pipe,webp_pipe",
        "-of",
        "json",
        "-show_entries",
        "stream=codec_name,codec_type,width,height,duration:format=duration",
        path,
        timeout=10,
    )
    return json.loads(raw)


async def validate(path, kind):
    try:
        info = await probe(path)
        v = next(s for s in info["streams"] if s["codec_type"] == "video")
        if v["width"] * v["height"] > 9000000:
            raise ValueError()
        if kind == "banner" and v["codec_name"] not in ("mjpeg", "png", "webp"):
            raise ValueError()
        if kind == "loop" and (
            v["codec_name"] not in ("h264", "hevc", "av1", "mpeg4")
            or not 1 <= float(info["format"]["duration"]) <= 300
        ):
            raise ValueError()
    except (RuntimeError, ValueError, StopIteration, KeyError, TimeoutError) as e:
        raise Notice(
            "Нужна картинка JPG/PNG/WebP."
            if kind == "banner"
            else "Нужен MP4 от 1 секунды до 5 минут, лучше H.264."
        ) from e


def fit(w, h):
    return (
        f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,format=yuv420p"
    )


def local(path):
    return ["-protocol_whitelist", "file", "-threads", "1", "-i", str(path)]


async def render(tracks, length, out, banner=None, loop=None, ad=3, width=432):
    (vp, vo), (ap, ao) = tracks
    height = width * 16 // 9
    args = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-y",
        "-filter_complex_threads",
        "1",
        *local(vp),
        *local(ap),
    ]
    # Input fragment timestamps can start far into the original programme.
    video = (
        f"[0:v]setpts=PTS-STARTPTS,trim=start={vo:.6f}:duration={length},"
        f"setpts=PTS-STARTPTS,fps=30,tpad=stop_mode=clone:stop_duration=0.15,trim=duration={length},"
    )
    audio = (
        f"[1:a]asetpts=PTS-STARTPTS,atrim=start={ao:.6f}:duration={length},"
        "asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"apad=whole_dur={length},atrim=duration={length}[audio]"
    )
    filters = [audio]
    if loop:
        h = height // 2
        args += ["-stream_loop", "-1", *local(loop)]
        filters += [
            video + fit(width, h) + "[upper]",
            f"[2:v]setpts=PTS-STARTPTS,fps=30,trim=duration={length},"
            f"scale={width}:{h}:force_original_aspect_ratio=increase:force_divisible_by=2,"
            f"crop={width}:{h},setsar=1,format=yuv420p[lower]",
            "[upper][lower]vstack=inputs=2:shortest=1[base]",
        ]
    else:
        # Keep the entire picture in focus with a matching soft background.
        filters += [
            video + "split=2[wide][front]",
            f"[wide]scale={width // 4}:{height // 4}:force_original_aspect_ratio=increase,"
            f"crop={width // 4}:{height // 4},boxblur=10:2,eq=brightness=-0.16,"
            f"scale={width}:{height},setsar=1[bg]",
            f"[front]scale={width}:{height}:force_original_aspect_ratio=decrease:"
            "force_divisible_by=2,setsar=1[fg]",
            "[bg][fg]overlay=(W-w)/2:(H-h)/2:shortest=1,format=yuv420p,setsar=1[base]",
        ]
    v, a = "[base]", "[audio]"
    expected = length
    if banner:
        b = 3 if loop else 2
        half = length / 2
        expected += ad
        args += ["-loop", "1", "-framerate", "30", *local(banner)]
        filters += [
            "[base]split=2[vl][vr]",
            "[audio]asplit=2[al][ar]",
            f"[vl]trim=end={half},setpts=PTS-STARTPTS[v1]",
            f"[vr]trim=start={half},setpts=PTS-STARTPTS[v2]",
            f"[al]atrim=end={half},asetpts=PTS-STARTPTS[a1]",
            f"[ar]atrim=start={half},asetpts=PTS-STARTPTS[a2]",
            f"[{b}:v]trim=duration={ad},setpts=PTS-STARTPTS,{fit(width, height)}[still]",
            f"anullsrc=r=48000:cl=stereo,atrim=duration={ad},aformat=sample_fmts=fltp[silence]",
            "[v1][a1][still][silence][v2][a2]concat=n=3:v=1:a=1[video][sound]",
        ]
        v, a = "[video]", "[sound]"
    await run(
        *args,
        "-filter_complex",
        ";".join(filters),
        "-map",
        v,
        "-map",
        a,
        "-t",
        str(expected),
        "-c:v",
        "libx264",
        "-threads",
        "1",
        "-preset",
        "ultrafast",
        "-crf",
        "21",
        "-maxrate",
        "3600k",
        "-bufsize",
        "6000k",
        "-pix_fmt",
        "yuv420p",
        "-r",
        "30",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-movflags",
        "+faststart",
        "-map_metadata",
        "-1",
        out,
        timeout=180,
    )
    info = await probe(out)
    depths = {s["codec_type"]: float(s.get("duration") or 0) for s in info["streams"]}
    if out.stat().st_size > 48_000_000 or any(
        abs(depths.get(k, 0) - expected) > 0.25 for k in ("video", "audio")
    ):
        raise Notice("Фрагмент получился неполным. Попробуйте другую ссылку.")
    return Path(out)
