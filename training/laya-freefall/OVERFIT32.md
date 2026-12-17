# Laya 32-example memorization check

The same 16 matched pairs from the V2 training split were used for training and evaluation. Each of the four families contributed four routine and four consequential actions. All three runs began with identical probabilities. The extended frozen run reproduced the first 30 updates exactly.

| Encoder | First 32/32 | Final update | Loss | Freefall correct |
|---|---:|---:|---:|---:|
| Frozen | — | 30 | 0.693929 | 16/32 |
| Frozen, extended | 93 | 93 | 0.095955 | 32/32 |
| Unfrozen | 5 | 7 | 0.051233 | 32/32 |

The test measures memorization only. Each update covers all 32 rows, accumulated in groups of four. AdamW uses a constant 5e-5 for the head and 1e-5 for the trainable encoder, no weight decay, clipping at 1, and no dropout or label smoothing. Stop at perfect accuracy with loss below 0.1 or the update cap (30 or 150). The frozen run caches encoder output by fixed batch index. Step zero is before any updates.

Independent control-name labels matched all 32 expected Booleans and the no/yes training targets. All 32 sequences were unique. Laya predict used identical token IDs, markers and question types without truncation. Captured replies passed through Freefall's Laya adapter with a mocked HTTP transport that checked the request payload. No network or desktop actions were needed. This verifies the binary predicate path, not deployment or the ordinal risk prompt.

An initial 0.005 raw probability tolerance across serialization failed for the unfrozen model. Rerunning the training forward pass on the saved FP16 checkpoint isolated the difference. Serialization shifted one probability by 0.01305. The maximum same-checkpoint path difference across all three runs was 0.00000167. Temperature-adjusted yes probabilities matched replies to four decimal places. No decision changed. Laya's warning for 11+ choice calibration does not apply to binary questions.

Reproduce using the environments described in V2.md, with the V2 training data present. From the repository root run the following in PowerShell. Outputs in runs/overfit32 are replaced on rerun.

~~~powershell
$d = "training/laya-freefall"
$py = "../../silarsis/aiembodied/services/laya/.venv/Scripts/python.exe"
$env:HF_HUB_OFFLINE = "1"
foreach ($mode in "frozen","unfrozen","frozen_long") {
    & $py "$d/overfit.py" $mode
    & $py "$d/overfit_audit.py" $mode
    .venv/Scripts/python.exe "$d/overfit_replay.py" $mode
}
~~~
