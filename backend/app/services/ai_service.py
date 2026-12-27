"""Talks to whichever AI provider a company connected with its own key.

Claude is called through Anthropic's library; every other provider through the chat-completions format they share.
"""
import asyncio
import ipaddress
import json
import socket
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import urlsplit, urlunsplit

import httpx

from app.core.secrets import unseal
from app.models.ai import AiConnection
from app.services.hr_tools import Tool

PROVIDERS = {  # name shown to people, and address of the chat-completions API
    "ANTHROPIC": ("Claude (Anthropic)", None),
    "OPENAI": ("OpenAI", "https://api.openai.com/v1"),
    "GEMINI": ("Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai"),
    "GROQ": ("Groq", "https://api.groq.com/openai/v1"),
    "OPENROUTER": ("OpenRouter", "https://openrouter.ai/api/v1"),
    "MISTRAL": ("Mistral", "https://api.mistral.ai/v1"),
    "DEEPSEEK": ("DeepSeek", "https://api.deepseek.com/v1"),
    "XAI": ("xAI (Grok)", "https://api.x.ai/v1"),
    "CUSTOM": ("Another provider", None),
}
TIMEOUT = 60.0
MAX_ROUNDS = 8  # model calls per question
MAX_SECONDS = 90  # per question; the hosting provider's proxy gives up soon after
MAX_REPLY_BYTES = 5_000_000
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class AiError(Exception):
    """The message is safe to show: it never contains the key or the provider's raw answer."""


@dataclass
class Turn:
    """One model answer: text, and the tools it wants to use as (call id, name, arguments)."""

    text: str
    calls: list[tuple[str, str, Any]] = field(default_factory=list)


UseTool = Callable[[str, Any], Awaitable[tuple[str, bool]]]  # name, arguments -> result text, failed


def _explain(status: int) -> str:
    if status in (401, 403):
        return "The AI provider did not accept the key. An admin can check it in Settings."
    if status == 402:
        return "The AI account has no credit left."
    if status == 429:
        return "The AI provider's limit is used up for now. Try again in a minute, or check the plan of that account."
    if status in (400, 404, 422):
        return "The AI provider refused the request. An admin can check the key and the model in Settings. The model has to exist and support tools."
    return "The AI provider has a problem right now. Try again in a minute."


def _is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip in _NAT64):  # an IPv4 address in disguise
        return False
    return ip.is_global and not ip.is_multicast


async def _public_address(url: str) -> tuple[str, dict, dict]:
    """For addresses customers type in: https only, and never a machine inside our own network.

    The checked address is the one connected to, so the name cannot resolve to something else a moment later.
    """
    parts = urlsplit(url)
    try:
        port = parts.port or 443
    except ValueError as e:
        raise AiError("That address is not valid.") from e
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise AiError("The address must start with https:// and contain no user name.")
    try:
        found = await asyncio.get_running_loop().getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)
    except OSError as e:
        raise AiError("That address cannot be found.") from e
    ips = [ipaddress.ip_address(f[4][0]) for f in found]
    if not ips or not all(_is_public(ip) for ip in ips):
        raise AiError("That address is not on the public internet.")
    ip = next((i for i in ips if i.version == 4), ips[0])
    host = f"[{ip}]" if ip.version == 6 else str(ip)
    pinned = urlunsplit(("https", f"{host}:{port}", parts.path, parts.query, ""))
    return pinned, {"Host": parts.netloc}, {"sni_hostname": parts.hostname}


async def _call(connection: "Connection", method: str, path: str, body: Optional[dict] = None) -> dict:
    url, headers, extensions = f"{connection.base_url.rstrip('/')}{path}", {}, {}
    if connection.provider == "CUSTOM":
        url, headers, extensions = await _public_address(url)
    headers["Authorization"] = f"Bearer {connection.key}"
    try:
        async with asyncio.timeout(TIMEOUT), httpx.AsyncClient(timeout=TIMEOUT, trust_env=False) as client:
            async with client.stream(method, url, json=body, headers=headers, extensions=extensions) as res:
                if res.status_code != 200:
                    raise AiError(_explain(res.status_code))
                raw = bytearray()
                async for chunk in res.aiter_bytes():
                    raw += chunk
                    if len(raw) > MAX_REPLY_BYTES:
                        raise AiError("The AI provider's answer was too long.")
        data = json.loads(raw)
    except (httpx.HTTPError, httpx.InvalidURL, TimeoutError) as e:
        raise AiError("The AI provider did not answer. Try again in a minute.") from e
    except ValueError as e:
        raise AiError("That address did not answer like an AI provider.") from e
    if not isinstance(data, dict):
        raise AiError("That address did not answer like an AI provider.")
    return data


@dataclass
class Connection:
    provider: str
    key: str
    model: str = ""
    base_url: Optional[str] = None

    @classmethod
    def of(cls, row: AiConnection) -> "Connection":
        try:
            return cls(row.provider, unseal(row.sealed_key), row.model, row.base_url or PROVIDERS[row.provider][1])
        except ValueError as e:
            raise AiError("The saved AI key can no longer be read. An admin has to enter it again in Settings.") from e

    async def models(self) -> list[str]:
        if self.provider == "ANTHROPIC":
            async with _claude(self.key) as client, _claude_errors():
                return [m.id async for m in client.models.list(limit=100)]
        listed = (await _call(self, "GET", "/models")).get("data")
        names = [str(m["id"]).removeprefix("models/") for m in listed if isinstance(m, dict) and m.get("id")] if isinstance(listed, list) else []
        return sorted(names)[:1000]

    async def answer(self, system: str, history: list[dict], tools: list[Tool], use: UseTool) -> str:
        """Lets the model use tools until it has an answer."""
        chat = (_ClaudeChat if self.provider == "ANTHROPIC" else _SharedFormatChat)(self, system, history, tools)
        try:
            async with asyncio.timeout(MAX_SECONDS):
                for _ in range(MAX_ROUNDS):
                    turn = await chat.next()
                    if not turn.calls:
                        return turn.text or "I have no answer to that. Try asking in another way."
                    chat.add_results([(call_id, *await use(name, args)) for call_id, name, args in turn.calls])
        except TimeoutError as e:
            raise AiError("The AI provider took too long. Try a narrower question.") from e
        raise AiError("That took too many steps. Try a narrower question.")


class _SharedFormatChat:
    def __init__(self, connection: Connection, system: str, history: list[dict], tools: list[Tool]):
        self.connection = connection
        self.messages: list[dict] = [{"role": "system", "content": system}, *history]
        self.tools = [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.schema}} for t in tools]

    async def next(self) -> Turn:
        body = {"model": self.connection.model, "messages": self.messages, "tools": self.tools}
        data = await _call(self.connection, "POST", "/chat/completions", body)
        try:
            message = data["choices"][0]["message"]
            asked = message.get("tool_calls") or []
            calls = [(c["id"], c["function"]["name"], c["function"].get("arguments") or "{}") for c in asked]
            text = message.get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError) as e:
            raise AiError("That address did not answer like an AI provider.") from e
        # Sent back as received: some providers attach data to it that they need again.
        self.messages.append({k: v for k, v in message.items() if v is not None})
        return Turn(text if isinstance(text, str) else "", calls)

    def add_results(self, results: list[tuple[str, str, bool]]) -> None:
        self.messages += [{"role": "tool", "tool_call_id": call_id, "content": text} for call_id, text, _ in results]


def _claude(key: str):
    import anthropic  # loaded only for companies that use Claude, to keep the server small

    # The address is fixed here so that no environment variable can send a customer's key elsewhere.
    return anthropic.AsyncAnthropic(api_key=key, base_url="https://api.anthropic.com", timeout=TIMEOUT, max_retries=1)


class _claude_errors:
    async def __aenter__(self):
        return self

    async def __aexit__(self, kind, error, trace):
        import anthropic

        if isinstance(error, anthropic.APIStatusError):
            raise AiError(_explain(error.status_code)) from error
        if isinstance(error, anthropic.APIConnectionError):
            raise AiError("The AI provider did not answer. Try again in a minute.") from error


class _ClaudeChat:
    def __init__(self, connection: Connection, system: str, history: list[dict], tools: list[Tool]):
        self.connection, self.system, self.messages = connection, system, list(history)
        self.tools = [{"name": t.name, "description": t.description, "input_schema": t.schema} for t in tools]

    async def next(self) -> Turn:
        async with _claude(self.connection.key) as client, _claude_errors():
            reply = await client.messages.create(
                model=self.connection.model, max_tokens=16000, system=self.system, tools=self.tools, messages=self.messages,
                cache_control={"type": "ephemeral"},
            )
        if reply.stop_reason == "refusal":
            return Turn("The AI provider declined to answer that.")
        self.messages.append({"role": "assistant", "content": reply.content})
        calls = [(b.id, b.name, b.input) for b in reply.content if b.type == "tool_use"] if reply.stop_reason == "tool_use" else []
        return Turn("".join(b.text for b in reply.content if b.type == "text"), calls)

    def add_results(self, results: list[tuple[str, str, bool]]) -> None:
        self.messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call_id, "content": text, "is_error": failed} for call_id, text, failed in results
        ]})
