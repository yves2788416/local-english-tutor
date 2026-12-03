"""语音识别：faster-whisper（完全本地、不联网、录音不出本机）。

模型第一次使用时会下载到 data/models/whisper，之后就能离线用。
CPU + int8 足够应付 5-20 秒的短句，通常 1-3 秒出结果。
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from .config import TMP_DIR, WHISPER_DIR

_models: dict[str, object] = {}
_load_errors: dict[str, str] = {}

MODEL_CHOICES = {
    "tiny": ("tiny · 最快（~75MB，准确率一般）", 75),
    "base": ("base · 很快（~140MB）", 140),
    "small": ("small · 均衡（~480MB，推荐）", 480),
    "medium": ("medium · 更准（~1.5GB，较慢）", 1500),
}


class ASRError(RuntimeError):
    """语音识别不可用，message 已经是中文提示。"""


def is_available() -> tuple[bool, str]:
    try:
        import faster_whisper  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return False, (
            "语音识别组件还没装好。\n\n"
            "请在项目文件夹里双击运行 `install.bat`，或者手动执行：\n"
            "`.venv\\Scripts\\python.exe -m pip install faster-whisper`"
        )
    return True, ""


def get_model(size: str = "small"):
    size = size or "small"
    if size in _models:
        return _models[size]
    if size in _load_errors:
        raise ASRError(_load_errors[size])

    try:
        from faster_whisper import WhisperModel
    except Exception as exc:  # noqa: BLE001
        message = f"导入 faster-whisper 失败：{exc}"
        _load_errors[size] = message
        raise ASRError(message) from exc

    threads = max(2, min(8, (os.cpu_count() or 4)))
    try:
        model = WhisperModel(
            size,
            device="cpu",
            compute_type="int8",
            cpu_threads=threads,
            num_workers=1,
            download_root=str(WHISPER_DIR),
        )
    except Exception as exc:  # noqa: BLE001
        message = (
            f"加载语音模型「{size}」失败：{exc}\n\n"
            "如果是第一次用，需要联网下载模型（约 480MB）。"
            "网络不好可以把模型大小在「设置」里改成 base 或 tiny。"
        )
        _load_errors[size] = message
        raise ASRError(message) from exc

    _models[size] = model
    return model


def _write_temp(audio: bytes, suffix: str = ".wav") -> Path:
    path = TMP_DIR / f"rec_{uuid.uuid4().hex}{suffix}"
    path.write_bytes(audio)
    return path


def transcribe(
    audio: bytes | str | Path,
    *,
    size: str = "small",
    language: str = "en",
    initial_prompt: str | None = None,
    suffix: str = ".wav",
) -> dict:
    """识别一段音频，返回文本、逐词时间戳和时长。

    suffix 只在传入 bytes 时用来决定临时文件后缀；上传的 mp3/m4a 会带上正确后缀，
    解码器（PyAV）主要靠内容判断格式，但后缀对得上更保险。
    """
    if isinstance(audio, bytes | bytearray):
        temp_path: Path | None = _write_temp(bytes(audio), suffix or ".wav")
        target: str | Path = temp_path
    else:
        temp_path = None
        target = audio

    if temp_path is not None and temp_path.stat().st_size < 1024:
        temp_path.unlink(missing_ok=True)
        return {"text": "", "words": [], "duration": 0.0, "empty": True}

    model = get_model(size)
    prompt = initial_prompt or (
        "The speaker is a Chinese learner practicing spoken English. "
        "This is everyday English conversation."
    )
    try:
        segments, info = model.transcribe(  # type: ignore[attr-defined]
            str(target),
            language=language,
            beam_size=5,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 300},
            word_timestamps=True,
            condition_on_previous_text=False,
            initial_prompt=prompt,
        )
        words: list[dict] = []
        texts: list[str] = []
        for segment in segments:
            texts.append(segment.text.strip())
            for word in getattr(segment, "words", None) or []:
                words.append(
                    {
                        "word": word.word.strip(),
                        "start": round(float(word.start), 2),
                        "end": round(float(word.end), 2),
                        "probability": round(float(getattr(word, "probability", 0.0) or 0.0), 3),
                    }
                )
    except Exception as exc:  # noqa: BLE001
        raise ASRError(f"识别失败：{exc}") from exc
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)

    text = " ".join(item for item in texts if item).strip()
    duration = float(getattr(info, "duration", 0.0) or 0.0)
    if not duration and words:
        duration = words[-1]["end"]

    return {
        "text": text,
        "words": words,
        "duration": round(duration, 2),
        "empty": not text,
        "language": getattr(info, "language", language),
    }


def warm_up(size: str = "small") -> str:
    try:
        get_model(size)
        return "ok"
    except ASRError as exc:
        return str(exc)