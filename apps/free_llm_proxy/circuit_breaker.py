"""Circuit breaker and cooldown tracker for provider health and rate limits."""

from datetime import UTC
from email.utils import parsedate_to_datetime
import time

# Provider-fault 4xx errors that warrant a temporary cooldown. Caller-fault
# 400/413/422 are excluded so one bad payload never poisons a healthy provider globally.
_DETERMINISTIC_4XX = frozenset({401, 403, 408, 409})
_CALLER_FAULT_4XX = frozenset({400, 413, 422})
MAX_COOLDOWN_SECONDS = 900.0


class CircuitBreaker:
    def __init__(self, default_cooldown_seconds: int = 60):
        self.default_cooldown = default_cooldown_seconds
        # provider_id -> cooldown_until_timestamp
        self._cooldowns: dict[str, float] = {}
        # provider_id -> consecutive_failures
        self._failures: dict[str, int] = {}
        # provider_id -> total_429_count
        self._rate_limit_hits: dict[str, int] = {}

    def is_healthy(self, provider_id: str) -> bool:
        """Checks if a provider is ready to receive requests (not in cooldown)."""
        cooldown_until = self._cooldowns.get(provider_id, 0.0)
        now = time.monotonic()
        if now >= cooldown_until:
            if provider_id in self._cooldowns:
                del self._cooldowns[provider_id]
                self._failures[provider_id] = 0
            return True
        return False

    def get_cooldown_remaining(self, provider_id: str) -> float:
        """Returns remaining cooldown in seconds, or 0.0 if healthy."""
        cooldown_until = self._cooldowns.get(provider_id, 0.0)
        remaining = cooldown_until - time.monotonic()
        return max(0.0, round(remaining, 1))

    def _strike(self, provider_id: str) -> None:
        """Counts one transient failure and cools the provider on the second."""
        self._failures[provider_id] = self._failures.get(provider_id, 0) + 1
        if self._failures[provider_id] >= 2:
            self._cooldowns[provider_id] = time.monotonic() + self.default_cooldown

    def _parse_cooldown_seconds(self, retry_after: float | str | None) -> float:
        cooldown = float(self.default_cooldown)
        if retry_after is not None:
            try:
                parsed = float(retry_after)
                if parsed > 1_000_000_000:
                    parsed = parsed - time.time()
                if parsed > 0:
                    cooldown = parsed
            except (ValueError, TypeError):
                try:
                    dt = parsedate_to_datetime(str(retry_after))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=UTC)
                    parsed = dt.timestamp() - time.time()
                    if parsed > 0:
                        cooldown = parsed
                except (ValueError, TypeError, IndexError, OverflowError):
                    pass
        return min(cooldown, MAX_COOLDOWN_SECONDS)

    def record_failure(
        self,
        provider_id: str,
        status_code: int = 429,
        retry_after: float | str | None = None,
    ) -> None:
        """Records an error and trips the circuit breaker on 429, deterministic 4xx, or repeated 5xx."""
        if status_code in _CALLER_FAULT_4XX:
            return
        now = time.monotonic()
        self._failures[provider_id] = self._failures.get(provider_id, 0) + 1

        if status_code == 429:
            self._rate_limit_hits[provider_id] = (
                self._rate_limit_hits.get(provider_id, 0) + 1
            )
            self._cooldowns[provider_id] = now + self._parse_cooldown_seconds(
                retry_after
            )

        elif status_code in _DETERMINISTIC_4XX:
            self._cooldowns[provider_id] = now + self.default_cooldown

        elif status_code >= 500:
            if self._failures[provider_id] >= 2:
                self._cooldowns[provider_id] = now + self.default_cooldown

    def record_stream_failure(self, provider_id: str) -> None:
        """Records a stream that died mid-flight (truncated relay or pre-token EOF)."""
        self._strike(provider_id)

    def record_success(self, provider_id: str) -> None:
        """Resets consecutive failure count and clears active cooldown on completion."""
        self._failures[provider_id] = 0
        self._cooldowns.pop(provider_id, None)

    def reset(self, provider_id: str) -> None:
        """Manually clears cooldown and failure status."""
        self._cooldowns.pop(provider_id, None)
        self._failures[provider_id] = 0

    def get_status_overview(self) -> dict[str, dict]:
        """Returns overview of all tracked providers for status/metrics."""
        all_providers = (
            set(self._cooldowns.keys())
            | set(self._failures.keys())
            | set(self._rate_limit_hits.keys())
        )
        overview = {}
        for prov in all_providers:
            remaining = self.get_cooldown_remaining(prov)
            overview[prov] = {
                "healthy": remaining == 0.0,
                "cooldown_remaining_sec": remaining,
                "consecutive_failures": self._failures.get(prov, 0),
                "rate_limit_hits": self._rate_limit_hits.get(prov, 0),
            }
        return overview
