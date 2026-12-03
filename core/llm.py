"""本地大模型客户端：默认对接 Ollama，也支持 OpenAI 兼容接口。

设计目标：
* 不依赖第三方 SDK，只用 requests，方便离线搬运；
* 出错时抛出带中文提示的 LLMError，界面上可以直接展示；
* 支持结构化输出（JSON Schema），这对“批改/评分”类功能是刚需。
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterator, Sequence

import requests

from .config import load_settings

REQUEST_TIMEOUT = (6, 300)  # (连接, 读取)


class LLMError(RuntimeError):
    """模型调用失败，message 已经是可以直接给用户看的中文。"""


def _endpoint(settings: dict) -> tuple[str, dict]:
    backend = settings.get("backend", "ollama")
    if backend == "openai":
        base = str(settings.get("openai_base", "")).rstrip("/")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings.get('openai_key', 'local')}",
        }
        return base, headers
    base = str(settings.get("ollama_base", "http://127.0.0.1:11434")).rstrip("/")
    return base, {"Content-Type": "application/json"}


def _friendly_http_error(exc: Exception, base: str, model: str) -> LLMError:
    if isinstance(exc, requests.exceptions.ConnectTimeout | requests.exceptions.ConnectionError):
        return LLMError(
            f"连不上本地模型服务（{base}）。\n\n"
            "· 确认 Ollama 正在运行（任务栏右下角应有一只羊驼图标）；\n"
            "· 或者在「设置」里把服务地址改成你实际使用的端口。"
        )
    if isinstance(exc, requests.exceptions.ReadTimeout):
        return LLMError(
            "模型响应超时了。可以试试换更小的模型（比如 llama3.2），"
            "或在设置里把上下文长度调小一点。"
        )
    return LLMError(f"调用模型失败：{exc}")


def _payload(
    messages: Sequence[dict],
    model: str,
    temperature: float,
    num_ctx: int,
    json_schema: dict | None,
    stream: bool,
    keep_alive: str,
) -> dict:
    payload: dict[str, Any] = {
        "model": model,
        "messages": list(messages),
        "stream": stream,
        "options": {"temperature": temperature, "num_ctx": num_ctx},
        "keep_alive": keep_alive,
    }
    if json_schema:
        payload["format"] = json_schema
    return payload


# --------------------------------------------------------------------------- #
# Ollama
# --------------------------------------------------------------------------- #
def _ollama_chat(
    messages: Sequence[dict],
    *,
    model: str,
    temperature: float,
    num_ctx: int,
    json_schema: dict | None,
    keep_alive: str,
) -> str:
    settings = load_settings()
    base, headers = _endpoint(settings)
    body = _payload(messages, model, temperature, num_ctx, json_schema, False, keep_alive)
    try:
        response = requests.post(
            f"{base}/api/chat", json=body, headers=headers, timeout=REQUEST_TIMEOUT
        )
    except Exception as exc:  # noqa: BLE001
        raise _friendly_http_error(exc, base, model) from exc

    if response.status_code == 404:
        raise LLMError(f"模型「{model}」没有找到。请在「设置」里换一个已经下载的模型。")
    if response.status_code >= 400:
        raise LLMError(f"模型服务返回错误 {response.status_code}：{response.text[:300]}")

    try:
        data = response.json()
    except ValueError as exc:
        raise LLMError("模型返回的内容不是合法 JSON，请重试一次。") from exc

    if data.get("error"):
        raise LLMError(f"模型报错：{data['error']}")
    return (data.get("message") or {}).get("content", "").strip()


def _ollama_stream(
    messages: Sequence[dict],
    *,
    model: str,
    temperature: float,
    num_ctx: int,
    keep_alive: str,
) -> Iterator[str]:
    settings = load_settings()
    base, headers = _endpoint(settings)
    body = _payload(messages, model, temperature, num_ctx, None, True, keep_alive)
    try:
        with requests.post(
            f"{base}/api/chat",
            json=body,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
            stream=True,
        ) as response:
            if response.status_code >= 400:
                raise LLMError(f"模型服务返回错误 {response.status_code}：{response.text[:300]}")
            for line in response.iter_lines(decode_unicode=True):
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if chunk.get("error"):
                    raise LLMError(f"模型报错：{chunk['error']}")
                piece = (chunk.get("message") or {}).get("content", "")
                if piece:
                    yield piece
                if chunk.get("done"):
                    break
    except LLMError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _friendly_http_error(exc, base, model) from exc


# --------------------------------------------------------------------------- #
# OpenAI 兼容（LM Studio / vLLM / one-api 等）
# --------------------------------------------------------------------------- #
def _openai_chat(
    messages: Sequence[dict],
    *,
    model: str,
    temperature: float,
    json_schema: dict | None,
    stream: bool,
) -> Iterator[str] | str:
    settings = load_settings()
    base, headers = _endpoint(settings)
    body: dict[str, Any] = {
        "model": model,
        "messages": list(messages),
        "temperature": temperature,
        "stream": stream,
    }
    if json_schema:
        body["response_format"] = {"type": "json_object"}

    try:
        response = requests.post(
            f"{base}/chat/completions", json=body, headers=headers, timeout=REQUEST_TIMEOUT, stream=stream
        )
    except Exception as exc:  # noqa: BLE001
        raise _friendly_http_error(exc, base, model) from exc

    if response.status_code >= 400:
        raise LLMError(f"模型服务返回错误 {response.status_code}：{response.text[:300]}")

    if not stream:
        data = response.json()
        return (data["choices"][0]["message"]["content"] or "").strip()

    def generator() -> Iterator[str]:
        for line in response.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data:"):
                continue
            raw = line[5:].strip()
            if raw == "[DONE]":
                break
            try:
                chunk = json.loads(raw)
            except json.JSONDecodeError:
                continue
            piece = chunk["choices"][0].get("delta", {}).get("content") or ""
            if piece:
                yield piece

    return generator()


# --------------------------------------------------------------------------- #
# 对外接口
# --------------------------------------------------------------------------- #
def chat(
    messages: Sequence[dict],
    *,
    model: str | None = None,
    temperature: float | None = None,
    num_ctx: int | None = None,
    json_schema: dict | None = None,
    keep_alive: str = "30m",
) -> str:
    settings = load_settings()
    model = model or settings["model"]
    temperature = settings["temperature"] if temperature is None else temperature
    num_ctx = num_ctx or int(settings.get("num_ctx", 6144))

    if settings.get("backend") == "openai":
        result = _openai_chat(
            messages, model=model, temperature=temperature, json_schema=json_schema, stream=False
        )
        return str(result)

    return _ollama_chat(
        messages,
        model=model,
        temperature=temperature,
        num_ctx=num_ctx,
        json_schema=json_schema,
        keep_alive=keep_alive,
    )


def chat_stream(
    messages: Sequence[dict],
    *,
    model: str | None = None,
    temperature: float | None = None,
) -> Iterator[str]:
    settings = load_settings()
    model = model or settings["model"]
    temperature = settings["temperature"] if temperature is None else temperature
    num_ctx = int(settings.get("num_ctx", 6144))

    if settings.get("backend") == "openai":
        result = _openai_chat(
            messages, model=model, temperature=temperature, json_schema=None, stream=True
        )
        return result  # type: ignore[return-value]

    return _ollama_stream(
        messages, model=model, temperature=temperature, num_ctx=num_ctx, keep_alive="30m"
    )


def _extract_json(text: str) -> dict:
    """从模型输出里抠出第一个 JSON 对象，容忍 ```json 包裹和前后废话。"""
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    while start != -1:
        depth = 0
        in_string = False
        escape = False
        for index in range(start, len(cleaned)):
            char = cleaned[index]
            if escape:
                escape = False
                continue
            if char == "\\":
                escape = True
                continue
            if char == '"':
                in_string = not in_string
                continue
            if in_string:
                continue
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    candidate = cleaned[start : index + 1]
                    try:
                        parsed = json.loads(candidate)
                    except json.JSONDecodeError:
                        break
                    if isinstance(parsed, dict):
                        return parsed
                    break
        start = cleaned.find("{", start + 1)

    trimmed = text.strip()
    raise LLMError(f"模型没有返回规范的 JSON。原始内容开头是：{trimmed[:180]}")


def chat_json(
    messages: Sequence[dict],
    schema: dict,
    *,
    model: str | None = None,
    temperature: float | None = None,
    retries: int = 1,
) -> dict:
    """要求模型输出 JSON 并解析；解析失败会自动补一次“只输出 JSON”的重试。"""
    current = list(messages)
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        raw = chat(
            current,
            model=model,
            temperature=temperature,
            json_schema=schema,
        )
        try:
            return _extract_json(raw)
        except LLMError as exc:
            last_error = exc
            if attempt >= retries:
                break
            current = list(messages) + [
                {"role": "assistant", "content": raw},
                {
                    "role": "user",
                    "content": "上面这段不是合法 JSON。请重新输出，只输出一个合法的 JSON 对象，不要任何解释文字。",
                },
            ]
    raise LLMError(str(last_error) if last_error else "模型没有返回可解析的 JSON。")


def simple_answer(system: str, user: str, *, temperature: float = 0.7) -> str:
    return chat(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        temperature=temperature,
    )


def list_models() -> tuple[list[str], str]:
    """返回 (模型名列表, 错误信息)。错误信息为空表示成功。"""
    settings = load_settings()
    base, headers = _endpoint(settings)
    try:
        if settings.get("backend") == "openai":
            response = requests.get(f"{base}/models", headers=headers, timeout=(4, 10))
            response.raise_for_status()
            data = response.json()
            names = [item.get("id", "") for item in data.get("data", [])]
        else:
            response = requests.get(f"{base}/api/tags", headers=headers, timeout=(4, 10))
            response.raise_for_status()
            data = response.json()
            names = [item.get("name", "") for item in data.get("models", [])]
        names = sorted(name for name in names if name)
        if not names:
            return [], "模型服务连上了，但一个模型都没下载。先在 Ollama 里 pull 一个吧。"
        return names, ""
    except Exception as exc:  # noqa: BLE001
        return [], str(_friendly_http_error(exc, base, settings.get("model", "")))


def health() -> dict:
    settings = load_settings()
    models, error = list_models()
    ok = not error
    model = settings.get("model")
    model_ready = ok and model in models
    if not ok:
        message = error
    elif not model_ready:
        message = f"已连上模型服务，但「{model}」不在列表里。请在设置里重新选择。"
    else:
        message = f"已连接 · {model}"
    return {
        "ok": ok,
        "model_ready": model_ready,
        "message": message,
        "models": models,
        "model": model,
        "backend": settings.get("backend", "ollama"),
    }


def warm_up() -> str:
    """发一个极小的请求，把模型加载进显存，避免第一句话等太久。"""
    try:
        return chat([{"role": "user", "content": "hi"}], temperature=0.0)
    except LLMError as exc:
        return f"[warm-up failed] {exc}"