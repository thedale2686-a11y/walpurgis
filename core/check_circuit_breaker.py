"""
Generic per-check circuit breaker for the anomaly agent.

Any periodic check (identified by a simple string name, e.g. an
observable_id) can call record_failure()/record_success() on a
CheckCircuitBreaker. After `failure_threshold` consecutive failures
(default 5) or `stale_after_seconds` of continuous failure (default 6h),
the check is marked STALE: exactly one clear log line is emitted and the
caller should stop re-alerting / re-mitigating for that check. The next
recorded success clears the flag (and logs a single recovery line).

State is small and reloaded from / saved to a JSON file on every call, so
it's safe for multiple modules (e.g. HistorianModule and
AnomalyDetectorModule) to each hold their own instance - they all read and
write the same file and stay in sync - and the breaker survives restarts
of the agent.

Deliberately minimal: this is a small personal codebase, not a framework.
"""

import json
import time
import threading
import logging
from pathlib import Path

logger = logging.getLogger("AntigravityAgent.CircuitBreaker")

STATE_FILE = Path("/home/dale/.agy/core/circuit_breaker_state.json")
DEFAULT_FAILURE_THRESHOLD = 5            # consecutive failures
DEFAULT_STALE_AFTER_SECONDS = 6 * 3600   # or 6h of continuous failure

_lock = threading.Lock()


class CheckCircuitBreaker:
    def __init__(self, state_file: Path = STATE_FILE,
                 failure_threshold: int = DEFAULT_FAILURE_THRESHOLD,
                 stale_after_seconds: int = DEFAULT_STALE_AFTER_SECONDS):
        self.state_file = state_file
        self.failure_threshold = failure_threshold
        self.stale_after_seconds = stale_after_seconds

    def _load(self):
        if self.state_file.exists():
            try:
                with open(self.state_file, 'r') as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"CircuitBreaker: error loading state file: {e}")
        return {}

    def _save(self, state):
        try:
            with open(self.state_file, 'w') as f:
                json.dump(state, f, indent=2)
        except Exception as e:
            logger.error(f"CircuitBreaker: error saving state file: {e}")

    def is_stale(self, check_name: str) -> bool:
        with _lock:
            state = self._load()
            return bool(state.get(check_name, {}).get("stale", False))

    def record_success(self, check_name: str) -> bool:
        """Record a clean success. Clears any failure streak / stale flag.
        Returns False (a successful check is never stale)."""
        with _lock:
            state = self._load()
            entry = state.get(check_name)
            if entry and (entry.get("consecutive_failures") or entry.get("stale")):
                was_stale = entry.get("stale", False)
                state[check_name] = {
                    "consecutive_failures": 0,
                    "first_failure_time": None,
                    "stale": False,
                }
                self._save(state)
                if was_stale:
                    logger.info(
                        f"Circuit breaker: check '{check_name}' succeeded again; "
                        f"clearing stale flag, resuming normal alerting."
                    )
            return False

    def record_failure(self, check_name: str) -> bool:
        """Record a failure for check_name. Returns True if the check is
        now (or already was) STALE - callers should suppress further
        alerting/mitigation for it while this is True."""
        with _lock:
            state = self._load()
            entry = state.setdefault(check_name, {
                "consecutive_failures": 0,
                "first_failure_time": None,
                "stale": False,
            })
            already_stale = entry.get("stale", False)
            entry["consecutive_failures"] = entry.get("consecutive_failures", 0) + 1
            now = time.time()
            if not entry.get("first_failure_time"):
                entry["first_failure_time"] = now
            elapsed = now - entry["first_failure_time"]

            if not already_stale and (
                entry["consecutive_failures"] >= self.failure_threshold
                or elapsed >= self.stale_after_seconds
            ):
                entry["stale"] = True
                self._save(state)
                logger.warning(
                    f"Circuit breaker: check '{check_name}' marked stale after "
                    f"{entry['consecutive_failures']} consecutive failures; "
                    f"suppressing further alerts until it succeeds again."
                )
                return True

            self._save(state)
            return entry["stale"]
