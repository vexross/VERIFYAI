"""
VERIFAI — FastAPI backend.

Two routes:
  GET  /        -> serves the single-file frontend (frontend/index.html)
  POST /verify  -> runs the verification agent and returns its JSON verdict

The agent itself lives in agent.py; this file is just the thin web layer.
"""

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from agent import verify_claim, challenge_verdict

app = FastAPI(title="VERIFAI", description="Single-tool claim verification agent")

# Allow the browser frontend to call /verify during local development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # submission-simple: open CORS for localhost dev
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND = os.path.join(os.path.dirname(__file__), "frontend", "index.html")


class VerifyRequest(BaseModel):
    claim: str
    mode: str = "full"


class ChallengeRequest(BaseModel):
    claim: str
    verdict: str
    summary: str = ""
    mode: str = "full"


@app.get("/")
def index():
    """Serve the single-file UI."""
    return FileResponse(FRONTEND)


@app.post("/verify")
def verify(req: VerifyRequest):
    """
    Run the VERIFAI agent on the submitted claim and return its verdict JSON.

    On any failure we return {"error": "..."} with HTTP 500 so the frontend can
    show a clean error state instead of a raw stack trace.
    """
    try:
        result = verify_claim(req.claim, req.mode)
        return JSONResponse(content=result)
    except Exception as exc:  # noqa: BLE001 — surface every failure to the UI
        return JSONResponse(status_code=500, content={"error": str(exc)})


@app.post("/challenge")
def challenge(req: ChallengeRequest):
    """
    Adversarial self-check: red-team an existing verdict and report whether it
    survives. Same error contract as /verify.
    """
    try:
        result = challenge_verdict(req.claim, req.verdict, req.summary, req.mode)
        return JSONResponse(content=result)
    except Exception as exc:  # noqa: BLE001 — surface every failure to the UI
        return JSONResponse(status_code=500, content={"error": str(exc)})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
