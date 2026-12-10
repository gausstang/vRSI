"""Provider-neutral token usage extraction from LLM API responses.

Accepts plain dicts or SDK objects (anything with ``model_dump()``,
``to_dict()`` or attributes). Only metadata is read: model name, token counts,
finish reason. Message contents are never touched.

Field mapping follows OpenTelemetry GenAI semantic conventions: ``in``
includes cached input tokens (``gen_ai.usage.input_tokens``).
"""

from __future__ import annotations

from typing import Any, Dict, Optional

__all__ = ["usage_from_response", "normalize_provider"]

_PROVIDER_ALIASES = {
    "openai": "openai", "azure": "azure.ai.openai", "azure_openai": "azure.ai.openai",
    "anthropic": "anthropic", "claude": "anthropic", "gemini": "gcp.gemini",
    "google": "gcp.gemini", "vertex": "gcp.vertex_ai", "deepseek": "deepseek",
    "mistral": "mistral_ai", "mistral_ai": "mistral_ai", "groq": "groq", "xai": "x_ai",
    "cohere": "cohere", "bedrock": "aws.bedrock", "ollama": "local", "vllm": "local",
    "llama.cpp": "local", "llamacpp": "local", "sglang": "local", "mlx": "local",
    "local": "local", "qwen": "alibaba", "dashscope": "alibaba", "moonshot": "moonshot",
    "zhipu": "zhipu",
}


def normalize_provider(name: str) -> str:
    key = name.strip().lower()
    return _PROVIDER_ALIASES.get(key, key)


def _as_dict(obj: Any) -> Dict[str, Any]:
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return obj
    for meth in ("model_dump", "to_dict", "dict"):
        fn = getattr(obj, meth, None)
        if callable(fn):
            try:
                d = fn()
                if isinstance(d, dict):
                    return d
            except Exception:  # noqa: S110 - fall through to the next accessor
                pass
    return {k: getattr(obj, k) for k in dir(obj)
            if not k.startswith("_") and not callable(getattr(obj, k, None))}


def _int(x: Any) -> Optional[int]:
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, int) and x >= 0:
        return x
    if isinstance(x, float) and x.is_integer() and x >= 0:
        return int(x)
    return None


def _set(d: Dict[str, int], key: str, val: Any) -> None:
    v = _int(val)
    if v is not None:
        d[key] = v


def _finish(out: Dict[str, Any], reason: Any) -> None:
    if isinstance(reason, str):
        out["finish"] = reason[:64]


def _openai_chat(r: Dict[str, Any], u: Dict[str, Any], out: Dict[str, Any], tok: Dict[str, int]) -> None:
    _set(tok, "in", u.get("prompt_tokens"))
    _set(tok, "out", u.get("completion_tokens"))
    _set(tok, "cache_r", _as_dict(u.get("prompt_tokens_details")).get("cached_tokens"))
    _set(tok, "reason", _as_dict(u.get("completion_tokens_details")).get("reasoning_tokens"))
    ch = r.get("choices") or []
    if ch:
        _finish(out, _as_dict(ch[0]).get("finish_reason"))


def _anthropic(r: Dict[str, Any], u: Dict[str, Any], out: Dict[str, Any], tok: Dict[str, int]) -> None:
    base = _int(u.get("input_tokens")) or 0
    cr = _int(u.get("cache_read_input_tokens"))
    cw = _int(u.get("cache_creation_input_tokens"))
    # Anthropic input_tokens excludes cache reads/writes; OTel input includes them
    tok["in"] = base + (cr or 0) + (cw or 0)
    _set(tok, "out", u.get("output_tokens"))
    if cr is not None:
        tok["cache_r"] = cr
    if cw is not None:
        tok["cache_w"] = cw
    _finish(out, r.get("stop_reason"))


def _openai_responses(r: Dict[str, Any], u: Dict[str, Any], out: Dict[str, Any], tok: Dict[str, int]) -> None:
    _set(tok, "in", u.get("input_tokens"))
    _set(tok, "out", u.get("output_tokens"))
    _set(tok, "cache_r", _as_dict(u.get("input_tokens_details")).get("cached_tokens"))
    _set(tok, "reason", _as_dict(u.get("output_tokens_details")).get("reasoning_tokens"))
    _finish(out, r.get("status"))


def _gemini(r: Dict[str, Any], out: Dict[str, Any], tok: Dict[str, int]) -> None:
    g = _as_dict(r.get("usageMetadata") or r.get("usage_metadata"))
    _set(tok, "in", g.get("promptTokenCount", g.get("prompt_token_count")))
    _set(tok, "out", g.get("candidatesTokenCount", g.get("candidates_token_count")))
    _set(tok, "cache_r", g.get("cachedContentTokenCount", g.get("cached_content_token_count")))
    _set(tok, "reason", g.get("thoughtsTokenCount", g.get("thoughts_token_count")))
    cands = r.get("candidates") or []
    if cands:
        _finish(out, _as_dict(cands[0]).get("finishReason") or _as_dict(cands[0]).get("finish_reason"))


def _ollama(r: Dict[str, Any], out: Dict[str, Any], tok: Dict[str, int]) -> None:
    _set(tok, "in", r.get("prompt_eval_count"))
    _set(tok, "out", r.get("eval_count"))
    _finish(out, r.get("done_reason"))
    td = _int(r.get("total_duration"))
    if td is not None:
        out["latency_ms"] = td / 1e6


def usage_from_response(resp: Any) -> Dict[str, Any]:
    """Return ``{"model_resp", "tok": {...}, "finish"}`` from a response.

    Recognises OpenAI Chat Completions and Responses APIs (and every
    OpenAI-compatible server: vLLM, llama.cpp, SGLang, LM Studio, DeepSeek,
    Qwen/DashScope compatible mode ...), Anthropic Messages, Google Gemini
    ``usageMetadata`` and Ollama native responses. Unknown fields are omitted,
    never filled with zero.
    """
    r = _as_dict(resp)
    out: Dict[str, Any] = {}
    tok: Dict[str, int] = {}
    model = r.get("model") or r.get("modelVersion") or r.get("model_version")
    if isinstance(model, str) and model:
        out["model_resp"] = model[:256]
    u = _as_dict(r.get("usage")) if r.get("usage") is not None else {}
    # the first shape that matches decides; the order matters (Anthropic before the Responses API)
    if "prompt_tokens" in u or "completion_tokens" in u:
        _openai_chat(r, u, out, tok)
    elif "cache_read_input_tokens" in u or "cache_creation_input_tokens" in u or \
            (r.get("type") == "message" and "input_tokens" in u):
        _anthropic(r, u, out, tok)
    elif "input_tokens" in u or "output_tokens" in u:
        _openai_responses(r, u, out, tok)
    elif "usageMetadata" in r or "usage_metadata" in r:
        _gemini(r, out, tok)
    elif "prompt_eval_count" in r or "eval_count" in r:
        _ollama(r, out, tok)
    if tok:
        out["tok"] = tok
    return out
