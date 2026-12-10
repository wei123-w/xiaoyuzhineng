from __future__ import annotations

import json

import httpx


def _endpoint(base_url):
    base = base_url.rstrip("/")
    return base if base.endswith("/chat/completions") else base + "/chat/completions"


def _anthropic_endpoint(base_url):
    base = base_url.rstrip("/")
    return base if base.endswith("/v1/messages") else base + "/v1/messages"


def _headers(provider):
    protocol = provider.get("protocol", "openai")
    if not provider.get("api_key") and protocol != "local":
        raise ValueError("当前模型配置没有可用密钥。")
    headers = {"Content-Type": "application/json"}
    if protocol == "anthropic":
        headers.update({"x-api-key": provider["api_key"], "anthropic-version": "2023-06-01"})
    elif provider.get("api_key"):
        headers["Authorization"] = f"Bearer {provider['api_key']}"
    return headers


def _anthropic_messages(messages):
    system = []
    result = []
    for message in messages:
        role, content = message.get("role"), message.get("content") or ""
        if role == "system":
            system.append(content)
        elif role == "tool":
            result.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": message.get("tool_call_id", ""), "content": content}]})
        elif role == "assistant" and message.get("tool_calls"):
            blocks = []
            if content:
                blocks.append({"type": "text", "text": content})
            for call in message["tool_calls"]:
                function = call.get("function", {})
                try:
                    arguments = json.loads(function.get("arguments") or "{}")
                except json.JSONDecodeError:
                    arguments = {}
                blocks.append({"type": "tool_use", "id": call.get("id", ""), "name": function.get("name", ""), "input": arguments})
            result.append({"role": "assistant", "content": blocks})
        elif role in ("user", "assistant"):
            result.append({"role": role, "content": content})
    return "\n\n".join(system), result


def _anthropic_tools(tools):
    return [{"name": item["function"]["name"], "description": item["function"].get("description", ""),
             "input_schema": item["function"].get("parameters", {"type": "object", "properties": {}})} for item in tools]


def test_connection(provider):
    if provider.get("protocol") == "anthropic":
        response = httpx.post(_anthropic_endpoint(provider["base_url"]), headers=_headers(provider),
                              json={"model": provider["model"], "max_tokens": 8,
                                    "messages": [{"role": "user", "content": "请只回复：连接成功"}]},
                              timeout=provider["timeout"])
        if response.status_code >= 400:
            raise RuntimeError(f"服务返回 HTTP {response.status_code}：{response.text[:500]}")
        if not response.json().get("content"):
            raise RuntimeError("Claude 接口响应中没有 content 字段。")
        return "连接成功，模型已返回响应。"
    response = httpx.post(_endpoint(provider["base_url"]), headers=_headers(provider),
                          json={"model": provider["model"], "messages": [{"role": "user", "content": "请只回复：连接成功"}], "max_tokens": 8},
                          timeout=provider["timeout"])
    if response.status_code >= 400:
        raise RuntimeError(f"服务返回 HTTP {response.status_code}：{response.text[:500]}")
    payload = response.json()
    if not payload.get("choices"):
        raise RuntimeError("服务响应中没有 choices 字段，请确认接口兼容性。")
    return "连接成功，模型已返回响应。"


def stream_chat(provider, messages, tools=None, cancelled=lambda: False):
    if provider.get("protocol") == "anthropic":
        yield from _stream_anthropic(provider, messages, tools, cancelled)
        return
    body = {"model": provider["model"], "messages": messages, "stream": True}
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    headers = _headers(provider)
    accumulated_calls = {}
    request_timeout = max(5.0, float(provider.get("timeout", 90)))
    with httpx.stream("POST", _endpoint(provider["base_url"]), headers=headers, json=body,
                      timeout=httpx.Timeout(request_timeout, read=request_timeout)) as response:
        if response.status_code >= 400:
            detail = response.read().decode("utf-8", errors="replace")[:600]
            if tools and response.status_code == 400 and any(word in detail.lower() for word in ("tool", "function", "unsupported")):
                yield {"unsupported_tools": True}
                return
            raise RuntimeError(f"服务返回 HTTP {response.status_code}：{detail}")
        for line in response.iter_lines():
            if cancelled():
                return {"content": "", "tool_calls": [], "cancelled": True}
            if not line or not line.startswith("data:"):
                continue
            raw = line[5:].strip()
            if raw == "[DONE]":
                break
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                continue
            for choice in payload.get("choices", []):
                delta = choice.get("delta", {}) or {}
                text = delta.get("content")
                if isinstance(text, str) and text:
                    yield {"delta": text}
                for call in delta.get("tool_calls", []) or []:
                    index = call.get("index", 0)
                    current = accumulated_calls.setdefault(index, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                    current["id"] += call.get("id", "")
                    fn = call.get("function", {}) or {}
                    current["function"]["name"] += fn.get("name", "")
                    current["function"]["arguments"] += fn.get("arguments", "")
    calls = [accumulated_calls[index] for index in sorted(accumulated_calls)]
    yield {"final": {"content": "", "tool_calls": calls, "cancelled": False}}


def _stream_anthropic(provider, messages, tools=None, cancelled=lambda: False):
    system, conversation = _anthropic_messages(messages)
    body = {"model": provider["model"], "messages": conversation, "max_tokens": 4096, "stream": True}
    if system:
        body["system"] = system
    if tools:
        body["tools"] = _anthropic_tools(tools)
        body["tool_choice"] = {"type": "auto"}
    blocks = {}
    event_name = ""
    request_timeout = max(5.0, float(provider.get("timeout", 90)))
    with httpx.stream("POST", _anthropic_endpoint(provider["base_url"]), headers=_headers(provider), json=body,
                      timeout=httpx.Timeout(request_timeout, read=request_timeout)) as response:
        if response.status_code >= 400:
            detail = response.read().decode("utf-8", errors="replace")[:600]
            raise RuntimeError(f"服务返回 HTTP {response.status_code}：{detail}")
        for line in response.iter_lines():
            if cancelled():
                return
            if not line or line.startswith(":"):
                continue
            if line.startswith("event:"):
                event_name = line[6:].strip()
                continue
            if not line.startswith("data:"):
                continue
            try:
                payload = json.loads(line[5:].strip())
            except json.JSONDecodeError:
                continue
            kind = payload.get("type") or event_name
            if kind == "content_block_start":
                index = payload.get("index", 0)
                block = payload.get("content_block", {})
                if block.get("type") == "tool_use":
                    blocks[index] = {"id": block.get("id", ""), "name": block.get("name", ""), "arguments": ""}
            elif kind == "content_block_delta":
                index = payload.get("index", 0)
                delta = payload.get("delta", {})
                if delta.get("type") == "text_delta" and delta.get("text"):
                    yield {"delta": delta["text"]}
                elif delta.get("type") == "input_json_delta" and index in blocks:
                    blocks[index]["arguments"] += delta.get("partial_json", "")
            elif kind == "message_stop":
                break
    calls = []
    for index, item in sorted(blocks.items()):
        calls.append({"id": item["id"], "type": "function", "function": {"name": item["name"], "arguments": item["arguments"] or "{}"}})
    yield {"final": {"content": "", "tool_calls": calls, "cancelled": False}}

