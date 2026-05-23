M. Dawood Khan | BSCS 23102

# PDC Assignment 4 — Building Resilient Distributed Systems
## Part 3: Circuit Breaker for LLM Fault Tolerance

---

### Problem Solved
**Problem 3 (Fault Tolerance):** The external LLM API goes down and takes 60 seconds to
timeout. Because FastAPI waits synchronously, every request blocks a server thread. Once all
threads are exhausted, the entire application hangs for every user, even those not using the LLM.

### Fix Implemented
A **Circuit Breaker** pattern wraps every LLM call:
- **CLOSED** — normal operation, calls go through with a tight 5-second timeout
- **OPEN** — after 3 consecutive failures, the breaker trips; all calls return a fallback instantly (no network call made, no threads blocked)
- **HALF_OPEN** — after 15 seconds, one probe request is allowed to check if LLM recovered

---

## How to Run

### 1. Install dependencies
```bash
pip install fastapi uvicorn httpx tenacity
```

### 2. Start the server
```bash
cd studysync
uvicorn main:app --reload
```

Server runs at: http://127.0.0.1:8000

### 3. Run the test suite (in a second terminal)
```bash
python test_circuit_breaker.py
```

---

## API Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /` | Health check |
| `GET /health` | Server + circuit breaker status |
| `GET /circuit-status` | Live circuit breaker state |
| `GET /ask-llm/broken?prompt=...` | BEFORE fix — naive LLM call (hangs on outage) |
| `GET /ask-llm/fixed?prompt=...` | AFTER fix — circuit breaker protected |
| `POST /reset-breaker` | Reset breaker to CLOSED (for demo) |

---

## Demo Script (for 2-minute video)

1. Start server: `uvicorn main:app --reload`
2. Open browser to `http://127.0.0.1:8000/docs`
3. **BEFORE** — call `/ask-llm/broken` — show it hanging for the full timeout
4. **AFTER** — call `/ask-llm/fixed` three times — show breaker trip to OPEN
5. Call `/ask-llm/fixed` again — show instant fallback response
6. Call `/health` — show rest of app is still responding normally
7. Run `python test_circuit_breaker.py` — show all tests passing

---

## Mandatory Header
Every API response includes:
```
X-Student-ID: BSCS23102
```
Implemented via FastAPI middleware in `main.py`.

---

## Repository
`PDC-Sp24-BSCS23102-Khan`
