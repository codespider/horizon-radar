from typing import Protocol


class ProviderError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


class LLMProvider(Protocol):
    name: str

    def chat_completion(self, model_id: str, system_prompt: str, user_content: str) -> str: ...
