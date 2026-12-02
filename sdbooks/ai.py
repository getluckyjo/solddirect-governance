"""Ask Claude to classify bank lines that no rule matched.

Runs only when ANTHROPIC_API_KEY (or another Anthropic credential) is available.
Answers are stored in review/claude.yaml, so each line is asked about once and
every rebuild is reproducible.  Answers below 0.8 confidence are posted but
listed under "Needs your eye".  To make a decision permanent for similar lines,
turn it into a rule in config/rules.yaml.
"""
from __future__ import annotations

import json
import os
import random
from collections import defaultdict
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "review" / "claude.yaml"
MODEL = os.environ.get("SDBOOKS_MODEL", "claude-opus-5-5")
BATCH = 120

def _system() -> str:
    import yaml
    c = yaml.safe_load((ROOT / "config" / "company.yaml").read_text())
    return (f"You are the bookkeeper for {c['company']}. " + c.get("bookkeeper_context", "").strip() + """
Classify each bank line into exactly one account from the chart. Use 850 Suspense when the line cannot be
placed with reasonable confidence; never guess a loan account for an unknown person.
Confidence is your probability that the account is right.""")


def _client():
    import anthropic

    return anthropic.Anthropic()


def available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def _examples(rows, k: int = 80):
    by_acct = defaultdict(list)
    for r in rows:
        if r["source"] == "rule":
            by_acct[r["account"]].append(r)
    rng = random.Random(7)
    out = []
    for acct, rs in sorted(by_acct.items()):
        for r in rng.sample(rs, min(4, len(rs))):
            out.append({"description": r["description"][:90], "amount": float(r["amount"]), "account": acct})
    return out[:k]


def classify(lg) -> int:
    """Classify every unruled suspense line not yet in review/claude.yaml. Returns how many were added."""
    store = yaml.safe_load(STORE.read_text()) if STORE.exists() else {}
    store = store or {}
    todo = [r for r in lg.bank_rows if r["source"] == "suspense" and r["id"] not in store]
    if not todo or not available():
        return 0
    usable = {c: a for c, a in lg.accounts.items() if a["type"] != "equity" and c not in ("090", "091", "999")}
    chart = [{"code": c, "name": a["name"], "type": a["type"]} for c, a in usable.items()]
    schema = {
        "type": "object",
        "properties": {"classifications": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "account": {"type": "string", "enum": sorted(usable)},
                "confidence": {"type": "number"},
                "reason": {"type": "string"},
            },
            "required": ["id", "account", "confidence", "reason"],
            "additionalProperties": False,
        }}},
        "required": ["classifications"],
        "additionalProperties": False,
    }
    client = _client()
    examples = _examples(lg.bank_rows)
    added = 0
    for i in range(0, len(todo), BATCH):
        chunk = todo[i:i + BATCH]
        lines = [{"id": r["id"], "date": str(r["date"]), "description": r["description"],
                  "amount": float(r["amount"]), "bank_category": r["bank_category"]} for r in chunk]
        prompt = (f"Chart of accounts:\n{json.dumps(chart)}\n\n"
                  f"How similar lines were coded before:\n{json.dumps(examples)}\n\n"
                  f"Classify these bank lines (amount < 0 is money out):\n{json.dumps(lines)}")
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=_system(),
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": prompt}],
        )
        if resp.stop_reason == "refusal":
            continue
        text = next((b.text for b in resp.content if b.type == "text"), "")
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            continue
        ids = {r["id"] for r in chunk}
        for c in data.get("classifications", []):
            if c["id"] in ids and c["account"] in usable:
                store[c["id"]] = {"account": c["account"], "confidence": round(float(c["confidence"]), 2),
                                  "reason": f"Claude: {c['reason']}", "model": resp.model, "on": str(date.today())}
                added += 1
    STORE.parent.mkdir(exist_ok=True)
    STORE.write_text("# Claude's classifications of lines no rule matched. Edit freely; delete a line to re-ask.\n"
                     + yaml.safe_dump(store, sort_keys=True, allow_unicode=True))
    return added
