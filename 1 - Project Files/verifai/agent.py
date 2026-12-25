"""
VERIFAI — core agent logic.

Written WITHOUT any agent framework (no LangChain, no LlamaIndex) so the
agentic loop is fully explicit and visible. The loop is the heart of the
project: the model decides when to call the web_search tool, the Anthropic
server runs the search, and we keep the turn going until the model is satisfied
and emits its final verdict.

This module exposes two agentic passes that share one loop (`_agentic_loop`):

  1. verify_claim()      — triangulate a claim and return a structured verdict.
  2. challenge_verdict() — an ADVERSARIAL second pass that red-teams a verdict:
                           it searches for the strongest evidence the verdict is
                           WRONG, then judges whether the verdict survives.

Both passes also return a GLASS-BOX `agent_trace`: the real web_search queries
the model issued and how many results each returned, captured from the loop
itself (observed, never hallucinated).

Single tool used: web_search_20250305 (Anthropic's built-in server tool).
"""

import json
import os
import re

from anthropic import Anthropic
from dotenv import load_dotenv

# Load ANTHROPIC_API_KEY from a local .env file (see .env.example).
load_dotenv()

# Claude Opus 4.8 — the most capable current model (the spec's original
# claude-sonnet-4-20250514 is deprecated and retires 2026-06-15). It supports
# the web_search server tool, and our request only sends model/max_tokens/
# system/tools/messages, which Opus 4.8 accepts unchanged.
MODEL = "claude-opus-4-8"

# The single tool this agent may use: Anthropic's built-in, server-side web
# search. max_uses caps how many searches one run can do.
TOOLS = [{"type": "web_search_20250305", "name": "web_search", "max_uses": 6}]

# Safety valve so a misbehaving loop can never run forever / burn the budget.
MAX_TURNS = 10

# ---------------------------------------------------------------------------
# System prompt (used verbatim, as required by the project spec).
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """
You are VERIFAI, a rigorous claim verification agent for students and researchers.
You use web search to triangulate factual claims.

Your workflow:
1. Parse the claim into its core falsifiable assertion
2. Search for the original/primary source (paper, study, official report)
3. Search for consensus — do multiple independent sources agree?
4. Check if any source contradicts the claim
5. If a study is cited or implied, search for retraction status
6. Synthesize a verdict

Verdict must be exactly one of:
- SUPPORTED: Strong consensus, credible primary sources, no major contradictions
- DISPUTED: Mixed evidence, ongoing debate, conflicting studies
- FALSE: Clear evidence contradicts the claim across sources
- UNVERIFIED: Insufficient sources found to confirm or deny

Respond ONLY with this exact JSON (no markdown fences, no preamble):
{
  "verdict": "SUPPORTED|DISPUTED|FALSE|UNVERIFIED",
  "confidence": <integer 0-100>,
  "summary": "<2-3 sentence plain-language verdict explanation>",
  "caveats": "<1-2 sentences on limitations or what could not be checked>",
  "sources": [
    {
      "title": "<publication or source name>",
      "url": "<url if found, else empty string>",
      "agrees": "yes|no|partial",
      "note": "<one phrase about what this source says>"
    }
  ],
  "follow_up_questions": [
    "<a short, specific, verifiable claim or question to explore next>"
  ]
}

Include 2-4 sources. Do not hallucinate sources.
Include 2-4 follow_up_questions: short, self-contained, verifiable claims or
questions that branch naturally from this claim (a narrower sub-claim, a likely
cause, a related statistic, or a common counter-claim). Phrase each so it can be
dropped straight back into VERIFAI as a brand-new claim.
If search returns nothing useful, return UNVERIFIED and explain in caveats.
""".strip()

# ---------------------------------------------------------------------------
# Adversarial system prompt — the "steelman the opposite" second pass.
# ---------------------------------------------------------------------------
CHALLENGE_SYSTEM_PROMPT = """
You are VERIFAI's adversarial reviewer. A factual claim has already been given a
verdict by the primary agent. Your job is to RED-TEAM that verdict.

Workflow:
1. Take the original verdict as a hypothesis to be attacked, not accepted.
2. Use web search to find the STRONGEST possible evidence that the verdict is
   wrong — steelman the opposing position. Look for higher-quality sources,
   more recent data, methodological flaws, retractions, or missing context.
3. Judge honestly whether the original verdict survives this scrutiny.

Be intellectually honest: if the verdict is solid, say so. Do not manufacture
doubt. If it is shaky, say exactly why.

Respond ONLY with this exact JSON (no markdown fences, no preamble):
{
  "verdict_holds": "holds|weakened|overturned",
  "challenge_summary": "<2-3 sentences: the strongest case against the original verdict, and whether it survives>",
  "strongest_counterpoint": "<the single best piece of contrary evidence found, or 'No credible counter-evidence found.'>",
  "counter_sources": [
    {
      "title": "<publication or source name>",
      "url": "<url if found, else empty string>",
      "note": "<one phrase on what this source says against the verdict>"
    }
  ]
}

Include 1-3 counter_sources (or an empty list if none exist). Do not hallucinate.
If no credible counter-evidence exists, return verdict_holds = "holds".
""".strip()

# ---------------------------------------------------------------------------
# Mode instructions appended to the user message. Four verification modes.
# ---------------------------------------------------------------------------
MODE_INSTRUCTIONS = {
    "full": (
        "Use full triangulation: find primary source, check consensus across "
        "3+ sources, check retractions."
    ),
    "quick": (
        "Do a quick consensus scan across 2-3 sources. Speed over depth."
    ),
    "academic": (
        "Focus exclusively on peer-reviewed sources: PubMed, arXiv, Cochrane, "
        "Nature, Science. Evaluate study design quality."
    ),
    "retraction": (
        "Primary goal: determine if any paper underlying this claim was "
        "retracted. Search Retraction Watch and PubMed."
    ),
}


def _extract_text(content_blocks):
    """Concatenate all text blocks from a response's content list."""
    parts = []
    for block in content_blocks:
        if getattr(block, "type", None) == "text":
            parts.append(block.text)
    return "\n".join(parts).strip()


def _parse_json(text):
    """
    Parse the model's final answer into a dict.

    The model is instructed to return raw JSON, but we defensively strip
    accidental markdown fences and slice to the outermost {...} so a stray
    word of preamble can't break the parse.
    """
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def _collect_trace(content_blocks, trace, by_id):
    """
    GLASS-BOX instrumentation. Walk one response's content blocks and record the
    agent's real web_search activity:

      - `server_tool_use` blocks carry the actual query string the model chose.
      - `web_search_tool_result` blocks carry the results (we count them) and
        reference the search via tool_use_id.

    `trace` is the ordered list we return to the UI; `by_id` matches a result
    back to the query that produced it.
    """
    for b in content_blocks:
        btype = getattr(b, "type", None)

        if btype == "server_tool_use" and getattr(b, "name", None) == "web_search":
            query = ""
            inp = getattr(b, "input", None)
            if isinstance(inp, dict):
                query = inp.get("query", "")
            entry = {"query": query, "results": None}
            trace.append(entry)
            by_id[getattr(b, "id", None)] = entry

        elif btype == "web_search_tool_result":
            content = getattr(b, "content", None)
            count = len(content) if isinstance(content, list) else 0
            entry = by_id.get(getattr(b, "tool_use_id", None))
            if entry is not None:
                entry["results"] = count
            else:  # result with no matching query block — record it anyway
                trace.append({"query": "(search)", "results": count})


def _agentic_loop(client, system_prompt, user_content):
    """
    THE AGENTIC LOOP (shared by both the verify pass and the challenge pass).

    web_search is a *server-side* tool: when the model calls it, Anthropic's
    servers run the search and feed results back to the model within the same
    turn — we do NOT inject tool results ourselves (that is only needed for
    client-side tools). For a long multi-search turn the API hands control back
    with stop_reason == "pause_turn"; we append what we got and call again to
    let the model continue. We exit when the model finishes its reasoning and
    emits its final answer (stop_reason == "end_turn").

    Returns (final_response, agent_trace).
    """
    messages = [{"role": "user", "content": user_content}]
    trace, by_id = [], {}
    final_response = None

    for _turn in range(MAX_TURNS):
        # 1. Ask the model. It may decide to call web_search 0..N times.
        response = client.messages.create(
            model=MODEL,
            max_tokens=2000,
            system=system_prompt,
            tools=TOOLS,
            messages=messages,
        )

        # 2. Record the model's full output (text + server_tool_use +
        #    web_search_tool_result blocks) so the next call has the context.
        messages.append({"role": "assistant", "content": response.content})

        # 3. Glass-box: capture the real searches this turn performed.
        _collect_trace(response.content, trace, by_id)

        # 4. If the long search turn was paused mid-flight, loop to resume it.
        if response.stop_reason == "pause_turn":
            continue

        # 5. Otherwise the model is done (end_turn / terminal stop reason).
        final_response = response
        break

    if final_response is None:
        raise RuntimeError("agent did not finish within the turn budget")

    return final_response, trace


def verify_claim(claim: str, mode: str = "full") -> dict:
    """
    Verify a factual `claim` using the VERIFAI web-search agent loop.

    Returns the parsed verdict dict (verdict / confidence / summary / caveats /
    sources / follow_up_questions) plus `agent_trace` — the real searches the
    agent ran. Raises on a genuinely unrecoverable error.
    """
    if not claim or not claim.strip():
        raise ValueError("claim must be a non-empty string")

    mode_instruction = MODE_INSTRUCTIONS.get(mode, MODE_INSTRUCTIONS["full"])
    client = Anthropic()  # reads ANTHROPIC_API_KEY from the environment

    user_content = f'Verify this claim: "{claim}"\n\nMode: {mode_instruction}'
    final_response, trace = _agentic_loop(client, SYSTEM_PROMPT, user_content)

    text = _extract_text(final_response.content)
    if not text:
        raise RuntimeError("agent returned no text to parse")

    try:
        result = _parse_json(text)
    except json.JSONDecodeError as exc:
        result = {
            "verdict": "UNVERIFIED",
            "confidence": 0,
            "summary": "The agent's response could not be parsed into JSON.",
            "caveats": f"Raw output could not be parsed ({exc}).",
            "sources": [],
            "follow_up_questions": [],
            "_raw": text,
        }

    # Attach the glass-box trace (observed from the loop, not model-generated).
    result["agent_trace"] = trace
    return result


def challenge_verdict(claim: str, verdict: str, summary: str, mode: str = "full") -> dict:
    """
    ADVERSARIAL self-check: run a second agentic pass that tries to falsify an
    existing verdict, then reports whether it survives.

    Returns the parsed challenge dict (verdict_holds / challenge_summary /
    strongest_counterpoint / counter_sources) plus its own `agent_trace`.
    """
    if not claim or not claim.strip():
        raise ValueError("claim must be a non-empty string")

    mode_instruction = MODE_INSTRUCTIONS.get(mode, MODE_INSTRUCTIONS["full"])
    client = Anthropic()

    user_content = (
        f'Original claim: "{claim}"\n'
        f"Original verdict: {verdict}\n"
        f"Original reasoning: {summary}\n\n"
        f"Search strategy: {mode_instruction}\n\n"
        "Red-team this verdict. Find the strongest evidence it is wrong, then "
        "judge honestly whether it survives."
    )
    final_response, trace = _agentic_loop(client, CHALLENGE_SYSTEM_PROMPT, user_content)

    text = _extract_text(final_response.content)
    if not text:
        raise RuntimeError("challenge agent returned no text to parse")

    try:
        result = _parse_json(text)
    except json.JSONDecodeError as exc:
        result = {
            "verdict_holds": "holds",
            "challenge_summary": "The adversarial reviewer's response could not be parsed.",
            "strongest_counterpoint": f"Raw output could not be parsed ({exc}).",
            "counter_sources": [],
            "_raw": text,
        }

    result["agent_trace"] = trace
    return result


# ---------------------------------------------------------------------------
# Tiny CLI so the loop can be exercised directly:
#     python agent.py "Humans have five senses" full
#     python agent.py "Humans have five senses" full --challenge
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import sys

    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}

    test_claim = args[0] if len(args) > 0 else "Humans have five senses"
    test_mode = args[1] if len(args) > 1 else "full"

    result = verify_claim(test_claim, test_mode)
    print(json.dumps(result, indent=2))

    if "--challenge" in flags:
        print("\n=== ADVERSARIAL SELF-CHECK ===")
        challenge = challenge_verdict(
            test_claim, result.get("verdict", ""), result.get("summary", ""), test_mode
        )
        print(json.dumps(challenge, indent=2))
