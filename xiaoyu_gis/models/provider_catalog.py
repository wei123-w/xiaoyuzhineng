from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

import httpx


@dataclass(frozen=True, slots=True)
class ProviderPreset:
    name: str
    base_url: str
    protocol: str
    models: tuple[str, ...]
    key_required: bool = True


PROVIDER_PRESETS = (
    ProviderPreset("DeepSeek", "https://api.deepseek.com", "openai", ("deepseek-flash", "deepseek-v4-pro")),
    ProviderPreset("智谱 BigModel", "https://open.bigmodel.cn/api/paas/v4", "openai", ("glm-4.5", "glm-4.5-air")),
    ProviderPreset("阿里云百炼（通义）", "https://dashscope.aliyuncs.com/compatible-mode/v1", "openai", ("qwen-plus", "qwen-max", "qwen-turbo")),
    ProviderPreset("火山方舟（豆包）", "https://ark.cn-beijing.volces.com/api/v3", "openai", ()),
    ProviderPreset("讯飞星火", "https://spark-api-open.xf-yun.com/v1", "openai", ("spark-4.0-ultra", "generalv3.5", "lite")),
    ProviderPreset("硅基流动", "https://api.siliconflow.cn/v1", "openai", ("deepseek-ai/DeepSeek-V4-Flash", "Qwen/Qwen3.6-27B")),
    ProviderPreset("OpenAI", "https://api.openai.com/v1", "openai", ()),
    ProviderPreset("Anthropic Claude", "https://api.anthropic.com", "anthropic", ("claude-sonnet-4-6", "claude-opus-4-6", "claude-haiku-4-5")),
    ProviderPreset("Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai/", "openai", ("gemini-3.8-flash",)),
    ProviderPreset("xAI Grok", "https://api.x.ai/v1", "openai", ()),
    ProviderPreset("agnes-ai", "https://apihub.agnes-ai.com/v1", "openai", ()),
    ProviderPreset("b.ai", "https://api.b.ai/v1", "openai", ()),
    ProviderPreset("本地模型（Ollama）", "http://localhost:11434/v1", "local", ("qwen3.5", "llama3.3", "deepseek-r1"), False),
    ProviderPreset("自定义 OpenAI 兼容接口", "", "openai", ()),
)


def _models_url(base_url: str, protocol: str) -> str:
    parts = urlsplit(base_url.rstrip("/"))
    path = parts.path.rstrip("/")
    if path.endswith("/chat/completions"):
        path = path[: -len("/chat/completions")]
    if protocol == "anthropic":
        if not path.endswith("/v1"):
            path += "/v1"
        path += "/models"
    else:
        path += "/models"
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def fetch_models(base_url: str, api_key: str, protocol: str, timeout: int = 20) -> list[str]:
    if not base_url.strip():
        raise ValueError("请先填写接口地址。")
    headers = {"Accept": "application/json"}
    if protocol == "anthropic":
        if not api_key:
            raise ValueError("获取 Claude 模型列表需要先填写 API Key。")
        headers.update({"x-api-key": api_key, "anthropic-version": "2023-06-01"})
    elif api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    response = httpx.get(_models_url(base_url, protocol), headers=headers, timeout=timeout)
    if response.status_code >= 400:
        raise RuntimeError(f"服务返回 HTTP {response.status_code}：{response.text[:300]}")
    payload = response.json()
    items = payload.get("data") or payload.get("models") or []
    names = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = item.get("id") or item.get("name")
        if isinstance(name, str) and name:
            # Gemini 原生风格名称可能带 models/ 前缀，OpenAI 兼容端点使用裸模型 ID。
            names.append(name.removeprefix("models/"))
    return sorted(set(names), key=str.casefold)
