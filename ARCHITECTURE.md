# Orbit | Architecture & implementation

**Orbit is a voice-controlled Windows desktop agent.** It listens for English instructions, reads the primary display and executes a bounded set of desktop actions. The design goal is to begin a supported action within one second of the user finishing a command.

The key design decision was to **keep perception running while the user speaks**. A shortcut such as “next tab” needs a current foreground window. A click on “Settings” also needs recent screen text, a unique match and confirmation. Orbit does only the work each command requires.

[Performance results](BENCHMARKS.md) · [Engineering case study](CHALLENGES_AND_SOLUTIONS.docx) · [Setup and controls](README.md)

## System design

```mermaid
flowchart TD
    UI["Browser dashboard"] -->|"Commands and controls"| S["Python session"]
    MIC["Microphone"] --> V["Streaming Vosk"]
    V -->|"Final command"| S
    V -->|"Dictation"| D["Editable local draft"]
    D -->|"Review and confirm"| S
    S --> R{"Local match?"}
    R -->|"Yes"| P["Action checks"]
    R -->|"No, provider enabled"| C["OpenRouter or Jev"]
    C -->|"Validated action ID"| P
    R -->|"No, offline"| N["Draft or guidance"]
    CAP["Continuous screen capture"] --> F["Latest frame and window"]
    F --> OCR["Windows OCR"]
    OCR -->|"Timestamped words and positions"| P
    F -->|"Window and frame age"| P
    P -->|"Approved action"| E["Windows Direct or DeskDive"]
    E --> OS["Windows desktop"]
    OS --> CAP
    S -->|"Status, preview and timings"| UI
```

The browser is the control panel. A local Python process owns desktop access, speech recognition and provider credentials. The browser polls for status and fetches a preview when a new frame is available. The desktop action path can proceed without waiting for the next browser refresh.

## A request from speech to action

Consider **“Could you launch the calculator please?”**

1. **Listen.** The microphone supplies 20 ms audio blocks in command mode. Vosk streams partial words to the dashboard. Only a finalized utterance can trigger a command.
2. **Resolve the intent.** [intents.py](intents.py) removes recognized courtesy phrases and matches the whole request against a local launch pattern. The canonical command is `open calculator`. No network request is needed.
3. **Choose an executable.** [orbit.py](orbit.py) looks up an approved application and requests a launch through `subprocess.Popen`. The transcript never becomes a shell command. Calculator and Notepad use Windows system paths. VS Code and Claude require a recognized installation path.
4. **Record the result.** Orbit records that the launch was requested. The timer ends when the launch call returns. Application readiness requires a separate observation.

Two other requests show why the implementation has multiple paths.

| Request | Data required | Execution decision |
|---|---|---|
| “Make this page bigger” | Local phrase mapping and foreground window | Resolve to zoom in, validate focus and send the Windows shortcut. |
| “Click Settings” | Recent frame, OCR words and their positions | Locate one matching phrase, request confirmation, recompute the target and cancel if it changed. |
| Unfamiliar paraphrase | Command text and a fixed list of actions | Ask the enabled provider for one action ID. Reject unsupported responses or changed context. |

## Concurrency and freshness

[Session in orbit.py](orbit.py) coordinates worker threads. The design favors current state over processing every observation.

| Worker | What it does | How it handles delays |
|---|---|---|
| Screen capture | Captures a JPEG, foreground metadata and a monotonic timestamp. | Replaces the latest frame. A slow reader skips superseded frames. |
| OCR | Decodes the latest available frame and extracts text with normalized word centers. | Publishes results with their source timestamp and window. A newer frame can arrive during recognition. |
| Audio | Streams microphone samples to the local English model. | Preloads the command model and uses shorter silence thresholds. Dictation retains the original speech settings. |
| Command execution | Resolves one instruction, applies checks and dispatches it. | A nonblocking lock rejects overlapping requests with a busy message. Commands are never queued for later replay. |
| Watchdog | Checks F8 and the dashboard heartbeat. | Stops the session after ten seconds without a heartbeat or when F8 is detected. |

**The driver determines where locking is necessary.** Windows Direct can read a frame snapshot and recheck foreground state without acquiring the capture lock. DeskDive serializes observation and action requests over one MCP connection. This preserves the relationship between its observation and the action envelope.

### What makes a target usable?

- A desktop input action requires a frame no older than **1 second** and a matching foreground window handle.
- Pointing and clicking require OCR no older than **1.5 seconds** from the same window. [vision.py](vision.py) matches consecutive words on one line and targets the center of the first matched word. Zero or multiple matches fail safely.
- “Read screen” can use an OCR excerpt up to **3 seconds** old. It displays cached text and sends no desktop input.
- A cloud decision is discarded if the session stops, a pause invalidates the observation, the provider configuration changes or the foreground window differs when the decision returns.

These checks reduce stale actions. A window handle cannot prove that the same text field or button is still active.

## Local and cloud routing

The local parser handles established shortcuts, app aliases, visible labels, literal typing and control commands. It preserves the payload of typing requests. With routing disabled, unmatched speech becomes an editable draft and unmatched typed commands receive guidance.

| Route | Decision mechanism | Boundary |
|---|---|---|
| Local | Whole-phrase rules and approved app paths | Handles supported commands without network latency. |
| [OpenRouter](openrouter.py) | `openrouter/free` selects a free model. Orbit requests a structured JSON intent. | Five-second deadline. Only a recognized action ID from a completed response is accepted. |
| [TypeSafe Jev](jev.py) | `jev-latest` answers a Choice question over fixed criteria. | 1.5-second deadline. The selected probability must reach 90% and the distribution must pass validation. |

Only one cloud provider is used per request. Both providers select from **15 actions** plus a rejection option. The model cannot provide executable code, arbitrary keystrokes, click coordinates, typed text or confirmation. A valid label can still represent a mistaken interpretation. The current implementation handles one action at a time and has no general multi-step planner.

## Interaction, safety and privacy

**Command and Write text are separate modes.** The editor and microphone remain available for drafting even when screen capture is off or DeskDive has paused. A pause clears pending actions and disarms voice execution.

- **Spoken click or type.** Orbit gives the user 15 seconds to confirm. It checks the original window and proposed action again.
- **Reviewed text.** The user reviews the exact draft and confirms within a 30-second window. A four-second countdown allows a switch to the destination field. The focused app receives the text. F8 cancels pending work but cannot undo input already sent.
- **Local service.** The HTTP server binds to IPv4 loopback on a dynamic port. POST requests require the expected Host, Origin and a per-launch token. Keep the launcher URL private.
- **Data handling.** Raw audio, preview images, OCR and Write text drafts stay local. With cloud routing enabled, unmatched command text goes to the selected service and may include nearby speech. Remembered keys use Windows Credential Manager. The browser receives configuration status without the stored secret.

## Implementation map

| Entry point | Responsibility |
|---|---|
| [Start.cmd](Start.cmd), [bootstrap.py](bootstrap.py), [orbit.py](orbit.py) | Launch, HTTP service, session lifecycle, routing, confirmation and timing |
| [voice.py](voice.py), [intents.py](intents.py) | Streaming English recognition and local phrase resolution |
| [native.py](native.py), [driver.py](driver.py), [vision.py](vision.py) | Windows capture and input, DeskDive MCP adapter and OCR grounding |
| [openrouter.py](openrouter.py), [jev.py](jev.py), [jev_credentials.py](jev_credentials.py) | Provider requests, decision validation and Windows credential storage |
| [index.html](index.html), [app.js](app.js), [styles.css](styles.css) | Dashboard, command editor, microphone controls and latency display |
| [benchmark.py](benchmark.py), [input_test.py](tests/input_test.py) | Timed speech replay and observed focus changes in a real test window |

## Interview demonstration

Start Orbit with **Windows Direct**, enable Voice once the desktop is live and use a harmless test window. Say “switch to the next tab” and show the local timing. Then select **Write text**, dictate a short sentence and edit it before copying. Finish with **F8**. For a repeatable demonstration, run the [benchmark procedure](BENCHMARKS.md#reproducing-the-tests).

The next engineering priority is a broader microphone study across speakers, accents, noise levels and devices. A second priority is explicit post-action verification for app launches and clicks. These measurements would establish how often the requested outcome is visible within one second.
