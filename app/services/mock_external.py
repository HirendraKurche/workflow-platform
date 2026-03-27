"""
Mock External Dependency
------------------------
Simulates an external KYC / credit bureau API that randomly fails.
Uses tenacity for retry with exponential backoff — no Celery needed.

Fail rate is configurable so tests can force failure or success.
"""
import random
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

# Global override for tests: set to True/False/None (None = random)
_FORCE_RESULT: bool | None = None


def set_mock_result(result: bool | None):
    """Test helper — force the mock to always pass (True), always fail (False), or be random (None)."""
    global _FORCE_RESULT
    _FORCE_RESULT = result


class ExternalDependencyError(Exception):
    pass


@retry(
    retry=retry_if_exception_type(ExternalDependencyError),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=0.5, min=0.5, max=4),
    reraise=True,
)
def call_external_dependency(endpoint: str, payload: dict) -> dict:
    """
    Calls mock external API with automatic retry on failure.
    Retries up to 3 times with exponential backoff: 0.5s, 1s, 2s.
    """
    if _FORCE_RESULT is False:
        raise ExternalDependencyError(f"Mock endpoint '{endpoint}' is down")

    if _FORCE_RESULT is True or random.random() > 0.3:  # 70% success rate
        return {"status": "verified", "endpoint": endpoint}

    raise ExternalDependencyError(f"Mock endpoint '{endpoint}' returned a transient error")
