# laya-freefall-v1

Local experiment for Freefall's English text decider. The data is synthetic and contains no user screen captures, voice samples, or logs. Labels are assigned by construction. The training procedure uses the stock English model, not the floor-routing weights.

## What the numbers measure

- 1,200 training-pool questions. Laya reserves 180 for temperature calibration and uses 1,020 for optimization. Eighty separate validation questions go to the trainer. The trainer evaluates exact answer classes, including the individual risk levels.
- 280 generated test questions with reserved object names, risk-action pairs, and utterance templates. Repeated variations are correlated. The totals describe this sample and do not estimate deployment performance.
- 54 separately authored transfer cases, written after the stock generated benchmark and before the tuned results. These probe shortcuts, negation, competing targets, and mismatches between the task and the immediate action. Neither evaluation split enters training or temperature fitting.
- The application comparison uses the selected candidate for targeting, a 0.5 threshold for yes/no, 0.6 for replanning, and 2.4 out of 4 for high risk. The separate 0.7 row evaluates request completeness at the partial speech threshold. Live speech takes the minimum of two probabilities and can additionally wait for more words.
- High-risk labels cover destructive actions, publication, credentials and spending. The dataset uses 0 and 4 as clear endpoints. It does not teach the meaning of intermediate levels. The report shows both the raw model and a replay through Freefall's default safety gate. Replay treats a confirmation or denial as a catch and never executes an action.
- Yes/no Brier is the mean squared difference between the returned probability and the Boolean label. Risk error uses the expected score. Timing measures one in-process prediction per row with eight CPU threads after six warm-ups, excluding HTTP and model load. The choice calibration warning about 11 or more options in the original English model does not apply to these three-option questions.

## Limitations

The English checkpoint sees text only. Completion cases include accessibility evidence. Replanning cases provide a status in the plan, which Freefall often supplies only as an image in actual sessions. A bare click coordinate does not identify the target. The target tests have descriptive utterances and three choices. Real pointer chains may be ambiguous. Synthetic speech examples test the individual questions separately. No claim about end-to-end desktop success follows from these metrics.

## Reproduce on Bija

Use a fresh run directory by preserving any existing runs/laya-freefall-v1 elsewhere first. The trainer refuses to overwrite a checkpoint. From the Freefall root run the following PowerShell commands.

```powershell
$ff = ".venv/Scripts/python.exe"
$service = "../../silarsis/aiembodied/services/laya"
$py = "$service/.venv/Scripts/python.exe"
$env:LAYA_FLOOR_TRAINING = (Resolve-Path "$service/training").Path
$env:HF_HUB_OFFLINE = "1"
$src = "training/laya-freefall"
$data = "runs/laya-freefall-v1/data"
& $ff "$src/dataset.py" $data
& $ff "$src/challenge.py" $data
& $py "$src/bench.py" english
& $py "$src/train.py"
& $py "$src/bench.py" tuned
& $py "$src/bench.py" english challenge
& $py "$src/bench.py" tuned challenge
& $ff "$src/report.py"
& $ff -m pytest tests/test_freefall_dataset.py tests/test_laya_decider.py
```

The Freefall environment builds the actual System One questions and replays gate assessments. The separate AIEmbodied environment uses Python 3.12, Laya 0.4.31 and CPU PyTorch 2.15.0. The English snapshot must be cached at the path in bench.py. The reference AIEmbodied checkout is 70467c8. The scripts reuse its run_finetune.py readers, in-process scoring adapter, optimizer safeguards, numerical checks, checkpoint verification and JSON writer. The floor-specific generator and aggregate routing metric are replaced here.

Training uses FP32, three epochs, batch size 8 accumulated twice, shuffled choice options, smoothed cross-entropy and a frozen encoder. The trainer caches unpadded frozen features for identical token sequences. Each run saves a full Laya checkpoint in runs/laya-freefall-v1/laya-freefall-v1. The model is local and the scripts do not publish it, change the live server or modify the deployed decider. The paired JSON files contain predictions, per-case timings and gate outcomes for review.

## Recorded result on Bija

[Results and checksums](RESULTS.md) cover the 2026-12-17 run. Keep stock English as the default. The tuned checkpoint corrected no classification errors on either test and added three on the generated test. Its probability estimates improved on the binary questions. Timing varied across separate CPU runs, so the observed latency differences are descriptive.

The 192 optimizer steps completed without skipped steps or bad gradients. Training loss averaged 1.0492, 0.8565 and 0.8368 over three epochs. The trainer reported exact-class validation accuracy of 57.5% before training and 60.0% afterwards. The calibration sample included just 12 choices and 46 ordinal scores, and the score temperature reached the upper bound of 5. Treat confidence estimates cautiously. Laya also warned about varying target options. Its exported questions.json stores only the first set of target options. Always pass the current question and candidates as Freefall and both benchmarks do.

Neither checkpoint recognized any of the 40 high-risk cases across the two test sets at the application threshold. The next experiment should compare a binary confirmation question with the current five-level risk schema using matched safe and irreversible actions. Reserve new action families for evaluation and retain the independent safety rules.
