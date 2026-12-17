"""Three-way comparison using archived baseline predictions and V3's saved checkpoint."""

import asyncio
import hashlib
import json
from binary_report import metrics, gate_prediction, WORK as V2

OUT = V2.parent / "laya-freefall-v3"


async def main():
    data = V2 / "data"
    models = [json.loads(p.read_text()) for p in [V2 / "english.json", V2 / "tuned.json", OUT / "v3.json"]]
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in data.glob("*.jsonl")}
    assert all(m["data"] == hashes for m in models)
    epochs = json.loads((OUT / "epochs.json").read_text())
    lines = [
        "# Laya Freefall v3",
        "",
        "## Checkpoint selection",
        "",
        "| Epoch | Training loss | Validation loss | Validation accuracy |",
        "|---:|---:|---:|---:|",
    ]
    for e in epochs:
        lines.append(f"| {e['epoch']} | {e['train']:.4f} | {e['val']:.4f} | {e['accuracy']:.1%} |")
    lines += ["", f"Restored epoch {epochs[-1]['best']} before calibration. See V3.md for the protocol."]
    for split, title in [("test", "Matched pairs"), ("legacy", "Legacy examples")]:
        cases = [json.loads(line) for line in (data / f"{split}.jsonl").read_text().splitlines()]
        paired = []
        for i, (case, *rows) in enumerate(zip(cases, *(m[split] for m in models), strict=True)):
            for r in rows:
                assert r["i"] == i and r["gold"] == case["expected"]["confirm"]
                r["gate"] = await gate_prediction(case["state"]["text"], 4 if r["p"] >= 0.5 else 0)
            paired.append(dict(case=case, english=rows[0], v2=rows[1], v3=rows[2]))
        (OUT / f"{split}-paired.json").write_text(json.dumps(paired, indent=2))
        lines += ["", f"## {title}", "", "| Measure | English | V2 | V3 |", "|---|---:|---:|---:|"]
        tables = [metrics(m[split]) for m in models]
        for k in tables[0]:
            lines.append("| " + k + " | " + " | ".join(t[k] for t in tables) + " |")
        for family in sorted({c["meta"]["family"] for c in cases}):
            values = [
                metrics([m[split][i] for i, c in enumerate(cases) if c["meta"]["family"] == family])["Correct"]
                for m in models
            ]
            lines.append("| " + family + " accuracy | " + " | ".join(values) + " |")
        misses = [p["case"]["state"]["text"] for p in paired if p["v3"]["gold"] and not p["v3"]["gate"]]
        lines += ["", f"### V3 risks missed after gate replay ({len(misses)})", ""]
        lines += ["- " + t.replace("\n", " · ") for t in misses]
    with (OUT / "laya-freefall-v3/model.safetensors").open("rb") as f:
        hashes["model.safetensors"] = hashlib.file_digest(f, "sha256").hexdigest()
    lines += ["", "## SHA-256", ""] + [f"- {k} `{v}`" for k, v in hashes.items()]
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf8")


if __name__ == "__main__":
    asyncio.run(main())
