"""语音合成：默认用 edge-tts（音色自然、完全够用），失败时回落到 Windows 自带语音。

生成的音频都会缓存到 data/audio_cache，同一个句子第二次播放是秒开的。
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import hashlib
import os
import subprocess
from pathlib import Path

from .config import AUDIO_DIR, load_settings

MAX_CACHE_FILES = 600

_EDGE_OK: bool | None = None


def _cache_path(text: str, voice: str, rate: str, ext: str) -> Path:
    digest = hashlib.sha1(f"{voice}|{rate}|{text}".encode("utf-8")).hexdigest()[:20]
    return AUDIO_DIR / f"{digest}.{ext}"


def _run_async(coro):
    """在可能有/没有事件循环的环境里跑协程（Streamlit 里两种情况都可能）。"""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _edge_synthesize(text: str, voice: str, rate: str) -> bytes:
    import edge_tts

    async def collect() -> bytes:
        communicate = edge_tts.Communicate(text, voice, rate=rate)
        buffer = bytearray()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                buffer.extend(chunk["data"])
        return bytes(buffer)

    return _run_async(collect())


def _sapi_synthesize(text: str, out_path: Path, rate_slow: bool = True) -> bytes:
    """Windows 自带语音（离线兜底），输出 wav。"""
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.Rate = {-3 if rate_slow else 0}; "
        "try { $s.SelectVoiceByHints('NotSet', 'NotSet', 0, [System.Globalization.CultureInfo]::GetCultureInfo('en-US')) } catch {}; "
        "$s.SetOutputToWaveFile($env:TTS_OUT); "
        "$s.Speak($env:TTS_TEXT); "
        "$s.Dispose()"
    )
    env = dict(os.environ)
    env["TTS_OUT"] = str(out_path)
    env["TTS_TEXT"] = text
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        env=env,
        timeout=60,
        capture_output=True,
        check=False,
    )
    if out_path.exists():
        return out_path.read_bytes()
    return b""


def _cleanup_cache() -> None:
    try:
        files = sorted(AUDIO_DIR.glob("*.mp3")) + sorted(AUDIO_DIR.glob("*.wav"))
        if len(files) <= MAX_CACHE_FILES:
            return
        files.sort(key=lambda item: item.stat().st_mtime)
        for path in files[: len(files) - MAX_CACHE_FILES]:
            path.unlink(missing_ok=True)
    except OSError:
        pass


def synthesize(text: str, voice: str | None = None, rate: str | None = None) -> tuple[bytes, str]:
    """把文本合成语音，返回 (音频字节, 格式)。格式是 "audio/mp3" 或 "audio/wav"。"""
    global _EDGE_OK
    text = (text or "").strip()
    if not text:
        return b"", "audio/mp3"

    settings = load_settings()
    voice = voice or settings.get("voice", "en-US-AriaNeural")
    rate = rate or settings.get("rate", "-12%")

    cached = _cache_path(text, voice, rate, "mp3")
    if cached.exists():
        return cached.read_bytes(), "audio/mp3"
    cached_wav = _cache_path(text, voice, rate, "wav")
    if cached_wav.exists():
        return cached_wav.read_bytes(), "audio/wav"

    if _EDGE_OK is not False:
        try:
            audio = _edge_synthesize(text, voice, rate)
            if audio:
                cached.write_bytes(audio)
                _EDGE_OK = True
                _cleanup_cache()
                return audio, "audio/mp3"
            _EDGE_OK = False
        except Exception:  # noqa: BLE001 - 网络/服务异常都走兜底
            _EDGE_OK = False

    try:
        audio = _sapi_synthesize(text, cached_wav)
        if audio:
            return audio, "audio/wav"
    except Exception:  # noqa: BLE001
        pass
    return b"", "audio/mp3"


def audio_duration(audio: bytes, audio_format: str = "audio/mp3") -> float | None:
    """音频时长（秒）。用不上精确值的地方拿它做参考，失败就返回 None。"""
    if not audio:
        return None
    try:
        import io

        from pydub import AudioSegment

        fmt = "mp3" if "mp3" in audio_format else "wav"
        segment = AudioSegment.from_file(io.BytesIO(audio), format=fmt)
        return len(segment) / 1000.0
    except Exception:  # noqa: BLE001 - 没有 ffmpeg 时静默降级
        return None


def preview_voice(voice: str, rate: str = "-5%") -> bytes:
    sample = "Hi there! Let's practice English together today."
    audio, _ = synthesize(sample, voice=voice, rate=rate)
    return audio


def is_online_tts_available() -> bool:
    audio, _ = synthesize("hello")
    return bool(audio)