import pytest

from vrsi.core.llm import normalize_provider, usage_from_response


def test_openai_chat():
    r = {"model": "gpt-4.1", "usage": {"prompt_tokens": 100, "completion_tokens": 20,
         "prompt_tokens_details": {"cached_tokens": 64}, "completion_tokens_details": {"reasoning_tokens": 7}},
         "choices": [{"finish_reason": "stop", "message": {"content": "SECRET"}}]}
    u = usage_from_response(r)
    assert u == {"model_resp": "gpt-4.1", "finish": "stop",
                 "tok": {"in": 100, "out": 20, "cache_r": 64, "reason": 7}}
    assert "SECRET" not in repr(u)


def test_openai_responses_api():
    r = {"model": "o4", "status": "completed", "usage": {"input_tokens": 50, "output_tokens": 9,
         "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 4}}}
    assert usage_from_response(r)["tok"] == {"in": 50, "out": 9, "cache_r": 0, "reason": 4}


def test_anthropic_includes_cache_in_input():
    r = {"type": "message", "model": "claude-x", "stop_reason": "end_turn",
         "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 100,
                   "cache_creation_input_tokens": 20}}
    u = usage_from_response(r)
    assert u["tok"] == {"in": 130, "out": 5, "cache_r": 100, "cache_w": 20} and u["finish"] == "end_turn"


def test_gemini_and_ollama():
    g = {"modelVersion": "gemini-x", "usageMetadata": {"promptTokenCount": 8, "candidatesTokenCount": 3,
         "thoughtsTokenCount": 2}, "candidates": [{"finishReason": "STOP"}]}
    assert usage_from_response(g) == {"model_resp": "gemini-x", "finish": "STOP",
                                      "tok": {"in": 8, "out": 3, "reason": 2}}
    o = {"model": "qwen3:8b", "prompt_eval_count": 12, "eval_count": 30, "done_reason": "stop",
         "total_duration": 2_000_000_000}
    u = usage_from_response(o)
    assert u["tok"] == {"in": 12, "out": 30} and u["latency_ms"] == 2000.0


def test_sdk_objects_and_unknown():
    class Usage:
        def model_dump(self):
            return {"prompt_tokens": 1, "completion_tokens": 2}

    class Resp:
        model = "m"
        usage = Usage()
        choices = []
    assert usage_from_response(Resp())["tok"] == {"in": 1, "out": 2}
    assert usage_from_response({"foo": 1}) == {}
    assert usage_from_response(None) == {}


@pytest.mark.parametrize("a,b", [("OpenAI", "openai"), ("claude", "anthropic"), ("ollama", "local"),
                                 ("vllm", "local"), ("Gemini", "gcp.gemini"), ("acme", "acme")])
def test_providers(a, b):
    assert normalize_provider(a) == b
