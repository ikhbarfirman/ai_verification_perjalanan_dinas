"""
vLLM Client - Async + Retry + Proper Error Handling
"""
import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from ..config import settings
from ..utils.logger import logger

class VLLMClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None, model: str | None = None):
        self.base_url = (base_url or settings.vllm_url).rstrip("/")
        self.api_key = api_key or settings.vllm_api_key
        self.model = model or settings.vllm_model
        self.headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}"
        }

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=8),
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.ConnectError)),
        reraise=True
    )
    async def chat_completion(self, system_prompt: str, user_prompt: str, max_tokens: int | None = None, temperature: float | None = None) -> str:
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            "max_tokens": max_tokens or settings.max_tokens,
            "temperature": temperature if temperature is not None else settings.temperature,
            # "top_p": settings.top_p
        }

        async with httpx.AsyncClient(timeout=settings.llm_timeout) as client:
            print(url)
            response = await client.post(url, headers=self.headers, json=payload)

        if response.status_code != 200:
            logger.error(f"vLLM error {response.status_code}: {response.text[:500]}")
            raise RuntimeError(f"vLLM request failed: {response.status_code}")

        result = response.json()
        try:
            return result["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as e:
            raise RuntimeError(f"Invalid vLLM response format: {result}") from e
