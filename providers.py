import json
import re
import urllib.error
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


def requested_zoom(question):
    # Accept explicit upper bounds only. E.g. 12% extra and 112% total.
    caps = []
    for match in re.finditer(
        r"(?:最多放大|最大放大|放大(?:上限|不超过|最多)|缩放上限)\s*(?:为|到|至|是|[:：])?\s*(\d{1,3}(?:\.\d+)?)\s*[%％]",
        question,
    ):
        n = int(float(match.group(1)))
        if n <= 60 or 100 <= n <= 160:
            caps.append(n if n >= 100 else n + 100)
    return min(caps, default=160)


def is_openai(service, url):
    return service == "OpenAI" and url.rstrip("/").lower() == SERVICES["OpenAI"][0]


def suggest(service, url, name, key, question, *, stats=None, modes=()):
    validate(url, name, question)
    prompt = (
        "按要求推荐视频防抖参数，只返回一个 JSON 对象。整数 strength 稳定强度0-100、"
        "smooth 平滑0-100、keep 保留平滑运镜0-100、zoom 最大放大100-160。"
        "避免把缓慢的运镜当成抖动。"
    )
    if stats is not None:
        prompt += (
            "以下仅是当前保留段的匿名运动统计，未提供画面，不猜测内容。"
            + json.dumps(stats, ensure_ascii=False, allow_nan=False)
        )
    if modes:
        prompt += (
            "同时返回 mode，必须从以下选项中选一个。"
            + "、".join(modes)
            + "。快速推拉选推拉防抖，突发位移选急抖修复，匀速横移选横移跟拍。"
        )
    _, s = complete(
        service, url, name, key, prompt + "需求：" + question, 512, json_result=True
    )
    m = re.search(r'\{[^{}]*"strength"[^{}]*\}', s)
    try:
        result = json.loads(m.group()) if m else {}
        if any(isinstance(result[k], bool) for k in LIMITS):
            raise ValueError
        params = {k: max(a, min(b, int(result[k]))) for k, (a, b) in LIMITS.items()}
    except (ValueError, KeyError, TypeError, OverflowError):
        raise ValueError("模型没有返回有效参数，请重试") from None
    params["zoom"] = min(params["zoom"], requested_zoom(question))
    if result.get("mode") in modes:
        params["mode"] = result["mode"]
    return params


def complete(service, url, name, key, content, limit, *, json_result=False):
    validate(url, name)
    if key and (
        not key.isascii() or not key.isprintable() or any(c.isspace() for c in key)
    ):
        raise ValueError("API Key 中有空格或异常字符，请重新填写")
    official = is_openai(service, url)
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
    if official:
        body.update(max_completion_tokens=limit, store=False)
        if json_result:
            body["response_format"] = {"type": "json_object"}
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
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=100) as r:
            raw = r.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError
        data = json.loads(raw)
        s = (
            data["content"][0]["text"]
            if claude
            else data["choices"][0]["message"]["content"]
        )
        if not isinstance(s, str) or not s.strip():
            raise ValueError
        return data, s
    except urllib.error.HTTPError as exc:
        exc.close()
        message = {
            401: "请核对 API Key 和所选服务",
            403: "请检查服务或模型权限",
            404: "请检查地址和模型 ID",
            429: "请检查 API 额度或稍后重试",
        }.get(exc.code, "请检查模型服务设置")
        raise ValueError(f"HTTP {exc.code} · {message}") from None
    except (OSError, ValueError, IndexError, TypeError, KeyError):
        raise ValueError("未收到有效模型回复，请检查网络和模型设置") from None
