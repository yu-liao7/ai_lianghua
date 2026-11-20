"""Switchable LLM providers. The deterministic provider keeps local development testable."""
import json
import os
from dataclasses import dataclass
from urllib.request import Request, urlopen


class LLMProvider:
    name = "base"

    def complete(self, system: str, user: str) -> str:
        raise NotImplementedError


class DeterministicProvider(LLMProvider):
    name = "deterministic"

    def complete(self, system: str, user: str) -> str:
        return "请提供标的代码、回测区间和策略参数；AI 只负责解析和解释，计算由量化引擎完成。"


class OpenAICompatibleProvider(LLMProvider):
    """Works with OpenAI and OpenAI-compatible gateways without requiring an SDK."""
    name = "openai-compatible"

    def __init__(self, api_key, model, base_url="https://api.openai.com/v1", timeout=45):
        if not api_key:
            raise ValueError("QUANT_LLM_API_KEY 未配置")
        self.api_key, self.model, self.base_url, self.timeout = api_key, model, base_url.rstrip("/"), timeout

    def complete(self, system, user):
        body = json.dumps({"model": self.model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "temperature": 0.1}).encode()
        request = Request(self.base_url + "/chat/completions", data=body, headers={"Authorization": "Bearer " + self.api_key, "Content-Type": "application/json"}, method="POST")
        try:
            with urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read())
        except Exception as exc:
            raise RuntimeError(f"模型请求失败: {exc}") from exc
        return payload["choices"][0]["message"]["content"]


@dataclass
class ProviderConfig:
    provider: str = "deterministic"
    model: str = "gpt-4o-mini"
    api_key: str = ""
    base_url: str = "https://api.openai.com/v1"


def get_provider(config: ProviderConfig | None = None) -> LLMProvider:
    config = config or ProviderConfig(os.getenv("QUANT_LLM_PROVIDER", "deterministic"), os.getenv("QUANT_LLM_MODEL", "gpt-4o-mini"), os.getenv("QUANT_LLM_API_KEY", ""), os.getenv("QUANT_LLM_BASE_URL", "https://api.openai.com/v1"))
    if config.provider == "deterministic":
        return DeterministicProvider()
    if config.provider in {"openai", "openai-compatible"}:
        return OpenAICompatibleProvider(config.api_key, config.model, config.base_url)
    raise ValueError(f"未配置可用的 LLM provider: {config.provider}")
