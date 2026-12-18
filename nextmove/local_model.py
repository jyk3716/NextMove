"""Loopback only. Map Ollama schema-constrained JSON to a LangChain tool call."""

import json
import http.client
from uuid import uuid4

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

MODEL = "qwen3:4b"


def request(path, body=None):
    # No proxies, redirects, cloud endpoints, credentials, model pulls or fallback.
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=300 if body else 4)
    try:
        conn.request(
            "GET" if body is None else "POST",
            path,
            body=None
            if body is None
            else json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        res = conn.getresponse()
        if res.status != 200:
            raise RuntimeError("LOCAL_HTTP_" + str(res.status))
        return json.loads(res.read())
    finally:
        conn.close()


def installed_digest():
    return next(
        (
            m.get("digest")
            for m in request("/api/tags")["models"]
            if m.get("name") == MODEL
            and not m.get("remote_model")
            and not m.get("remote_host")
        ),
        None,
    )


class LocalChat(BaseChatModel):
    digest: str

    @property
    def _llm_type(self):
        return "nextmove-ollama-local"

    @property
    def _identifying_params(self):
        return {"model": MODEL, "digest": self.digest}

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        if len(tools) != 1 or tools[0].name != "submit_assessment":
            raise ValueError("Unexpected tool selection")
        schema = tools[0].args_schema.model_json_schema()
        schema["additionalProperties"] = False
        return self.bind(output_schema=schema)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        schema = kwargs["output_schema"]
        system = next(m.text for m in messages if m.type == "system")
        question = next(m.text for m in reversed(messages) if m.type == "human")
        system = system.replace(
            "Call submit_assessment exactly once.",
            "Return exactly one JSON object for submit_assessment. Use the argument fields directly. No outer wrapper.",
        )
        payload = {
            "model": MODEL,
            "stream": False,
            "think": False,
            "format": schema,
            "messages": [
                {
                    "role": "system",
                    "content": system
                    + "\nJSON Schema: "
                    + json.dumps(schema, ensure_ascii=False),
                },
                {"role": "user", "content": question},
            ],
            "options": {
                "temperature": 0,
                "seed": 42,
                "num_ctx": 4096,
                "num_predict": 640,
            },
        }
        result = request("/api/chat", payload)
        if result.get("model") != MODEL or not result.get("done"):
            raise RuntimeError("LOCAL_INCOMPLETE")
        usage = None
        a, b = result.get("prompt_eval_count"), result.get("eval_count")
        if type(a) is int and type(b) is int:
            usage = {"input_tokens": a, "output_tokens": b, "total_tokens": a + b}
        try:
            obj = json.loads(result["message"]["content"])
        except (KeyError, TypeError, ValueError):
            obj = None
        valid = (
            isinstance(obj, dict)
            and set(obj) == set(schema["required"])
            and result.get("done_reason") != "length"
        )
        message = AIMessage(
            content="",
            tool_calls=[{"name": "submit_assessment", "args": obj, "id": uuid4().hex}]
            if valid
            else [],
            response_metadata={
                "finish_reason": "STOP" if valid else "LOCAL_INVALID_JSON"
            },
            usage_metadata=usage,
        )
        return ChatResult(generations=[ChatGeneration(message=message)])
