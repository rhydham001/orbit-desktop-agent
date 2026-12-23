# Orbit for Windows

Orbit is a single-user desktop agent for Windows. It combines offline speech recognition, screen text recognition and foreground input. Optional cloud routing interprets unfamiliar commands.

[Architecture](ARCHITECTURE.md) | [Benchmark results](BENCHMARKS.md) | [Challenges and solutions](CHALLENGES_AND_SOLUTIONS.docx)

## Performance at a glance

| Evaluation | Median | P95 | Correct within 1 second |
|---|---:|---:|---:|
| 16 synthesized commands with simulated actions | 621 ms | 745 ms | 16/16 |
| Five synthesized Tab commands with real Windows focus changes | 551 ms | 639 ms | 5/5 |

Timing starts at the end of the recorded utterance. The [benchmark report](BENCHMARKS.md) describes the test conditions and cloud latency. These small tests do not establish a guarantee for live speech.

## Quick start

1. Use Windows 11 x64 with 64-bit Python 3.14 available as `python`. Download the source ZIP from GitHub and extract it, or clone the repository. Windows OCR requires a supported installed language.
2. Double-click **Start.cmd** in the project root. First launch creates a project virtual environment and installs pinned packages from `requirements.txt`. The launcher also downloads the Vosk English model and optional DeskDive driver, verifying each release archive against its pinned SHA-256. Allow internet access for installation. Existing matching installations can start offline.
3. Leave the console open. In the new browser tab, select **Windows direct**, then **Start agent**. After the preview becomes live, select **Voice** and try "Open Notepad". Press **F8** to stop and Ctrl+C in the console to exit.

Use a trusted desktop and a standard Windows account. Orbit binds only to loopback and uses a private launch token. Do not expose the port, share the launch URL or use the dashboard on a shared public machine. Spoken commands may be triggered by other people or media. Use **Write text** for sensitive drafts. Avoid passwords and elevated applications.

## Write text

Select **Write text**, pick a microphone, then click **Voice**. Speak, click **Stop mic**, and edit the draft. You can type, dictate and copy text while desktop control is offline or paused. For multiline content, choose **Copy** and paste into the destination using Ctrl+V.

For direct typing, start the agent with **Windows direct**. In Write text mode, enter a single line of up to 1,450 characters and choose **Review**. Verify the proposed text. Click **Confirm & switch** and focus the destination field within four seconds. Whichever app is focused at the end receives the text. Press F8 to stop.

If the level meter stays flat, stop the mic, select **Microphone Array**, and try again. Check Windows microphone permission for desktop apps and hardware mute. Orbit processes English speech locally with [Vosk](https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip). The included tests/sample.wav contains synthesized test audio.

## Cloud routing

The top button displays the active provider. Orbit restores verified credentials from Windows Credential Manager at startup. Choose **Disable & forget key** to return to local-only mode or change providers. Stopping the agent leaves the provider configured.

For setup, choose **Cloud**, then **OpenRouter** or **TypeSafe Jev**. Paste a key or set OPENROUTER_API_KEY or TYPESAFE_API_KEY before launching. **Test & enable** classifies a sample Calculator request without opening it. Select **Remember on this PC** to enable the provider at startup. Unchecked keys stay in memory until disabled or the server exits.

Only unmatched commands in Command mode go to the selected service. This includes possible background speech. Orbit sends the command transcript and a fixed list of action descriptions. It keeps screenshots, audio, OCR results, window titles and Write text drafts local. Use Write text for private dictation. Try "Make this page bigger" or "Bring up the calculator for me". Exact commands like "Open VS Code" and "Scroll down" bypass cloud routing.

- OpenRouter uses openrouter/free with a structured response. The underlying free provider can change. The request times out after five seconds. Rate limits and latency vary. No paid fallback or second service is used.
- TypeSafe Jev uses a Choice question with a 90% probability threshold and a 1.5 second deadline. OpenRouter does not supply a calibrated probability.
- Both routes select one of 15 predefined actions. They cannot supply shell commands, click, type, confirm requests or plan multiple steps. Invalid, expired and unsupported responses do not execute.

## Voice commands

Choose **Command**, click **Start agent**, and wait until the desktop is live before you enable **Voice**. If you enabled Voice before starting, turn it off and back on to activate commands. With cloud routing off, unrecognized spoken phrases go to the editor. Switch to the target app before speaking.

- Open Notepad, open calculator, read screen
- Scroll up or down, next tab, previous tab, press tab, press escape
- Go back, go forward, zoom in, zoom out
- Point at LABEL, click LABEL, type WORDS, write WORDS
- Confirm action, cancel action, stop listening, stop agent

Spoken typing and clicking need confirmation in the original window. Nearby voices can trigger commands. Avoid sensitive fields and elevated apps. F8 stops desktop control and the mic. Closing the dashboard requests a stop. A ten-second heartbeat timeout also stops the session. Close the console to exit.

## Drivers and timing

Windows direct uses Pillow capture and foreground Windows input. Manual typing does not pause it. Select [DeskDive v0.4.2](https://github.com/lymvista/DeskDive/releases/tag/v0.4.2) before starting if you want physical takeover protection. Resume a paused session in its HUD. See the [DeskDive notices and licenses](licenses/deskdive/) for redistribution terms.

For the lowest latency, choose Windows direct and wait for Listening. Orbit preloads the command speech model, uses 20 ms audio blocks and shorter end-of-speech silence thresholds. Write text retains the original dictation thresholds. Keep a spoken command together because a long pause can split it. Local phrases include "Could you launch the calculator please", "Make this page bigger", "Switch to the next tab" and "Open Visual Studio Code". Only unmatched commands need cloud inference. Windows input validates the current foreground window without waiting for screen capture. DeskDive still serializes actions with observations.

The upper timing panel estimates response time from Vosk's last word timestamp through the backend result, including recognition and cloud wait. It shows the fraction below one second and separate local and cloud P95 values for the latest 100 timed voice results. Estimates can differ from the acoustic end of speech and exclude microphone hardware buffering. The lower panel tracks dispatch after recognition for both typed and spoken requests. Both panels exclude manual countdowns, failed actions, and time spent waiting for confirmation. Launch timings end at process creation, before the app is ready.

## Latency benchmark

The [benchmarks directory](benchmarks/) includes 16 synthetic English clips and archived results. Run benchmark.py to replay them at real-time speed with network and desktop effects disabled. The Windows input test plays five synthesized Tab requests through the recognizer and Windows driver while capture and OCR are active. It measures the time to a focus event in two test fields. Both tests use the last sample above a fixed amplitude threshold as the reference. These are synthetic tests, so compare with the live speech estimates for your room, voice and microphone.

## Troubleshooting

- **Setup stops.** Confirm `python --version`, then run `.\.venv\Scripts\python.exe bootstrap.py --check` and `.\.venv\Scripts\python.exe -m pip check` from the root. Restore missing files and rerun Start.cmd. Only use this project's virtual environment for Orbit.
- **Desktop disconnected.** Close old dashboard tabs and relaunch from Start.cmd. The static HTML file alone cannot connect. A missing dashboard heartbeat stops desktop control after ten seconds.
- **DeskDive unavailable.** Move any damaged deskdive.exe aside and rerun Start.cmd to download v0.4.2, or choose Windows Direct. The driver checks its SHA-256 before launch. A deliberate driver upgrade requires a reviewed digest update in driver.py and a compatibility test.
- **Cloud error.** Exact local commands remain available. Check the selected provider, credentials and quota. Use Disable & forget key to remove the remembered credential.

## Verification

The launcher uses Python 3.14 and the local virtual environment. Run Start.cmd once to prepare the environment and download runtime assets. Run these checks in PowerShell. Install the development packages only when running tests or lint checks. The browser test uses Edge and Playwright. The input test moves the pointer and types in a temporary test window. Leave the desktop idle while it runs.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m tests.jev_ui_test
.\.venv\Scripts\python.exe -m tests.speech_test
.\.venv\Scripts\python.exe -m tests.smoke
.\.venv\Scripts\python.exe -m tests.input_test
# Optional: regenerate clips with .\benchmarks\generate.ps1
.\.venv\Scripts\python.exe benchmark.py
.\.venv\Scripts\python.exe -m tests.input_test --voice
```

The [Windows CI workflow](.github/workflows/windows.yml) checks dependencies, formatting, JavaScript syntax, unit tests and synthesized speech. Browser and foreground-input tests require an interactive Windows session. Keep them separate from unattended CI.
