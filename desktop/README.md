# Keybow Codex Desktop

Keybow Codex is a Windows desktop app for the original 12-key Keybow on a Pi
Zero WH. It includes a virtual keypad, an offline simulator, and a connection to
the local Codex CLI.

## V2 Workspace (W8)

Workspace now saves local projects, conversations, drafts, messages and turn
outcomes. It keeps the spring Aero theme from W1.5. Use **Chats** to collapse or
reopen the sidebar; use **Open Debug Mode** for the original diagnostics, pairing,
simulator scenarios and foreground approval cards. Debug retains its dark UI.

1. Choose **Add project…**, then select an existing local folder. Project paths
   are canonicalised so directory aliases do not create duplicate projects.
2. Choose **Real Codex (local)** or **Simulator (offline)** in the sidebar,
   then **New chat** and a title. A chat's project and backend stay fixed;
   create another chat to use a different folder or backend.
3. Select **Slot 01–04 → Assign**. An occupied slot requires confirmation before
   replacement. Creating more saved chats never reshuffles the four slots.
4. Read the scrolling conversation above and type in the composer at the bottom.
   **Send** is inside the composer, alongside **Stop** and the **Read-only** /
   **Workspace write** radio buttons. Select a policy and choose **Send**. New chats, startup and chat selection
   default to **Read-only**. **Workspace write** is an explicit choice that can
   allow in-project edits without a separate review. **Stop turn** interrupts
   the task captured when you press it. Up to four assigned chats can now run
   concurrently; selecting another slot never interrupts an existing task.
5. For approvals, select the relevant chat and choose **Review selected
   request…**. Read its exact command/diff, directory and reason in the separate
   review window. Bring that window to the foreground to enable its allowed
   choices. There is no default Enter-to-approve action. Closing/Escape keeps
   the request pending; lock and expiry still decline it. Debug retains its
   original review UI and mappings as a separate mode.

### Rich chat and context (W8)

Assistant responses render streaming Markdown, including fenced code blocks, in
both saved history and the current turn. Selection and scrolling remain above
the bottom composer. Raw HTML, remote/local Markdown resources and link opening
are disabled; code is selectable text and never runs from the conversation.

Choose **Context…** in Workspace or Quick Command for an idle chat:

1. **Add file…** previews a UTF-8 text/code file or PNG/JPEG. **Capture screen…**
   captures the monitor under the pointer after hiding the composer windows.
   Check the entire preview for private information. Capturing is an explicit
   click, never a background activity; an unavailable screen can be attached as
   an image file instead.
2. Choose **Attach this preview** to save those exact bytes to this chat's draft.
   Previewing alone does not attach anything. Remove unwanted draft attachments
   here. Later edits to the source file do not change the saved snapshot.
3. Review the composer, attachment count and sandbox policy, then press **Send**.
   Attachment changes invalidate an already pressed Send. Quick Command uses its
   captured chat; switching chats never retargets a send or an open Context edit.
   Debug refuses to submit a draft containing attachments because it lacks this
   preview flow. Successful submission clears the captured draft attachments;
   immediate start refusal leaves them available for retry.

Limits are four attachments and 768,000 payload bytes per draft, with 256,000
bytes per UTF-8 text file and 512,000 per converted image. Binary files, unsupported
images and duplicate payloads are rejected. Image input must be under 8 MB and
16 million pixels; previews convert to at most 1600×1200 (PNG or JPEG). The
converted snapshot is exactly what is saved and sent. Codex receives text inputs
and embedded image data only after explicit Send; the simulator records context
locally but does not interpret it. Actual image understanding depends on the
configured Codex model/account and still needs live acceptance.

The **Prompt library** tab saves up to 50 local reusable prompts (80-character
titles, 10,000-character bodies). **Insert into draft** appends editable text;
it never sends, changes policy or approves anything. Templates are shared across
local chats and remain when a chat is deleted. Delete templates individually.

**Activity & diff…** opens a read-only view pinned to the chosen chat. Select a
turn to inspect reported command/file activity, output details, highlighted diff
and its sent attachment snapshots. Live status updates stay with their turn.
This is backend-reported information, not an independent filesystem audit or an
Apply/Approve action; approval review remains in its separate foreground window.
Activity retains up to 50 items, 4,000 detail characters per item and 200,000 diff
characters, with truncation marked. Old turns remain available after restart.

Attachments (including screenshots), templates and activity are stored locally
in the Workspace SQLite database. Its schema upgrades from v1 to v2 while keeping
existing chats, slots, drafts and history. Treat the database as private chat data.
Deleting a chat removes its attachment snapshots and turn details. Markdown
exports include attachment names/digests and reported activity/diffs, not raw file
or image payloads. There is no automatic execution queue; every turn requires
explicit Send. W8 adds software controls only: no spare key assignments, Pi image
change or change to Debug's original mappings.

### Fixed physical keys (Workspace)

| Physical key | Action |
| --- | --- |
| 9 / 10 / 11 / 6 | Conversation slots 01 / 02 / 03 / 04 |
| 7 | Approve once, only after visible foreground review and fresh key-down |
| 8 | Decline, with the same review safeguards |
| 3 | Stop the captured selected task |
| 0 | Ask: open Quick Command for the selected idle chat |
| 1 | Hold Speak to record locally on the PC; release to transcribe into the draft |
| 2 | Hold Music for Spotify; release to return to AI controls |
| 4 / 5 | Unassigned primary spares; no action |

A single slot press selects without raising the app. A double press within
320 ms opens the conversation; a 700 ms hold opens assignment UI. An empty
slot opens chat selection/creation in software, never silently creates a chat.
An empty selected slot cannot Stop/Ask/approve the previous chat. Assignment
still requires an explicit click and confirmation for an occupied slot.

**Ask opens Quick Command.** Speak uses the opt-in local voice flow below. Debug keeps its
original mapping, seven Spotify controls and legacy LED effects.

### Quick Command and the tray

Press **Ctrl+Alt+Space** anywhere on Windows, hold no modifier on the Pi and press
**Ask (0)**, choose **Quick Command** from the tray, or use the Workspace button.
The compact window opens on the monitor under the pointer without raising the
full Workspace. It works with no Pi and while other chats run. Select an idle
assigned chat first; a busy, empty, archived or read-only-history target explains
why it cannot open. It never steals focus from a visible approval review.

The header names the captured slot, chat, folder and backend. Type your request:
**Enter** sends, **Shift+Enter** adds a line, and **Escape** keeps the draft and
hides. The Quick Command and full Workspace share the same saved per-chat draft.
Selection, reassignment, lock, view/run/process changes and reopening invalidate
old Send presses; text is never moved to a different chat. Save failures leave
the text available to copy and disable Send rather than clearing it.

Every opening starts **Read-only**. Choose **Workspace write** explicitly in that
window to permit in-project edits under the existing sandbox rules. Send uses
the same four-slot service, thread resume, conflict checks and approval policy
as Workspace; it never sends an approval decision or creates a new chat.

Use **Quick Command settings…** in the tray or Debug's Settings menu to disable
the global shortcut or choose Ctrl+Alt+Space, Ctrl+Shift+Space, Ctrl+Alt+K or
Ctrl+Alt+Q. A conflicting replacement keeps the previous working registration;
the settings window reports the error. Preferences persist in the existing
Workspace SQLite preferences table. Non-Windows source previews support the
window and drafts; the system-wide shortcut is Windows-only.

By default, sending hides the window and attempts to restore the previous
foreground window. Disable **Hide after sending** to keep a sent/read-only
confirmation visible; reopen Quick Command for another request when the chat is
idle. Escape also attempts focus restoration. If you have already switched to
another window, Keybow leaves it alone. If Windows denies activation/restoration,
Keybow reports it; click the desired window manually. No keyboard injection or
foreground-lock bypass is used. Native focus behavior across applications still
needs manual Windows acceptance.

The tray shows Pi connection, task and review counts, plus Workspace, Quick
Command, shortcut settings, Debug and Quit. Background completion, error and
review notifications contain only slot/status information and are deduplicated;
they never start a task or approve a request. Quit keeps the existing active-task
confirmation. Lock hides Quick Command/settings, preserves drafts and applies
the existing decline policy to all real pending reviews.

W6 changes only the desktop; no additional Pi firmware, OS or pairing update is
needed for Ask or the global shortcut. The W5 LED capability requirements below
still apply.

### Push-to-talk (W7)

1. Open **Voice settings…** from Workspace, the tray, Debug Settings or Quick
   Command's **Voice…** button. Read the privacy note and enable **Local Windows
   dictation**. It is off by default; this setting does not grant Windows
   microphone permission or record anything.
2. Select an idle assigned chat. Hold physical **Speak (1)**, or open Quick
   Command and hold its **Hold Speak** button with no Pi connected. Wait until
   **Recording locally** appears before talking. Initial local-engine loading
   can take several seconds; a short tap never starts capture.
3. Release Speak. The microphone closes before recognition processes the bounded
   in-memory audio. The status changes to **Microphone off · transcribing**.
   Existing typed text is preserved; recognized text is appended to the same
   captured chat's draft. An empty result leaves the draft unchanged.
4. Edit the transcript, review the read-only/write policy and explicitly choose
   **Send**. Dictation never sends a turn, approves a request or enables write
   access. Send is blocked while voice preparation/capture/transcription is active.

Windows needs a working default input device, permission for desktop microphone
access and an installed speech-recognition language/engine. Choose the device in
Windows Sound settings and check microphone privacy settings. The helper prefers
an installed recognizer matching the Windows UI/system culture, otherwise the
first installed engine; its language appears while recording. Missing engines,
unsupported input formats or denied/unavailable microphones report a clear error;
typed input remains available. Recognition quality and physical microphone
behavior still require acceptance on your Windows PC.

**Privacy and cancellation:** Keybow uses Windows WinMM capture and an in-process
System.Speech recognizer, not a hosted transcription API. No API key, model
download or additional Python runtime dependency is required. Audio stays only
in the short-lived helper's memory: at most 30 seconds of 16 kHz mono PCM.
Keybow does not upload audio, save audio files or include transcripts in logs or
approval audit. The resulting draft/transcript is saved in local chat history
like typed text; it reaches Codex only after your explicit Send.

**Cancel voice**, Escape/closing Quick Command, Music, lock, chat/view/process
changes and target loss stop capture and discard unfinished results. Pi-origin
recording/transcription is also cancelled on disconnect/reconnect/backlog; a
software hold works without Pi. Lost holds time out after 30 seconds and local
transcription is bounded separately. Held snapshot keys and old results cannot
start a microphone or write into another/new capture. Losing focus during a
software hold cancels it. A draft save failure stops voice on Escape and keeps
unsaved text visible for copying, with Send disabled.

The packaged helper is started with a fixed non-interactive Windows PowerShell
command; no spoken text becomes a shell command. Installer CI compiles it and
checks native audio structure sizes without opening a microphone. Automated tests
use fake capture/transcription and bounded helper subprocesses; they are not a
claim of live microphone acceptance. Debug's legacy mapping and the Pi image
are unchanged by W7.

### Hold Music for Spotify

| Key while Music (2) is held | Spotify action |
| --- | --- |
| 9 / 10 / 11 | Previous / Play-pause / Next |
| 6 / 4 | Volume down / Volume up |
| 5 | Mute/unmute |
| 0 | Open Spotify |
| 1 / 3 / 7 / 8 | Inert; no dictation, Stop or approval |

A fresh Music down immediately reserves the hold, disarms review and cancels
pending AI gestures. Only keys freshly pressed during that hold can send media
commands. Commands have a short 90 ms guard window; releasing Music first cancels
them. No held-key repeat or command queue is introduced; the existing Spotify
worker accepts at most one command in flight. It controls Spotify sessions only,
never another player. Busy/unavailable/error messages appear in Workspace.

Release restores the current live AI states, not an old saved LED frame. A key
held across either boundary must be released and pressed again. Disconnect,
lock, mode/chat/process changes and event backlog reset the modifier. A 30-second
lost-release timeout ends the media hold and blocks still-held keys until release.
Music works with concurrent tasks and with Workspace hidden in the tray.

### Independent slot LEDs

| Slot state | LED |
| --- | --- |
| Empty | Off |
| Idle / read result | Dim neutral |
| Working | Blue breathing |
| Needs review | Amber flashing |
| Completed, unread | Green |
| Error/interrupted, unread | Red |

Selection adds brightness without changing the status colour. Workspace also
shows status text and matching coloured slot borders. **Mark result read** returns
a result to idle; acknowledgement persists across restart without rewriting the
saved turn. Selection alone does not mark it read. No queue state is advertised.

During Music, the modifier and its seven controls are green and all other keys
are off. Other tasks keep updating internally. Global cues and key ripples never
mask independent slot states. Review keys light only for an armed foreground
review, not merely because some chat is waiting.

Use **Enable Pi link** in Workspace (or Debug) after pairing; both use the same
listener. The active window mode owns the physical mapping. Returning to a mode,
selecting a chat, reconnecting, Windows lock or a new process/turn disarms prior
review/gesture state. Duplicate, stale and wrong-generation events cannot replay
a decision. Approve/Decline chords are discarded. Hardware never grants session
approval; that remains an explicit review-window option only when advertised.

### Bridge compatibility: keep the working image

The existing Pi bridge only attaches review tokens to legacy keys 0–2. W4 cannot
safely approve with 7/8 through that code. Existing images continue to support
Workspace navigation, Ask/Stop and all legacy Debug controls; use on-screen
Workspace review buttons for approvals. The footer explains when fixed hardware
approval is unavailable. No reflash, Wi-Fi/pairing change or OS update is needed.

The optional updated `pi/bridge.py` advertises `approval_keys_v2` in its
authenticated snapshot. Together with `keybow_net/effects.py`, it accepts a bounded
`approval_keys` state extension: `[0,1,2]` for Debug or `[7,8]` for Workspace.
Fresh device-side timestamps and release-before-arm checks then apply to the
correct keys; review LEDs follow that mapping. Old desktops ignore the extra
capability and retain legacy behavior. New desktops never assume capability
from a missing snapshot and never arm fixed keys on an old bridge. See the
[optional bridge update guide](../docs/keybow-pairing.md#w4-optional-fixed-approval-key-bridge-update).
This commit does not replace the owner's working image. Live hardware acceptance
and actual key orientation remain separate from CI.

W5 additionally negotiates `workspace_leds_v2`. The optional `workspace` state
contains exactly four bounded slot statuses, a selected slot, and Music/review
flags; it contains no chat IDs, prompts or paths. The updated bridge renders the
animations locally. A W4-only/old bridge keeps its legacy display while all W5
Music routing still works; the footer reports when the LED update is needed.
Returning to Debug or disconnecting clears the Workspace display. The custom
Pi OS branch receives the same runtime update while retaining its GPIO/Wi-Fi
and startup diagnostic fixes. Keep private Wi-Fi/pairing files when testing a
new FAT32 build; those files are never included in build artifacts.

### Parallel work and project conflicts

Each active saved chat has its own session and bounded local Codex subprocess;
there is still one Pi listener, tray, Spotify worker and approval authority. Slot
buttons show each chat's actual status. The header shows active-turn and review
counts. A fifth saved chat may exist, but a fifth execution is rejected. To run an
inactive chat, finish/stop an assigned chat and explicitly reassign its slot.

Read-only tasks can share a project. If either task uses **Workspace write**,
overlapping canonical directories or the same Git working tree are blocked in
both directions. Subfolders inside one Git repository count as the same tree.
Symlink/case aliases do not create isolation. Distinct existing Git worktrees with
verified separate roots and Git directories are allowed, as are independent
repositories. Keybow never creates worktrees or changes branches automatically.
If Git metadata cannot be verified, execution is refused with an explanation.
A real interrupted task keeps its conflict reservation until the server reports
completion and pending control replies have settled; Stop acknowledgement alone
is insufficient. A duplicate durable Codex thread cannot execute in two chats.

Output, errors, drafts and history snapshots belong to their originating runtime,
not the current selection. Stop captures a runtime/run/process/turn target when
pressed; switching chats before release cannot redirect it. Send is discarded if
the chat or draft changes between press and release. Simulator timers also keep
their original runtime. An unsaved legacy Debug turn must finish or stop before
saved-chat work; it cannot bypass the four-slot limit.

Multiple chats may wait for review simultaneously. Select the relevant slot,
then open its Workspace review window and inspect the foreground card. Only that rendered,
unlocked chat can arm Workspace review keys (with a capable bridge), or the
original keys when reviewing in Debug. Session-specific tokens prevent
identical RPC IDs from different processes from matching. Selection clears the
old presentation, drains queued physical actions and requires fresh released keys.
All background real approvals retain the two-minute timeout and Windows-lock
policy. Approval audit records now include session identity, with existing rows
preserved. Quit checks **all** runtimes, even when the selected chat is idle, and
confirms before stopping active work. History write errors block new turns while
still allowing selection of loaded running chats to stop or review them.

While reading earlier messages, new output preserves your scroll position. If
you are already at the bottom, the view follows incoming text. Selecting a
different conversation opens its latest messages.

The sidebar searches titles, drafts, project paths and saved message content.
**Pin**, **Archive/Restore**, **Export Markdown…**, and **Delete chat…** operate
on the selected conversation. Archiving clears that chat's slot assignments
after confirmation. Deleting removes local messages and drafts; it does not
delete upstream Codex data or promise secure erasure of disk backups.

History lives in `%USERPROFILE%\.keybow2040\workspace.sqlite3`, separate from
pairing keys and approval audit data. It includes prompts and assistant text,
which can contain project information. Diagnostic logs, approval RPCs and pairing
secrets are not imported into history. Treat this local file and exports as
private. Versioned schema creation and updates use SQLite transactions.

Drafts and the selected conversation/slot restore on restart, with no automatic
request submission. Interrupted runs are labelled as interrupted; old approval
requests are stale and never replayed. A genuine saved Codex thread is reopened
with **thread/resume** when you explicitly send a follow-up. The app verifies its
identity, project and idle status, then starts the new turn with the selected
sandbox policy. It never replaces a failed resume with a fresh thread. A missing
thread, unsupported method, non-idle thread or mismatched response leaves history
read-only and offers the software **New chat** action. History with no saved
Codex thread also remains read-only. A missing project folder blocks execution
while preserving the transcript. If history cannot be opened or written, the app
shows the error and blocks new saved-chat turns; preserve the database for
recovery rather than deleting it or overwriting it with an older app.

Debug retains keys 0–4 for Codex and 5–11 for Spotify, including background
Spotify while Debug owns the mapping. Workspace now uses the fixed mapping above.
Switching views shares the same services and disarms prior input. The tray offers
**Open Workspace**, **Debug Mode**, and **Quit**; Quit confirms all active work.

### Codex resume protocol verification

W2 checked the installed `codex-cli 0.172.0-alpha.2` using:

```bash
codex app-server generate-json-schema --out /tmp/keybow-codex-schema
```

`v2/ThreadResumeParams.json` requires `threadId` and permits `cwd`,
`approvalPolicy` and `sandbox` overrides. The tested request uses these four
fields, with `approvalPolicy: on-request`. `ThreadResumeResponse` exposes `thread`
and `cwd`; its `ThreadStatus` includes `idle`, `active`, `notLoaded` and
`systemError`. This adapter requires an idle resumed thread and matching IDs/cwd.
No model task or account sign-in was used to inspect the schema. Backend tests
cover error/mismatched/malformed responses; the fake App Server exercises resume
through the actual subprocess/JSONL transport. Installed CLI versions vary:
unsupported restoration fails visibly instead of silently changing threads.

## Spotify controls

The spare keys control the **Spotify desktop app on Windows** through both the
virtual keypad and the paired Pi. Keep the Keybow desktop running; physical
Spotify keys also work when its window is in the background or hidden to the tray.

| Key | Action |
| --- | --- |
| 5 | Previous track |
| 6 | Play / pause |
| 7 | Next track |
| 8 | Spotify volume down 5 percentage points |
| 9 | Spotify volume up 5 percentage points |
| 10 | Mute / unmute Spotify |
| 11 | Open Spotify |

Install and sign in to Spotify, then play a track once to make its Windows media
session available. No Spotify developer account, Web API token, or Premium API
integration is needed. These keys send live Spotify controls in **both Simulator
and Real Codex modes**. Keys 0–4 keep their existing Codex actions.

Playback selects Spotify's desktop media session instead of sending global media
keys. Volume and mute change Spotify's Windows mixer sessions on the default
output device; other apps and the master volume are unaffected. They control local
playback on this PC, not a remote Spotify Connect device or the browser player.
If volume is zero or muted in Spotify itself, raise its in-app slider as well.

Commands run on a background worker. The Spotify panel reports missing sessions,
rejected commands, or timeouts. Wait for a command to finish before pressing again;
additional presses while it is busy are ignored. Repeated held-key events and stale
Pi events do not repeat actions. Windows lock blocks new Spotify actions. These
controls are unavailable on Linux/macOS, where Codex simulation remains usable.

## Install on Windows

1. In [Windows desktop installer runs](https://github.com/CDragu/keybow2040/actions/workflows/windows-installer.yml), choose a successful run for the branch or revision you want. Download and unzip **Keybow-Codex-Windows-x64-unsigned**.
2. Run `KeybowCodex-0.4.0-x64-Setup.exe`. The installer works per user and bundles Python and Qt. Select **Open Keybow Codex when I sign in to Windows** if you want the Start menu app to launch at sign-in. You can change this option by running the installer again.
3. To use real Codex, install the [Codex CLI](https://github.com/openai/codex/releases) for your Windows architecture. For a standalone binary, extract it to a permanent folder and select the executable under **Settings → Choose Codex CLI**. Launch **Settings → Sign in to Codex** and finish sign-in in your browser. The CLI opens its own sign-in window. If you already signed in to the CLI, go directly to **Real Codex (local)**.
4. For physical keys, use **Settings → Set up Pi pairing**. Follow [Pi pairing and Windows Firewall setup](../docs/keybow-pairing.md). The physical listener starts when you click **Enable physical Pi link**.

The CI installer is unsigned. Windows may show an Unknown Publisher or SmartScreen
prompt. Verify the GitHub Actions run and compare the SHA-256 of the downloaded
installer with its accompanying `.sha256` file before running it. The checksum
checks the file against that run. A signed distribution requires a publisher
certificate and an Authenticode signing step.

## Run a supervised turn

1. Choose **Real Codex (local)** and select a project folder you own.
2. Leave **Read-only (recommended)** selected and ask “Explain what this project does without changing files.”
3. When a review appears, read the working directory, reason, and command, diff, or network destination. Press key **0** to approve once, **1** when session approval is explicitly offered, or **2** to decline. The same choices are available on screen.
4. Use key **3** or **Stop turn** to interrupt. Use key **4** or **Acknowledge and reset** after the result. Follow-up prompts in the same folder reuse the thread while the app is running.

Use **Workspace write** to allow Codex to write inside the chosen project under
its sandbox. This mode can make in-sandbox edits without a separate prompt.
Standalone permissions and MCP elicitation requests are rejected by the desktop.

The physical review keys arm after the foreground card renders and the paired Pi
reports its held keys. A disconnect or backgrounded window disarms the keypad.
Reconnecting or returning to the window requires a fresh key-down. Windows lock
declines the real pending request and blocks approvals until unlock. A real
displayed request expires after two minutes. The desktop audit records time,
request identity and kind, source, and decision in `approvals.sqlite3`.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Codex CLI was not found | Use **Settings → Choose Codex CLI**, then sign in. For npm installs, the app also checks the usual per-user npm directory. |
| Pi stays disconnected | Confirm that both devices use the same trusted private LAN, the Pi bridge is running, and the private inbound firewall rule matches the executable and pairing port. |
| Pairing says the Windows address is unavailable | Check the address of the active LAN adapter. If DHCP changed the address, reserve it on the router or create new pairing files and update the Pi. |
| Physical approval is inactive | Put the desktop review in the foreground, unlock Windows, and release any held approval keys before pressing one. If the request expired or the turn stopped, wait for a new request. |
| Windows pairing key cannot be read | Use the original Windows user profile. For a different profile or PC, archive the two pairing files and pair again. |
| Preferences fail to load | Preserve the file for recovery. Open **Settings → Open data folder**, rename `settings.json`, and restart to use defaults. |

**Settings → Open data folder** opens `%USERPROFILE%\.keybow2040`. Updates and
uninstall preserve settings, pairing, and audit data. Existing D2 `windows.json`
migrates to per-user Windows protection the first time the physical listener
starts. The Pi's existing file continues to work. Preferences remember the project,
backend, and optional CLI location. Each launch defaults to read-only and keeps
the physical listener disabled.

## Build and test from source

For source development, launch `desktop\run-windows.bat` from a checkout. It
sets up the desktop virtual environment. Choose **Simulator (offline)** to
exercise the scripted approvals and status changes without a Pi or Codex login.

To build an x64 installer with Python 3.12 and Inno Setup 6 installed:

```powershell
python -m pip install -r desktop/packaging/requirements.txt
.\desktop\packaging\build-windows.ps1
```

The build writes the installer and checksum under `dist\windows`. For a signed
release, use the publisher certificate to sign the app executable and configure
[Inno Setup SignTool](https://jrsoftware.org/ishelp/topic_setup_signtool.htm) for
the installer and uninstaller. Generate the checksum after signing.

Run the full offscreen suite on Linux:

```bash
export QT_QPA_PLATFORM=offscreen
python -m unittest discover -s desktop/tests -v
python -m unittest discover -s keybow_net/tests -v
python -m unittest discover -s pi/tests -v
```

Windows CI builds, installs, starts, and uninstalls the package. For physical
acceptance, run a live Codex turn from the Start menu on a clean Windows PC.
Exercise two distinct requests, decline one, approve the other after reviewing
it, and check the audit. Repeat with the Pi unplugged, Windows locked, a held key
across reconnect, and Codex stopped midway through a request.

Spotify tests use fake players for routing and failure cases. Windows tests and
the installed-package smoke test also enumerate native media sessions and initialize Core Audio
without changing playback. For live acceptance, play Spotify alongside another
player, hide Keybow, and exercise keys 5–11 on the Pi. Confirm only Spotify changes,
test volume at 0% and 100%, mute twice, then close Spotify and check the error shown
in the Spotify panel. Reconnect with a Spotify key held and verify no action until
it is released and pressed again.

Reference: [Codex App Server protocol](https://learn.chatgpt.com/docs/app-server).
