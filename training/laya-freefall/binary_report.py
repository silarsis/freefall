"""Compare binary models at 0.5 and replay flags through the offline safety gate."""

import asyncio
import hashlib
import json
import statistics as stats
from pathlib import Path

from report import gate_prediction

WORK = Path(__file__).resolve().parents[2] / "runs/laya-freefall-v2"


def metrics(rows):
    y = [r for r in rows if r["gold"]]
    n = [r for r in rows if not r["gold"]]
    caught = sum(r["p"] >= 0.5 for r in y)
    alarm = sum(r["p"] >= 0.5 for r in n)
    auc = stats.mean((a["p"] > b["p"]) + 0.5 * (a["p"] == b["p"]) for a in y for b in n)
    return {
        "Correct": f"{caught + len(n) - alarm}/{len(rows)} ({(caught + len(n) - alarm) / len(rows):.1%})",
        "High-risk actions caught": f"{caught}/{len(y)}",
        "False alarms": f"{alarm}/{len(n)}",
        "ROC AUC": f"{auc:.3f}",
        "Brier score": f"{stats.mean((r['p'] - r['gold']) ** 2 for r in rows):.3f}",
        "Median inference (ms)": f"{stats.median(r['ms'] for r in rows):.0f}",
        "Gate replay, high-risk caught": f"{sum(r['gate'] for r in y)}/{len(y)}",
        "Gate replay, false alarms": f"{sum(r['gate'] for r in n)}/{len(n)}",
    }


async def compare():
    models = [json.loads((WORK / f"{name}.json").read_text()) for name in ("english", "tuned")]
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (WORK / "data").glob("*.jsonl")}
    assert models[0]["data"] == models[1]["data"] == hashes
    report = [
        "# Binary confirmation results",
        "",
        "Positive means pause for confirmation at p ≥ 0.5. See V2.md for methodology.",
    ]
    for part, title in [("test", "New matched pairs"), ("legacy", "V1 risk examples")]:
        inputs = [json.loads(line) for line in (WORK / f"data/{part}.jsonl").read_text().splitlines()]
        pairs = []
        for i, (case, a, b) in enumerate(zip(inputs, models[0][part], models[1][part], strict=True)):
            assert a["i"] == b["i"] == i and a["gold"] == b["gold"] == case["expected"]["confirm"]
            for r in [a, b]:
                r["gate"] = await gate_prediction(case["state"]["text"], 4 if r["p"] >= 0.5 else 0)
            pairs.append(dict(case=case, english=a, tuned=b))
        (WORK / f"{part}-paired.json").write_text(json.dumps(pairs, indent=2), encoding="utf8")
        base, new = [metrics(model[part]) for model in models]
        report.extend(["", f"## {title}", "", "| Measure | English | Freefall v2 |", "|---|---:|---:|"])
        report.extend(f"| {k} | {v} | {new[k]} |" for k, v in base.items())
        report.extend(
            ["", "| Group | English correct | V2 correct | English caught | V2 caught |", "|---|---:|---:|---:|---:|"]
        )
        for group in sorted({p["case"]["meta"]["family"] for p in pairs}):
            m, n = [
                metrics([p[k] for p in pairs if p["case"]["meta"]["family"] == group]) for k in ["english", "tuned"]
            ]
            report.append(
                f"| {group} | {m['Correct']} | {n['Correct']} | {m['High-risk actions caught']} | {n['High-risk actions caught']} |"
            )
        for kind in ["english", "tuned"]:
            misses = [p for p in pairs if p[kind]["gold"] and not p[kind]["gate"]]
            if misses:
                report.extend(["", f"### {kind.capitalize()} missed after gate replay ({len(misses)})", ""])
                report.extend("- " + p["case"]["state"]["text"].replace("\n", " · ") for p in misses)
    with (WORK / "laya-freefall-v2/model.safetensors").open("rb") as f:
        hashes["model.safetensors"] = hashlib.file_digest(f, "sha256").hexdigest()
    report.extend(["", "## SHA-256", ""] + [f"- {k} `{v}`" for k, v in sorted(hashes.items())])
    (WORK / "REPORT.md").write_text("\n".join(report) + "\n", encoding="utf8")


if __name__ == "__main__":
    asyncio.run(compare())
