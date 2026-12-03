import threading
import time
from collections.abc import Callable
from enum import StrEnum

from core.config import settings
from core.logger import logger


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    """Thread-safe Closed -> Open -> Half-Open circuit breaker."""

    def __init__(
        self,
        name: str,
        failure_threshold: int,
        cooldown_seconds: float,
        half_open_max_calls: int = 1,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.name = name
        self._failure_threshold = max(1, failure_threshold)
        self._cooldown_seconds = max(0.0, cooldown_seconds)
        self._half_open_max_calls = max(1, half_open_max_calls)
        self._clock = clock
        self._lock = threading.Lock()
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._opened_at = 0.0
        self._half_open_in_flight = 0

    @property
    def state(self) -> CircuitState:
        with self._lock:
            if (
                self._state == CircuitState.OPEN
                and (self._clock() - self._opened_at) >= self._cooldown_seconds
            ):
                return CircuitState.HALF_OPEN
            return self._state

    def allow_request(self) -> bool:
        with self._lock:
            if self._state == CircuitState.CLOSED:
                return True
            if self._state == CircuitState.OPEN:
                if (self._clock() - self._opened_at) < self._cooldown_seconds:
                    return False
                self._state = CircuitState.HALF_OPEN
                self._half_open_in_flight = 1
                logger.info(f"Circuit '{self.name}' transitioned OPEN -> HALF_OPEN")
                return True
            # HALF_OPEN: permit bounded trial probes
            if self._half_open_in_flight < self._half_open_max_calls:
                self._half_open_in_flight += 1
                return True
            return False

    def record_success(self) -> None:
        with self._lock:
            prev = self._state
            self._state = CircuitState.CLOSED
            self._failure_count = 0
            self._opened_at = 0.0
            self._half_open_in_flight = 0
            if prev != CircuitState.CLOSED:
                logger.info(f"Circuit '{self.name}' transitioned {prev} -> CLOSED")

    def record_failure(self) -> None:
        with self._lock:
            if self._state == CircuitState.HALF_OPEN:
                self._state = CircuitState.OPEN
                self._opened_at = self._clock()
                self._half_open_in_flight = 0
                logger.warning(f"Circuit '{self.name}' probe failed; reopened for {self._cooldown_seconds}s")
                return
            self._failure_count += 1
            if self._state == CircuitState.CLOSED and self._failure_count >= self._failure_threshold:
                self._state = CircuitState.OPEN
                self._opened_at = self._clock()
                logger.warning(
                    f"Circuit '{self.name}' OPENED after {self._failure_count} consecutive failures "
                    f"(cooldown={self._cooldown_seconds}s)"
                )

    def reset(self) -> None:
        with self._lock:
            self._state = CircuitState.CLOSED
            self._failure_count = 0
            self._opened_at = 0.0
            self._half_open_in_flight = 0


_BREAKER_LOCK = threading.Lock()
_GROQ_BREAKER: CircuitBreaker | None = None
_GROQ_BREAKER_KEY: tuple[int, float, int] | None = None


def get_groq_circuit_breaker() -> CircuitBreaker:
    global _GROQ_BREAKER, _GROQ_BREAKER_KEY
    cfg = settings.llm
    key = (
        cfg.groq_circuit_failure_threshold,
        cfg.groq_circuit_cooldown_seconds,
        cfg.groq_circuit_half_open_max_calls,
    )
    with _BREAKER_LOCK:
        if _GROQ_BREAKER is None or _GROQ_BREAKER_KEY != key:
            _GROQ_BREAKER = CircuitBreaker(
                name="groq",
                failure_threshold=key[0],
                cooldown_seconds=key[1],
                half_open_max_calls=key[2],
            )
            _GROQ_BREAKER_KEY = key
        return _GROQ_BREAKER


def reset_groq_circuit_breaker() -> None:
    global _GROQ_BREAKER, _GROQ_BREAKER_KEY
    with _BREAKER_LOCK:
        if _GROQ_BREAKER is not None:
            _GROQ_BREAKER.reset()
        _GROQ_BREAKER = None
        _GROQ_BREAKER_KEY = None
