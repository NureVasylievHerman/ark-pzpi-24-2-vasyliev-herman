"""Optional chat-completions adapter. The model never writes the final text."""
import json
import os

import httpx
from pydantic import BaseModel, ConfigDict

from .schemas import Summary


class Ranking(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    groups: list[list[int]]


def request_order(url, evidence):
    payload = {
        "model": os.getenv("CELL_LLM_MODEL", "local"),
        "temperature": 0,
        "messages": [
            {"role": "system", "content": (
                'Group all stop IDs by identical reason code. Rank groups by total duration. '
                'Return only JSON {"groups":[[1,2],[3]]}. Include every ID exactly once.')},
            {"role": "user", "content": json.dumps(evidence, ensure_ascii=False)},
        ],
    }
    with httpx.Client(timeout=4, trust_env=False) as client:
        response = client.post(url, json=payload)
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
    return Ranking.model_validate_json(content).groups


def summarize(totals, evidence):
    if not totals.remaining:
        return Summary(source="none", text="План виконано.", groups=[])
    if not evidence:
        return Summary(source="none", text="Немає підтверджених причин.", groups=[])

    groups = totals.by_reason
    source = "local"
    url = os.getenv("CELL_LLM_URL")
    if url:
        try:
            proposed = request_order(url, evidence)
            known = {tuple(sorted(g.stop_ids)): g for g in groups}
            keys = [tuple(sorted(ids)) for ids in proposed]
            if len(keys) == len(known) and set(keys) == set(known):
                groups = [known[k] for k in keys]
                source = "llm"
        except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError, KeyError, IndexError):
            pass

    lines = [f"До плану бракує {totals.remaining} операцій. Підтверджені простої:"]
    for g in groups:
        ids = ", ".join(str(i) for i in g.stop_ids)
        lines.append(f"{g.name} — {g.seconds:g} с (зупинки {ids}).")
    return Summary(source=source, text=" ".join(lines), groups=groups)
