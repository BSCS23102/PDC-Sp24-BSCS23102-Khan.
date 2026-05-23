"""
StudySync Backend — PDC Assignment 4, Part 3
Student: M. Dawood Khan | BSCS 23102

Demonstrates Circuit Breaker pattern to handle LLM API failures.
"""

import time
import httpx
from enum import Enum
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

# ─────────────────────────────────────────────────────────────
# App
# ─────────────────────────────────────────────────────────────
app = FastAPI(title="StudySync API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─────────────────────────────────────────────────────────────
# MANDATORY: Custom header middleware (auto-zero if missing)
# ─────────────────────────────────────────────────────────────
@app.middleware("http")
async def add_student_id_header(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Student-ID"] = "BSCS23102"
    return response


# ─────────────────────────────────────────────────────────────
# Circuit Breaker Implementation
# ─────────────────────────────────────────────────────────────
class CircuitState(Enum):
    CLOSED    = "CLOSED"      # Normal: requests go through
    OPEN      = "OPEN"        # Tripped: requests are blocked instantly
    HALF_OPEN = "HALF_OPEN"   # Testing: one probe request allowed


class CircuitBreaker:
    """
    A simple Circuit Breaker that tracks LLM call failures.

    States:
      CLOSED    -> everything is fine, calls pass through
      OPEN      -> too many failures, reject immediately with fallback
      HALF_OPEN -> cooldown passed, allow one test request through
    """

    def __init__(self, failure_threshold: int = 3, recovery_timeout: int = 15):
        self.failure_threshold = failure_threshold   # failures before tripping
        self.recovery_timeout  = recovery_timeout    # seconds before trying again
        self.failure_count     = 0
        self.last_failure_time = None
        self.state             = CircuitState.CLOSED

    def _try_recover(self):
        """Move from OPEN to HALF_OPEN if cooldown has passed."""
        if (
            self.state == CircuitState.OPEN
            and self.last_failure_time is not None
            and (time.time() - self.last_failure_time) >= self.recovery_timeout
        ):
            self.state = CircuitState.HALF_OPEN

    def record_success(self):
        """A call succeeded — reset the breaker to CLOSED."""
        self.failure_count     = 0
        self.last_failure_time = None
        self.state             = CircuitState.CLOSED

    def record_failure(self):
        """A call failed — increment counter and maybe trip the breaker."""
        self.failure_count    += 1
        self.last_failure_time = time.time()
        if self.failure_count >= self.failure_threshold:
            self.state = CircuitState.OPEN

    def can_attempt(self) -> bool:
        """Return True if a real LLM call should be attempted."""
        self._try_recover()
        if self.state == CircuitState.CLOSED:
            return True
        if self.state == CircuitState.HALF_OPEN:
            return True   # one probe allowed
        return False      # OPEN: block immediately

    def status(self) -> dict:
        """Return current breaker state for monitoring."""
        seconds_until_retry = None
        if self.state == CircuitState.OPEN and self.last_failure_time:
            elapsed = time.time() - self.last_failure_time
            seconds_until_retry = max(0, round(self.recovery_timeout - elapsed, 1))
        return {
            "state":               self.state.value,
            "failure_count":       self.failure_count,
            "failure_threshold":   self.failure_threshold,
            "seconds_until_retry": seconds_until_retry,
        }


# One shared breaker instance for the LLM dependency
llm_breaker = CircuitBreaker(failure_threshold=3, recovery_timeout=15)

# Simulated LLM endpoint (points to a non-existent server to simulate outage)
FAKE_LLM_URL    = "http://127.0.0.1:19999/generate"
LLM_TIMEOUT_SEC = 5   # tight timeout instead of the naive 60s


# ─────────────────────────────────────────────────────────────
# Routes
# ─────────────────────────────────────────────────────────────

@app.get("/")
async def root():
    return {"message": "StudySync API is running", "student_id": "BSCS23102"}


@app.get("/health")
async def health():
    return {
        "status":          "ok",
        "circuit_breaker": llm_breaker.status(),
    }


@app.get("/circuit-status")
async def circuit_status():
    """Live view of the circuit breaker state."""
    return llm_breaker.status()


# ── BROKEN version (no circuit breaker) ──────────────────────
@app.get("/ask-llm/broken")
async def ask_llm_broken(prompt: str = "Summarize my notes"):
    """
    BEFORE FIX: naive synchronous call with no protection.
    If the LLM hangs, this endpoint hangs the entire server thread for 60 seconds.
    """
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                FAKE_LLM_URL,
                json={"prompt": prompt}
            )
            return {"answer": response.json().get("text", "No response")}
    except Exception as e:
        # Error is raised but the damage (thread blocked for 60s) is already done
        return JSONResponse(status_code=503, content={"error": str(e)})


# ── FIXED version (circuit breaker + fallback) ────────────────
@app.get("/ask-llm/fixed")
async def ask_llm_fixed(prompt: str = "Summarize my notes"):
    """
    AFTER FIX: Circuit Breaker wraps the LLM call.

    - CLOSED  -> call the LLM (with a tight 5s timeout)
    - OPEN    -> skip the network call entirely, return fallback instantly
    - HALF_OPEN -> allow one probe to check if LLM recovered
    """
    # Check breaker before touching the network
    if not llm_breaker.can_attempt():
        return JSONResponse(
            status_code=503,
            content={
                "source":         "fallback",
                "circuit_state":  llm_breaker.state.value,
                "answer":         "The AI assistant is temporarily unavailable. "
                                  "Please try again in a few moments.",
                "breaker_status": llm_breaker.status(),
            }
        )

    # Breaker is CLOSED or HALF_OPEN — attempt the real call
    try:
        async with httpx.AsyncClient(timeout=LLM_TIMEOUT_SEC) as client:
            response = await client.post(
                FAKE_LLM_URL,
                json={"prompt": prompt}
            )
            llm_breaker.record_success()
            return {
                "source":         "llm",
                "circuit_state":  llm_breaker.state.value,
                "answer":         response.json().get("text", ""),
            }

    except Exception:
        # LLM failed — record it, which may trip the breaker
        llm_breaker.record_failure()
        return JSONResponse(
            status_code=503,
            content={
                "source":         "fallback",
                "circuit_state":  llm_breaker.state.value,
                "answer":         "The AI assistant is temporarily unavailable. "
                                  "Please try again in a few moments.",
                "breaker_status": llm_breaker.status(),
            }
        )


@app.post("/reset-breaker")
async def reset_breaker():
    """Manually reset the circuit breaker (for demo purposes)."""
    llm_breaker.record_success()
    return {"message": "Circuit breaker reset to CLOSED", "status": llm_breaker.status()}
