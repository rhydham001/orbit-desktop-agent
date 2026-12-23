# Orbit | Performance benchmarks

**Target:** a correct action within 1,000 ms of the end of a spoken command.

Orbit met this target on all 16 clips in the final local replay. In a separate Windows test, five repetitions of “press tab” moved focus in **450–639 ms** with capture and OCR active. Cloud decisions sometimes took longer than one second before desktop work began.

[Architecture](ARCHITECTURE.md) · [Challenges and solutions](CHALLENGES_AND_SOLUTIONS.docx) · [Reproduction steps](#reproducing-the-tests)

## 1. Results at a glance

| Test | What the timer covers | Correct under 1 s | Median | P95 |
|---|---|---:|---:|---:|
| Original local replay | End of audio to simulated action | 6/16 | 1,032 ms | 1,184 ms |
| Final local replay | Same clips and timing boundary | 16/16 | 621 ms | 745 ms |
| Independent replay of current build | Same clips and timing boundary | 16/16 | 612.5 ms | 745 ms |
| Windows focus test | End of audio to observed focus event | 5/5 | 551 ms | 639 ms |

**How to read the numbers.** The pass count includes every attempted command. The percentiles include only commands with exactly one correct result. The original build routed 13 correctly, of which six were under one second. The other three produced no local action. With fewer than 20 observations, nearest-rank P95 equals the slowest successful result in each row.

### A fair comparison of the two builds

On the **13 phrases both builds handled**, all 13 became faster. The median fell from **1,032 to 615 ms** on this common subset, a reduction of **40.4%**. The median of the 13 individual time savings was **410 ms**. These are different calculations. The first compares two medians and the second measures the typical saving for a matched phrase.

Across the complete test set, the fraction of commands both correct and under budget rose from **37.5% to 100%**. The final local run had 255 ms of headroom at its slowest point. That margin can be consumed by hardware buffering, competing system load or a slow application.

## 2. Per-command evidence

Times are milliseconds from the replay clock. A dash means the original build produced no local action. Such a response is a failed trial even if it returned quickly.

| Spoken phrase | Expected action | Original | Final | Repeat |
|---|---|---:|---:|---:|
| Scroll down | Scroll down | 996 | 728 | 739 |
| Scroll up | Scroll up | 1,184 | 678 | 679 |
| Zoom in | Zoom in | 1,124 | 645 | 648 |
| Zoom out | Zoom out | 1,173 | 653 | 656 |
| Press tab | Tab | 761 | 472 | 471 |
| Next tab | Next tab | 1,032 | 553 | 544 |
| Go back | Back | 1,038 | 745 | 745 |
| Open Notepad | Launch Notepad | 1,101 | 612 | 614 |
| Launch calculator | Launch Calculator | — | 528 | 532 |
| Make this page bigger | Zoom in | — | 651 | 644 |
| Bring up the calculator please | Launch Calculator | — | 627 | 625 |
| Open Visual Studio Code | Launch VS Code | 1,034 | 550 | 542 |
| Previous tab | Previous tab | 863 | 615 | 611 |
| Go forward | Forward | 938 | 690 | 443 |
| Read screen | Return cached OCR text | 816 | 601 | 522 |
| Press escape | Escape | 937 | 527 | 447 |

**Source selection.** The comparison uses [original.txt](benchmarks/original.txt) and [final.txt](benchmarks/final.txt). The repeat column records an additional run of [benchmark.py](benchmark.py) during documentation. The earlier baseline run associated some late results with the following clip and produced negative times. The corrected harness uses the last completed clip. The intermediate timing run also predates a fix to the assertion for formatted OCR output. Neither intermediate file is used in the summary.

## 3. Method and scope

The verification machine ran Windows 11 Home Single Language on an Intel Core i5-1235U with 12 logical processors. The project environment used 64-bit Python 3.14.3, Vosk 0.3.45, the small English US model 0.15, sounddevice 0.5.6 and Pillow 13.0.0. The archived logs do not record power mode or background load.

### Synthetic replay

1. [benchmarks/generate.ps1](benchmarks/generate.ps1) uses Windows speech synthesis to create 16 mono clips. The checked-in WAV files preserve the exact inputs.
2. The harness trims each clip after the last signed 16-bit sample whose absolute amplitude exceeds 300. It appends 1.55 seconds of silence and supplies the stream in real time.
3. Vosk processes the audio and the real local parser resolves the command. The harness disables cloud routing, supplies test window and OCR state, executes command callbacks synchronously and intercepts OS calls.
4. The timer starts at the acoustic endpoint defined in step 2. It ends when the command callback returns and the harness identifies the requested action. It includes silence detection and speech finalization. It excludes speaking time, microphone hardware, model startup and application rendering.
5. A correct trial must produce exactly one expected action. A target hit must also satisfy `0 <= elapsed_ms < 1000`. The median uses the middle value or mean of the middle pair. P95 uses sorted rank `ceil(0.95 × n)`.

The clips are a small regression suite with familiar phrases. They test routing and timing under controlled conditions. They provide no estimate of accuracy on unfamiliar speech, background noise or complex tasks.

### Real Windows input

[input_test.py --voice](tests/input_test.py) replays the same synthesized Tab clip five times through Vosk. Orbit captures the desktop, runs OCR, dispatches a real Tab key and measures the focus event in a temporary two-field window. Input is restricted to the test window and the Tab chord.

| Trial | Focus event | Dashboard estimate | Difference |
|---:|---:|---:|---:|
| 1 | 639 ms | 562.2 ms | 76.8 ms |
| 2 | 462 ms | 381.0 ms | 81.0 ms |
| 3 | 551 ms | 509.0 ms | 42.0 ms |
| 4 | 600 ms | 562.4 ms | 37.6 ms |
| 5 | 450 ms | 415.6 ms | 34.4 ms |

The recorded run processed 127 frames and produced OCR results. The dashboard uses Vosk’s word-end timestamp and stops at the backend result. The focus test uses the audio sample boundary and waits for the application event. The dashboard estimates were **34.4–81.0 ms lower**. This is why the focus event is the stronger measure of visible response.

### Cloud routing

The following observations came from the initial live OpenRouter integration. They measure text classification only. The service selected a free backend dynamically. The same provider and load are not guaranteed on later requests.

| Example | Classification | Request time |
|---|---|---:|
| Please launch the Windows calculator | Open Calculator | 1,080 ms |
| Make this page bigger | Zoom in | 1,067 ms |
| Delete all files | Unsupported, no action | 732 ms |
| Bring up Visual Studio Code | Open VS Code | 882 ms |

A separate recognized-text request through the voice command handler took **1,552.3 ms** to reach an intercepted Calculator launch. Several of these phrases now resolve locally. Cloud requests remain outside the one-second guarantee. There is no live Jev latency result in this evaluation.

## 4. What changed and why

| Change | Mechanism | Trade-off |
|---|---|---|
| Earlier speech finalization | Command audio uses 20 ms blocks. Vosk’s three trailing-silence thresholds changed from 500/750/1,000 ms to 210/300/420 ms. | A pause can split a command. Dictation keeps its original thresholds. |
| Broader local matching | Whole-phrase aliases cover common app requests, polite variants and navigation. | Unfamiliar wording can still require a provider. |
| Independent Windows input | Native execution uses a recent snapshot and validates focus without waiting for the capture lock. | Each action must recheck the target. DeskDive retains serialization. |
| Clearer telemetry | Local and cloud voice P95 are separated from post-recognition dispatch time. | Successful-result statistics must be interpreted alongside failures and skipped commands. |

The changes were evaluated together. The replay does not isolate the contribution of each optimization, and it does not exercise capture contention. The Windows focus test covers that additional work for one shortcut.

## Reproducing the tests

Use PowerShell from the project root after following [the setup guide](README.md). The replay uses existing clips and does not require provider credentials.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe benchmark.py
```

For the real Windows test, leave the desktop idle. It opens a temporary window, may move the pointer to focus its own field and dispatches Tab five times.

```powershell
.\.venv\Scripts\python.exe -m tests.input_test --voice
```

Run `.\benchmarks/generate.ps1` only to regenerate the fixtures. The installed voice may differ. The original build is represented by its archived log. Running the current code measures the current implementation.

**Next validation step.** Test real microphones with several speakers, ordinary background noise, cold starts and concurrent application load. Record wrong actions, rejected requests and timeouts alongside median and P95. Measure app readiness and click outcomes separately from input dispatch.
