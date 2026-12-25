# VERIFAI

VERIFAI is a single-tool web-search agent that verifies factual claims for
students and researchers. It triangulates a claim across multiple live sources
and returns a structured credibility verdict — **SUPPORTED / DISPUTED / FALSE /
UNVERIFIED** — with a confidence score, a plain-language summary, caveats, and
the sources it consulted.

## Setup

```bash
# 1. Get the code
git clone <your-repo-url>
cd verifai

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure your API key
cp .env.example .env
# then edit .env and set ANTHROPIC_API_KEY=sk-ant-...
```

## Run

```bash
uvicorn main:app --reload
```

## Open

Visit **http://localhost:8000** in your browser.

Enter a claim (or click an example chip), pick a verification mode, and press
**Verify this claim**.

You can also run the agent straight from the command line:

```bash
python agent.py "Humans have five senses" full
# add --challenge to also run the adversarial self-check:
python agent.py "Humans have five senses" full --challenge
```

## Verification modes

| Mode | What it does |
| --- | --- |
| **Full triangulation** | Finds the primary source, checks consensus across 3+ sources, checks retractions. |
| **Quick check** | Fast consensus scan across 2–3 sources — speed over depth. |
| **Academic focus** | Restricts to peer-reviewed sources (PubMed, arXiv, Cochrane, Nature, Science) and weighs study design. |
| **Retraction check** | Determines whether any paper behind the claim was retracted (Retraction Watch, PubMed). |

## Project context

- **Program:** Himshikhar Track — Agentic AI mini-project.
- **Topic 3:** Single-tool agent.
- **Goal:** demonstrate a clean, framework-free agentic loop around one tool.
- **Team:** Chandandeep Sharma, Neal Balsara, Amey Chorge.

## Architecture note

VERIFAI uses exactly **one tool** — Anthropic's built-in `web_search_20250305`
server tool — driven by an explicit **multi-turn agentic loop** written against
the raw Anthropic SDK (no LangChain, no LlamaIndex, no agent framework). The
model plans, searches, reads results, and re-searches as needed across turns;
the loop continues until the model finishes (`end_turn`) and emits its final
verdict. **Four verification modes** (full / quick / academic / retraction)
re-tune the search strategy without changing the loop.

```
frontend/index.html  ──POST /verify──>  main.py (FastAPI)  ──>  agent.py
                                                                  │
                                                       agentic loop + web_search
                                                                  │
            structured JSON verdict  <───────────────────────────┘
```

## Standout features

- **Glass-box agent trace** — every verdict shows the *real* `web_search` queries
  the agent issued and how many results each returned, captured from the loop
  itself (observed, never hallucinated). The agentic loop is literally on screen.
- **Adversarial self-check** — a one-click second pass (`POST /challenge`) that
  red-teams the verdict: it searches for the strongest evidence the verdict is
  *wrong*, then reports whether it **holds / weakened / overturned**, with its
  own search trace.
- **In-tool query expansion** — each verdict ends with agent-generated
  `follow_up_questions`; clicking one verifies it in place, so exploration stays
  inside VERIFAI. A client-side session trail lets students branch and backtrack
  without re-spending API calls.
- **Visual verdict** — an animated radial confidence gauge plus an evidence-
  balance bar that shows how the sources line up at a glance.

## Files

```
verifai/
├── main.py            # FastAPI app: GET / (UI) and POST /verify
├── agent.py           # The agent: system prompt, web_search tool, agentic loop
├── frontend/
│   └── index.html     # Single-file UI (HTML + CSS + JS, no build step)
├── .env.example       # ANTHROPIC_API_KEY=your_key_here
├── requirements.txt
└── README.md
```
