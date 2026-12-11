import logging

import httpx

logger = logging.getLogger(__name__)

class AnswerCache:
    def __init__(self, url: str, token: str):
        self.client = httpx.Client(
            base_url=url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=2.0,
        )

    def get(self, key: str) -> str | None:
        result = self._command(["GET", key])
        return result if isinstance(result, str) else None

    def set(self, key: str, answer: str) -> None:
        self._command(["SET", key, answer, "EX", 900])

    def ping(self) -> bool:
        return self._command(["PING"]) == "PONG"

    def _command(self, command: list[str | int]) -> object:
        try:
            response = self.client.post("/", json=command)
            response.raise_for_status()
            payload = response.json()
            if isinstance(payload, dict) and "result" in payload:
                return payload["result"]
        except (httpx.HTTPError, ValueError):
            pass
        logger.warning("Upstash cache request failed.")
        return None

    def close(self) -> None:
        self.client.close()
