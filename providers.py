import json
import re
import urllib.parse
import urllib.request

SERVICES = {
    "小米 MiMo": ("https://api.xiaomimimo.com/v1", "mimo-v2.6-pro"),
    "OpenAI": ("https://api.openai.com/v1", "gpt-4o-mini"),
    "Claude": ("https://api.anthropic.com/v1", ""),
    "Gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", ""),
    "DeepSeek": ("https://api.deepseek.com", "deepseek-chat"),
    "通义千问": ("https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"),
    "豆包": ("https://ark.cn-beijing.volces.com/api/v3", ""),
    "智谱": ("https://open.bigmodel.cn/api/paas/v4", ""),
    "Kimi": ("https://api.moonshot.cn/v1", ""),
    "MiniMax": ("https://api.minimaxi.com/v1", ""),
    "文心": ("https://qianfan.baidubce.com/v2", ""),
    "Grok": ("https://api.x.ai/v1", ""),
    "Mistral": ("https://api.mistral.ai/v1", ""),
    "OpenRouter": ("https://openrouter.ai/api/v1", ""),
    "硅基流动": ("https://api.siliconflow.cn/v1", ""),
    "Ollama": ("http://127.0.0.1:11434/v1", ""),
    "LM Studio": ("http://127.0.0.1:1234/v1", ""),
    "vLLM": ("http://127.0.0.1:8000/v1", ""),
    "自定义 OpenAI 兼容": ("", ""),
}
LIMITS = {
    "strength": (0, 100),
    "smooth": (0, 100),
    "keep": (0, 100),
    "zoom": (100, 160),
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def validate(url, name, question="ok"):
    u = urllib.parse.urlsplit(url)
    if not name.strip() or not question.strip():
        raise ValueError("请填写模型 ID 和需求")
    if (
        not u.hostname
        or u.username
        or u.query
        or u.fragment
        or (
            u.scheme != "https"
            and not (
                u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1")
            )
        )
    ):
        raise ValueError("请使用 HTTPS 或本地服务地址")


def suggest(service, url, name, key, question):
    validate(url, name, question)
    prompt = (
        "根据视频防抖要求只返回一个 JSON 对象，整数键 strength 稳定强度0-100、smooth 平滑0-100、keep 保留平滑运镜0-100、zoom 最大放大100-160。需求："
        + question
    )
    _, s = complete(service, url, name, key, prompt, 512)
    m = re.search(r'\{[^{}]*"strength"[^{}]*\}', s)
    if not m:
        raise ValueError("模型没有返回有效参数")
    result = json.loads(m.group())
    return {k: max(a, min(b, int(result[k]))) for k, (a, b) in LIMITS.items()}


def complete(service, url, name, key, content, limit):
    validate(url, name)
    claude = service == "Claude"
    if claude and isinstance(content, list):
        parts = []
        for part in content:
            if part["type"] == "text":
                parts.append(part)
            else:
                parts.append(
                    dict(
                        type="image",
                        source=dict(
                            type="base64",
                            media_type="image/jpeg",
                            data=part["image_url"]["url"].split(",", 1)[1],
                        ),
                    )
                )
        content = parts
    body = {"model": name, "messages": [{"role": "user", "content": content}]}
    headers = {"Content-Type": "application/json"}
    if claude:
        headers.update({"anthropic-version": "2023-06-01", "x-api-key": key})
        body["max_tokens"] = limit
    elif service == "小米 MiMo":
        body["max_completion_tokens"] = limit
        headers["api-key"] = key
        body["thinking"] = {"type": "disabled"}
    elif key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(
        url.rstrip("/") + ("/messages" if claude else "/chat/completions"),
        json.dumps(body).encode(),
        headers,
    )
    with urllib.request.build_opener(NoRedirect).open(req, timeout=100) as r:
        data = json.load(r)
    s = (
        data["content"][0]["text"]
        if claude
        else data["choices"][0]["message"]["content"]
    )
    return data, s
