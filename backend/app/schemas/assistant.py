from typing import Any, List, Literal, Optional

from pydantic import BaseModel, Field

Provider = Literal["ANTHROPIC", "OPENAI", "GEMINI", "GROQ", "OPENROUTER", "MISTRAL", "DEEPSEEK", "XAI", "CUSTOM"]


class AiAddress(BaseModel):
    provider: Provider
    base_url: Optional[str] = Field(default=None, max_length=300)
    key: Optional[str] = Field(default=None, min_length=8, max_length=500, repr=False)  # left out: the saved one


class AiConnectionIn(AiAddress):
    model: str = Field(min_length=1, max_length=200)
    audience: Literal["EVERYONE", "STAFF"] = "EVERYONE"


class AiConnectionOut(BaseModel):
    provider: Provider
    base_url: Optional[str] = None
    model: str
    key_hint: str
    audience: Literal["EVERYONE", "STAFF"]


class ProviderOut(BaseModel):
    id: Provider
    name: str


class AiSettingsOut(BaseModel):
    connection: Optional[AiConnectionOut] = None
    providers: List[ProviderOut]


class AssistantStatus(BaseModel):
    available: bool
    provider: Optional[str] = None


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=20_000)


class ChatRequest(BaseModel):
    messages: List[ChatMessage] = Field(min_length=1, max_length=40)


class Change(BaseModel):
    tool: str = Field(max_length=50)
    args: dict[str, Any]


class PreparedChange(Change):
    text: str


class ChatReply(BaseModel):
    text: str
    used: List[str]
    changes: List[PreparedChange]
