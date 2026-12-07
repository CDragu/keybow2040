# Keybow Codex Desktop V2 — Workspace and parallel conversations

Status: **W1–W8 (including W1.5/W2.5) implemented; W9 next. Physical acceptance remains pending.**
Date: 2026-12-07.

This document is the handoff for the next implementation chat. It extends, rather
than replaces, [the V1 desktop plan](windows-app-plan.md). See also
[desktop setup and tests](../desktop/README.md), [Pi pairing](keybow-pairing.md)
and [the Pi OS plan](keybow-ai-os-plan.md).

## 1. Starting point and goals

The owner reports that the latest Pi image boots, connects to the PC over Wi-Fi,
and physical keys work. Treat that image and existing authenticated transport as
the baseline. V2 is primarily a Windows application project. Do not reflash or
change the Pi OS unless a demonstrable protocol limitation requires it.

V1 already includes a PySide6 UI, tray support, simulator, local Codex App Server
backend, one active turn, authenticated Pi server, LED effects, SQLite approval
audit, Spotify desktop integration and Windows installer.

V2 should feel like an always-available AI development companion:
- A clean project workspace with persistent chats and streaming responses.
- Four active conversation slots, each capable of independently executing Codex
  work in parallel. Saved projects and conversations are not limited to four.
- Fixed physical key meanings suitable for custom printed keycaps.
- Quickly summon an input window from another application or via Keybow.
- Preserve V1 as a separate Debug Mode, including its original physical mappings,
  virtual keypad, simulator, connection and diagnostics.
- Retain Spotify via a **momentary Music modifier**, not a persistent layer.

Inspiration: Work Louder Creator Micro 2 / Codex Micro conversation selection,
per-agent lighting and physical dictation/approval controls. We intentionally
do not copy the general-purpose layer system.
References: https://www.worklouder.cc/setup/creator-micro-2 and
https://learn.chatgpt.com/docs/features/codex-micro (reference only; V2 must use
the local Codex CLI and its tested protocol, not depend on Work Louder software).

## 2. Fixed physical layout

Ask and Speak belong on the bottom row. Four numbered chat buttons, five fixed
AI commands, two spare keys and one Music modifier occupy all 12 switches.
No dedicated New Chat button. Create chats in the PC interface.

Proposed physical layout, GPIO left, using V1's documented bottom-left key 0
convention. Verify actual orientation and IDs with the simulator and physical
device before manufacturing keycaps.

```text
 TOP
 [09] Chat 01       [10] Chat 02       [11] Chat 03
 [06] Chat 04       [07] Approve       [08] Decline
 [03] Stop          [04] Spare A       [05] Spare B
 [00] Ask           [01] Speak         [02] Music
 BOTTOM
```

| Physical ID | Primary legend | Workspace action | Music held (proposed) |
| --- | --- | --- | --- |
| 9 | 01 | Select conversation slot 1 | Previous track |
| 10 | 02 | Select conversation slot 2 | Play/pause |
| 11 | 03 | Select conversation slot 3 | Next track |
| 6 | 04 | Select conversation slot 4 | Volume down |
| 7 | Check mark | Approve once, after visible review | Inert |
| 8 | X | Decline, after visible review | Inert |
| 3 | Stop square | Interrupt selected conversation's turn | Inert |
| 4 | Blank | Reserved, no primary action | Volume up |
| 5 | Blank | Reserved, no primary action | Mute/unmute |
| 0 | Keyboard / Ask | Open Quick Command for selected chat | Open Spotify |
| 1 | Microphone / Speak | Hold to dictate into selected chat's draft | Inert |
| 2 | Music note | Hold to access Spotify | Remains modifier |

The exact numbering/placement above is an implementation proposal; the bottom
row, four chats, no New Chat key, two primary spares and Music modifier reflect
the agreed direction. Secondary media mapping is proposed and can be refined.
Do not assign new primary actions to the spare keys without owner agreement.
Possible future actions: Send, screenshot attachment, Plan mode, reasoning
effort, Fast mode, review diff, Fork. No commitment to any of these.

### Keycap concept

Matte black caps with minimal white or translucent numbers/icons. Numbered
conversation caps do not contain project names. Secondary media symbols may be
small green legends. Leave primary spare legends blank. Verify switch fit,
orientation, LED transmission and prototype one cap before manufacturing a set.
No STL/CAD files are included in this plan.

## 3. Interaction rules

### Conversation slots
- Single press selects the assigned chat without stealing focus; double press
  opens its full conversation. Long press opens assignment/reassignment UI.
- Pressing an unassigned slot opens chat selection/creation in the PC UI.
- Slots bind to durable conversation IDs, not sidebar indices or thread titles.
  Pin assignments and restore them on restart. Do not silently reshuffle slots.
- Selection never cancels other running turns. Ask, Speak and Stop target the
  selected conversation. Capture the target at gesture start; do not retarget
  drafts, recordings or in-flight actions on selection changes.
- Do not remove/reassign running or approval-pending slots until explicitly
  resolved or stopped. Four executing turns maximum, initially one per active
  slot; additional saved chats remain available. An inactive saved chat must be
  assigned to a slot to execute. Provide explicit UI for this.

### Music modifier
- A fresh Music down activates Spotify controls immediately, only while held.
  Up returns to AI controls. No toggle, persistent layers or AppSense.
- Use the existing Spotify controller, background worker and Windows-specific
  media/mixer integration. Preserve its isolation from other media players.
- Light the modifier and seven available media keys Spotify green; unused keys
  off. AI task states continue updating internally during the hold.
- Suppress AI approvals, declines, cancellation, dictation and other AI actions
  during the hold. Do not replay gestures on release. A key already down across
  a mode boundary must be released and pressed again.
- Ignore duplicate/stale/out-of-order events according to existing protocol
  safeguards. Reset modifier and gesture state on disconnect, lock, mode switch
  or generation change. Reconcile fresh held-key snapshot after reconnect; never
  arm from a previously held modifier. Restore live AI LED state after release.
- Volume repeat is optional later; existing Spotify worker ignores repeated
  held-key actions. Do not introduce unbounded repeat.
- Music continues to work with multiple running AI tasks and while tray-hidden.

### LED feedback
Each slot reflects its own conversation: unassigned off, idle dim neutral,
working blue breathing, approval/input needed amber flashing, completed unread
green, error red, queued purple if queue is implemented. Acknowledged completion
returns to idle. Selected slot gets a distinguishable brightness or pulse
accent without obscuring status. Colour/animation choices are proposed defaults;
respect current LED capabilities and brightness limits. Use UI text for users
who cannot distinguish colour. Never encode an actionable approval solely in LEDs.

## 4. PC interfaces

### Workspace (new)
Spring Aero design agreed in W1.5: sky/mint colours, glass-like white panels,
rounded controls and readable humanist typography. A collapsible project/chat
sidebar follows with persistent chats. No raw log panels or giant virtual keypad
by default. Debug retains its original dark appearance.

- Sidebar: projects (local folders), New Chat in software, search, recent/pinned/
  archived conversations; clear four-slot assignments.
- Main: chronological user/assistant messages, streaming output, Markdown/code,
  expandable tool activity, real test results and file-change summaries, composer.
- Header: project and branch, selected slot, read/write policy, task status.
- Status bar: Pi connection, Codex availability, task count, Debug entry.
- Visible dedicated review cards for pending approvals and a clear target chat.
- Later: screenshot/file attachments, diff viewer, open in editor, reusable
  prompts, Git actions and queue. Show measured backend events, not fabricated
  progress percentages or test counts.

### Quick Command (new)
Global shortcut proposed Ctrl+Alt+Space, configurable with conflict handling.
Ask key or tray action opens a compact floating input on current monitor.
Automatically focus composer, show selected project/chat and permission policy.
Enter sends, Shift+Enter newline, Escape hides and preserves draft. Optionally
hide on submit and restore previous window focus. If Windows denies foreground
activation, notify instead; do not bypass lock or steal focus during approval.
Show a meaningful error when there is no assigned chat or target is busy.
Allow a separate keyboard shortcut even when the Pi is disconnected.

### Speak (new)
Hold starts PC microphone recording; release ends recording and transcribes
into the captured conversation draft. Show recording indicator and allow edit/
cancel before explicit submit. Do not automatically send transcriptions.
Use a replaceable transcription adapter; choose Windows/local/provider option
after checking availability, privacy and dependencies. No audio on Pi. No
always-listening microphone. Handle denied microphone permission, errors,
disconnect, lock, loss of target, and Music activation safely.

### Background and Debug
Single application instance and shared service lifecycle; tray remains active
when workspace is hidden. Tray provides Open Workspace, Quick Command, Debug,
settings, connection status and Quit. Notifications for completion/error/
approval, no auto-approval. Explicit Quit handles running tasks safely.

Preserve V1 Debug UI appearance and functionality, including original 0–4
Codex and 5–11 Spotify mapping. Debug is a separate interface, not a reduced
workspace. Only one physical mapping owner at a time; clearly display active
mode and disarm before switching. Workspace mode does not introduce a user
layer selector. No mode change may silently interrupt an active task or create
a second Pi listener. Debug's legacy single-session view may bind to a selected
session through a compatibility adapter; never misrepresent its target.
If a mode transition cannot be made safely, defer it with an explanation.

## 5. Architecture and persistence

Keep Python/PySide6 and existing packaging. Extract service ownership from
`desktop/app.py` MainWindow into shared application controller; preserve
legacy UI contracts and tests. Reuse `desktop/core.py`, `codex_backend.py`,
`pi_server.py`, `spotify.py`, `windows_session.py` and LED engine where feasible.
Existing core is single-turn; evolve through a session manager, not four
independent GUI applications. One Pi link, tray icon, approval authority,
Spotify controller and physical routing owner.

Suggested modules (not mandatory if simpler design suffices):
- application/session manager: slot assignments, lifecycle and concurrency.
- history/projects: SQLite durable IDs, messages, turns, drafts, metadata.
- key router: fixed mapping, gestures, momentary modifier, per-slot LEDs.
- workspace views: sidebar, conversation, quick command, approval.
- hotkeys and dictation adapters; fake implementations for tests.

Persist local projects (canonical directory), conversation ID/title, Codex
thread ID, message/turn state, timestamps, drafts, pin/archive, slot mappings,
selected slot and preferences. Store under existing per-user data directory.
Use versioned SQLite migrations and transactions; keep existing audit and
pairing secrets separate. Avoid storing credentials or raw sensitive diagnostic
logs. Provide export to Markdown, explicit delete/archive and search. Do not
claim deleted history removes upstream Codex data.

Verify installed Codex App Server schema and supported thread restoration
methods before implementing. Reopen genuine persisted Codex threads, not only
UI transcripts. If unavailable, show history read-only and offer a new chat;
do not silently substitute a fresh thread. Test real protocol with fake server
transcripts. Choose one multi-thread App Server or bounded separate subprocesses
based on tested protocol isolation; do not assume either is supported.
Stream events off the GUI thread; route using immutable session/thread/turn/item
identities plus process generation; never use current UI selection to route RPC.
On restart/crash mark interrupted runs and approvals stale, never replay them.
Recover history and assignments; do not automatically rerun old requests.

Default to read-only for new sessions/startup. Workspace write requires explicit
choice and clear indication. Prevent simultaneous turns that may mutate the
same canonical working tree, including symlink aliases; allow separate
repositories or verified isolated Git worktrees. Prefer reject/queue conflicts
with explanation. Don't automatically create worktrees or change branches
without consent. Independent tasks must not corrupt each other's state.

## 6. Approval and security invariants

All V1 safety rules remain mandatory. Consult V1 plan and actual code/tests.
- Immutable approval binding includes session/thread/turn/item/RPC request ID,
  process and paired connection generation, exact allowed decision and expiry.
- Only a rendered, foreground, unlocked review for the selected chat may arm
  hardware approval. Show exact command/cwd/reason/diff/permissions; if not
  meaningful, show specialised review or reject unsupported request.
- Require fresh down edge after review becomes actionable and all relevant held
  keys released. Selecting/opening a chat, mode switching, reconnecting or
  modifier release cannot approve anything. Approve key means approve once;
  session approval remains an explicit UI option only when server allows it.
- Four sessions may each have pending reviews, but only one hardware target is
  armed at once. Review changing, selection changing, lock, disconnect, timeout,
  resolved request, cancellation, modifier down and process restart invalidate
  the hardware arm. Preserve existing two-minute expiry and lock-decline policy
  for every outstanding real request, not just selected chat. Desktop review can
  remain available on Pi loss under existing safeguards.
- Stop targets only selected immutable running turn, never all sessions. No
  automatic approval, shell macro approval, or arbitrary RPC from the Pi.
- Audit each decision with request/session identity, source, time, outcome;
  preserve V1 SQLite audit. Keep credentials and raw prompts out of audit by
  default. Simulator events must not trigger real Codex approvals or turns.

## 7. Implementation roadmap

Implement small reviewable stages, each with automated tests and documentation.
Prioritise safety routing before enabling real hardware on the new mappings.

| Stage | Deliverable / acceptance |
| --- | --- |
| W1 | Parallel workspace shell and shared service lifecycle. Existing debug tests pass; toggle UI without second Pi connection or task interruption. |
| W1.5 | Spring Aero Workspace styling: sky/mint palette, glass-like panels, rounded controls and readable humanist typography. Preserve Debug styling and all W1 safety behavior. |
| W2 | Projects, SQLite history, drafts, search and actual Codex thread resume. Restart preserves history/assignments; failed resume is explicit. |
| W2.5 | Scrolling chat above a bottom composer with Send inside the box; explicit radio buttons for read-only/workspace-write policy. Preserve drafts and review safeguards. |
| W3 | Four-slot session manager. Four independent fake turns run concurrently; selection, output, cancellation and errors isolated; fifth execution rejected; same-tree conflict blocked. |
| W4 | Fixed input routing and approval safety. Slot gestures, selected review, legacy mapping preserved, no stale/cross-session approvals. Test before enabling hardware. |
| W5 | Per-slot LED effects and momentary Music modifier. Restore current statuses; reuse Spotify; verify held/reconnect/lock races. |
| W6 | Tray and Quick Command with global shortcut, draft persistence and focus restore. Works with no Pi and while tasks run. |
| W7 | Push-to-talk adapter, recording lifecycle, editable transcription, explicit submit. Fake mic/transcription tests; privacy/error handling. |
| W8 | Rich chat UX and developer features: streaming Markdown, file/screenshot attachments, diffs, prompt library, optional queue. No spare physical assignments without agreement. |
| W9 | Regression and Windows installer polish, docs, physical acceptance. Run CI, package smoke tests and record actual hardware outcomes. |
| H1 | Confirm key numbering/orientation and cap design, prototype, manufacture after owner approves layout. |

Test every milestone, not only W9. Use the existing offline simulator and
`desktop/tests/fake_app_server.py` as starting points. Extend fixtures rather
than replacing regression coverage. Keep project dependencies minimal.

### W1 implementation record (2026-12-07)

- `desktop/application.py` owns the shared services, polling timers, single tray
  and lifecycle. `desktop/app.py` remains the complete legacy Debug review and
  physical-routing adapter until W4; compatibility properties retain V1 tests.
- `desktop/workspace.py` provides a separate read-only shell showing the current
  Debug project, prompt, actual streamed output, policy and status. Persistent
  chat controls deliberately await W2; concurrent sessions await W3.
- `desktop/instance.py` guards application startup per user and activates the
  existing process through a local socket. No second set of services is created.
- Switching preserves running tasks, drains queued physical input with actions
  suppressed, disarms the review and requires held keys to be released. Debug
  retains its legacy mapping; Workspace physical actions are disabled until W4.
  Pending Debug reviews and virtual gestures defer switching. A request arriving
  in Workspace can always be opened in Debug for review.
- Closing hides to the shared tray; explicit Quit confirms active work, stops
  timers and closes workers once. Installed-package smoke now exercises both
  views and shutdown. No Pi OS, firmware, network protocol or image changes.
- Tests cover fake real-protocol output/completion while Debug is hidden, repeated
  switches, service identity, pending review transitions, held/queued/stale keys,
  close-to-tray, cancelled Quit, idempotent shutdown and local instance activation.
  Windows CI exposed coarse monotonic timestamps at a mode boundary; equality
  now fails closed and has explicit regression coverage.
  GitHub Actions runs the new UI/instance tests on Windows as well as the full
  existing Linux offscreen suite; the installer workflow retains install/launch/
  startup-shortcut/uninstall verification.
- Physical acceptance remains pending: verify switching while a Pi is connected,
  the legacy background Spotify mapping, Windows lock, and tray behavior on the
  owner's Windows desktop. This milestone does not establish W9 acceptance.

### W1.5 visual direction (2026-12-07)

Owner requested an Aero aesthetic with bubbly rounded corners and a readable,
spring-like feel. Workspace now uses a sky/mint/buttercream background, softly
layered white panels, glossy rounded buttons, generous spacing and a vector daisy.
Typography prefers installed Segoe UI Variable Text or Segoe UI on Windows, then
Noto Sans / DejaVu Sans / the system general font. No downloaded fonts or new
runtime dependencies. Glass-like gradients are painted in Qt; native window blur
is not required. Text remains dark, selectable where appropriate, and approval
notices retain explicit wording and a warm amber treatment. Keyboard focus has a
visible outline. Debug keeps its original dark styling and full controls.

W1.5 changes presentation only. Workspace remains a read-only view of the actual
Debug session, with W2 history and W3 parallel chats still next. Existing lifecycle,
streaming, approval and routing regressions verify behavior. Capture idle and
approval states at normal and compact window sizes, and use the Windows installer
smoke workflow before merging. Physical acceptance remains pending.

### W2 implementation record (2026-12-07)

- `desktop/history.py` adds versioned, transactional SQLite projects, durable chat
  IDs, user/assistant messages, turns, drafts, pins/archive, four slot assignments
  and selection preferences. Paths are canonicalised (including symlinks and
  Windows case aliases). Audit and pairing files stay separate. Future schema
  versions are refused without replacing data; history errors are visible.
- `desktop/workspace_sessions.py` binds saved chats to the shared session with a
  captured run/chat/turn target. W2 deliberately permits one active turn. Busy
  turns/reviews block chat changes and slot reassignment. W3 will replace this
  constraint with a four-session manager. Inactive saved chats require explicit
  slot assignment to execute; there is no automatic slot reshuffle.
- The Aero sidebar supports projects, New Chat in software, literal search,
  pins, archive/restore, Markdown export and explicit local deletion. Sidebar
  filters never change the execution target. Drafts are editable in Workspace;
  Debug sends through the same binding and identifies its selected chat. New
  sessions, startup and chat selection default to read-only. A chat's backend
  and project cannot be changed through Debug's legacy controls.
- `codex_backend.py` resumes the stored thread via `thread/resume`, checking exact
  identity, canonical cwd and idle status before a follow-up. Unsupported,
  mismatched, active or malformed resumes retain a read-only transcript and an
  explicit New Chat path; there is no fallback to `thread/start`. See the desktop
  README for installed-schema verification (`codex-cli 0.172.0-alpha.2`). No
  authenticated model task or physical-device acceptance is claimed.
- Streaming snapshots are batched at 200 ms, with immediate durable thread-ID
  and terminal snapshots. On restart old running/approval states become
  interrupted; approval requests themselves are never stored or replayed.
  No work automatically restarts. Local history includes prompts/responses;
  users should treat it and Markdown exports as private project data.
- Tests cover transactional rollback, future-schema preservation, canonical
  projects, restart/drafts/selection/all four assignments, search/archive/delete,
  retained cancellation state, simulator isolation, busy-target guards, fifth
  saved chat behavior, write failures, actual stdio resume, unsupported methods,
  mismatched threads/projects, active/malformed responses and cancel-before-resume.
  Windows CI runs both domain and UI persistence/resume regressions; the existing
  installer workflow validates package startup with all new modules.
- W4 physical mappings, W3 concurrent work and W6/W7 Quick Command/dictation are
  still pending. No Pi OS, firmware, pairing, transport or image changes.

### W2.5 conversation layout (2026-12-07)

Owner requested a chat-style arrangement: scrolling messages above and typing at
bottom, with Send inside the input box and radio buttons instead of a policy
dropdown. Workspace now uses one rounded composer containing the draft, exclusive
Read-only / Workspace write options, Stop and Send. Default/reset and busy/lock
policies retain W2 behavior; Debug controls remain unchanged. The conversation
scroll follows new output only when already at the bottom, preserving the reading
position otherwise. Opening another chat goes to its latest messages.

Automated checks cover exclusive policy selection, sending the actual selected
policy, reset on a new chat, busy-state controls, composer placement and scrolling
behavior. Existing restart/draft/approval tests remain in place, and compact review
checks include composer/Send visibility. Windows installer verification remains
required before merge. W3 concurrent execution is still next.

### W3 parallel-session implementation (2026-12-07)

- `desktop/sessions.py` defines independent session/runtime identities and Git
  working-tree scope discovery. `workspace_sessions.py` now manages all runtimes,
  with one captured history turn and one real/fake backend per chat. A single
  controller polls all queues and persists all dirty runtimes. Selection never
  changes RPC/event routing and never closes a running backend.
- Execution is limited to four assigned chats and four live App Server
  subprocesses. Finished saved runtimes release idle subprocesses; their thread
  IDs persist for real resume. Unsaved legacy Debug work cannot run alongside
  saved-chat work or bypass the limit. Four real JSONL fake subprocesses, each
  using identical thread/turn/item/RPC IDs, are tested together for isolation.
- Read-only tasks may share a tree. If either task can write, canonical/symlink/
  case aliases, overlapping directories and nested projects in the same Git tree
  conflict. Verified existing separate Git worktrees and distinct repositories
  may run independently. Git discovery is read-only, bounded and never creates
  worktrees or switches branches. Cancelled real turns retain reservations until
  server completion/control replies settle. Duplicate durable threads are blocked.
- Slot buttons expose actual per-chat statuses; task and pending-review counts
  are measured. Saved history, drafts, output, errors and Stop stay isolated.
  Mouse Stop captures runtime/run/process/turn at press; stale targets cannot
  interrupt a replacement turn. Send rejects a changed target/draft at release.
  Simulator timers capture their originating runtime. Active/review slots cannot
  be reassigned/archived/deleted, while idle slots remain available.
- Approval tokens include runtime session identity and process generation, in
  addition to RPC identity. The shared audit adds a session_id column while
  preserving existing rows. Only the selected rendered foreground Debug review
  may arm legacy hardware. Selection disarms and fences held/queued keys. All
  background real reviews still expire and decline on Windows lock. New physical
  Workspace mappings remain disabled until W4; Pi software is unchanged.
- Quit checks and shuts down every runtime, and restart marks all interrupted
  turns/reviews stale without replay. Tests include four-session recovery, real
  process and fake-turn isolation, fifth rejection, same-tree reservations,
  read-only sharing, worktree discovery, simultaneous reviews, background expiry/
  lock, stale Stop/Send, held legacy keys, audit migration and storage-failure
  control access. Windows CI runs the new suites and existing installer smoke.
- Live account/device acceptance remains pending. W4 routing, W5 per-slot LEDs,
  and W6/W7 Quick Command/dictation are still future milestones.

### W4 fixed routing and review authority (2026-12-07)

- `desktop/key_router.py` implements the fixed mapping and captured gestures:
  single-slot selection without focus, double-open, long-assignment, Ask to the
  existing composer, Stop to an immutable turn, Approve once/Decline only after
  visible review, and inert spares. No Send/New Chat/session-approval hardware
  action exists. Music holds already suppress pending/held AI actions; actual
  media and per-slot effects are W5. Speak captures a lifecycle target but does
  not record audio until W7. Floating Quick Command is W6.
- `workspace_review.py` provides one explicit foreground, painted review dialog
  for the selected immutable session/thread/turn/item/RPC/process binding.
  The exact command/diff/cwd/reason and only advertised choices are shown. Enter
  does not default to approval. Fresh hardware release/down and a current arm
  token are required; selection/opening alone cannot approve. All existing
  real timeout/lock/queue-resolution/audit safeguards remain in force.
- `workspace_input.py` bridges finite actions to the shared service. Mode/chat/
  generation transitions, disconnect/reconnect and lock reset gesture state.
  Held modifiers from snapshots never activate fresh actions. Review chords and
  queued/stale actions are discarded. One owner routes physical keys at a time;
  Debug retains its complete legacy view and original mapping. Desktop review
  remains available on Pi loss after the old press has been invalidated.
- **Demonstrated bridge limitation:** the existing Pi only tags approval keys
  0–2. W4 therefore capability-gates fixed 7/8 hardware approval instead of
  weakening freshness checks or changing the working image. Optional bridge
  source advertises `approval_keys_v2` and accepts the bounded `approval_keys`
  state extension, defaulting to legacy `[0,1,2]`. Fresh device-side tags and
  mapped review LEDs support `[7,8]`. Old desktops/images remain compatible.
  Windows fixed navigation/Ask/Stop and on-screen reviews work without reflash.
  See the pairing guide for opt-in checkout updates; no image, Wi-Fi, secrets,
  boot, OS or installer configuration is changed.
- Tests cover deterministic slot/double/long gestures, immutable targets, stale/
  duplicate/chord/modifier/reset races, foreground paint and native focus loss,
  held approval across chat/connection generations, four pending reviews,
  explicit UI session approval, old-bridge fallback, empty-slot isolation,
  queued server resolution, legacy regression tests and an actual authenticated
  PiClient/PiBridge/KeybowServer fixed-token round trip. Windows CI runs the new
  domain/UI suites before merge. Hardware/account acceptance remains pending.

### W5 independent LEDs and momentary Music (2026-12-07)

- Fresh Music holds route the seven planned controls through the existing
  Spotify-only worker. AI actions and pre-held keys stay suppressed; release
  cancels queued media and never replays gestures. No repeat/toggle layer exists.
  A 30-second lost-release timeout requires a physical release before reuse.
  Lock, disconnect, mode/chat/process transition and backlog reset the hold.
- Each slot uses its own actual/persisted state: empty off, idle neutral,
  working blue breathing, review amber flashing, unread completion green and
  error/interruption red. Selection accents brightness. Mark result read persists
  acknowledgement without altering transcripts. Text labels accompany colours.
  Music renders eight green keys, all others off, and restores latest live states.
- The finite `workspace` display extension is negotiated by
  `workspace_leds_v2`. It has no chat IDs, prompts, paths or commands. Invalid
  states fail closed. Legacy bridges keep their old effects; updated bridges
  clear Workspace state on Debug/disconnect. Debug mapping and effects remain.
  The custom OS branch receives the runtime update with its diagnostic fixes.
- Tests cover independent statuses and bounded animation, restored background
  completion, durable acknowledgement, all seven Spotify routes while hidden,
  held/chord/stale/duplicate/backlog/lock/reconnect/timeout cases, worker failure,
  legacy fallback and actual authenticated display-state round trips. Existing
  media-player isolation and approval regressions remain. Hardware acceptance
  remains pending; W6 Quick Command and W7 audio are not implemented here.

### W6 Quick Command, hotkey and tray (2026-12-07)

- `quick_command.py` provides a compact Aero composer on the pointer's monitor,
  opened by Workspace Ask, tray, software button or Windows Ctrl+Alt+Space.
  Its immutable opening/chat/slot/runtime/run/process binding fences stale Send
  clicks. The shared saved draft survives Escape, selection and restart. Typing
  synchronously saves to the captured chat; save errors preserve text for copying
  and block Send. Enter sends once, Shift+Enter inserts a line, Escape hides.
- Every opening resets read-only policy. Explicit Workspace write uses the same
  service, resume/conflict/concurrency checks as the full composer. No new chat,
  approval decision or audio is triggered. Busy/empty/unavailable targets explain
  the problem; visible reviews, lock and Music suppress opening/sending.
- `windows_hotkey.py` wraps RegisterHotKey/UnregisterHotKey with MOD_NOREPEAT,
  finite configurable chords and rollback on conflict or preference-save failure.
  Only the primary normal app registers; package smoke and isolated UI fixtures
  do not claim the user's shortcut. Settings persist in existing SQLite
  preferences; non-Windows previews retain tray/software/Ask entry points.
- Activation/restoration uses ordinary Windows foreground rules, never input
  injection or thread attachment. Denial is reported, and switching to another
  window suppresses restoration. Lock hides the composer/settings and keeps the
  draft. Full Workspace, Debug and Quit keep their shared lifecycle.
- Tray exposes Quick Command/settings and connection/task/review counts.
  Deduplicated background completion/error/review notifications contain only
  slot/status information and cannot execute or approve. W6 has no Pi changes.
- Automated coverage includes disconnected operation, draft restart/shared edits,
  policy reset, explicit submit, stale/hidden/reopened presses, run/selection/lock
  transitions, denied focus, notification deduplication, monitor bounds, native
  API signatures/conflicts/cleanup, preference rollback and a Windows native
  WM_HOTKEY delivery check. Real user shortcuts and cross-app focus still need
  manual Windows acceptance; dictation remains W7.

### W7 local push-to-talk and editable transcription (2026-12-07)

- `dictation.py` owns one opt-in voice session bound to an immutable capture
  serial, chat/slot/runtime/run/process and, for Pi input, connection/router
  generation. Speak uses a guarded fresh hold; short taps and snapshot-held
  keys never open audio. Quick Command also exposes a no-Pi software hold and
  cancellation control, visible preparation/recording/microphone-off states,
  and Voice settings. Every submission remains explicit and read-only by default.
- `dictation_backend.py` is a replaceable finite start/stop/cancel/poll adapter.
  The isolated Windows helper captures bounded PCM with WinMM, closes the device
  on release, then recognizes the memory stream with an installed System.Speech
  engine. No audio files, network provider, API key or new Python dependency.
  Helper output/protocol, audio duration and transcript size are bounded.
- Results append to the latest draft of the captured chat, never overwrite new
  edits or auto-send/approve. Empty/error results preserve existing text. Save
  failures retain copyable unsaved text and block Send. Old capture results,
  cancellation, Music, lock, view/chat/process changes and physical reconnect/
  disconnect/backlog cannot retarget audio or transcription. Lost holds and
  unresponsive helpers time out; shutdown kills the helper.
- The installer includes the helper; Windows source and installed smoke checks
  compile it and validate WinMM ABI layout without constructing a microphone.
  Automated fake mic/transcription and subprocess tests cover release/cancel,
  privacy/permission/empty/error/save-failure paths, immutable targets, stale
  results, concurrent edits, lost holds and cleanup. No Pi changes are needed.
- Windows needs desktop microphone permission and a usable installed local speech
  engine/language. Missing support gives an actionable error and leaves typed
  input intact. Real microphone timing/quality/permissions and physical Pi Speak
  acceptance remain pending; W8 richer chat features are recorded below.

### W8 rich chat and developer context (2026-12-07)

- `chat_view.py` renders streamed and saved Markdown/code with Qt's text engine,
  preserving bottom-follow/reading position. HTML and external/local resources
  are disabled, links never launch, and conversation code cannot execute.
- `attachments.py` and `rich_context.py` implement software-only file and explicit
  monitor screenshot previews. Attach commits an immutable bounded text/image
  snapshot to the captured chat; Send separately submits it. Counts, digests,
  previews, remove actions and original sent snapshots are available. No path
  references, arbitrary RPC input types or remote image URLs are accepted.
- Context edits and Send bind chat/runtime/run/process plus the attachment
  signature. Stale controls cannot retarget another chat. Draft snapshots survive
  restart or immediate start failure; successful submission copies sent bytes
  and removes captured draft rows. Debug cannot invisibly send attachments.
  Preview windows hide on lock/shutdown. The offline simulator records snapshots
  without claiming to interpret them. Screenshot availability is platform-specific.
- `history.py` upgrades schema v1→v2 transactionally, preserving prior chats and
  assignments. Snapshots, bounded turn activity/diffs and local prompt templates
  survive restart. Chat deletion cascades snapshots/details; shared templates
  remain until individually deleted. Exports include attachment manifests/digests,
  reported activity and diffs, not raw attachment payloads. The database contains
  private chat context; previews never send automatically.
- Activity & diff is pinned to its chat/turn and read-only, with expandable tool
  output and highlighted reported changes. Aggregate turn diffs and command/file
  item events stay scoped to matching live turns. Existing approval requests,
  foreground review, sandbox defaults and four-session isolation remain intact.
- Prompt library provides local save/update/delete and append-to-draft only.
  The optional automatic queue is deferred: every execution remains explicit.
  No new dependency, physical binding, Pi image change or Debug remapping.
- Protocol shapes were checked against the installed Codex 0.172.0-alpha.2
  generated App Server v2 schema: text/image inputs, command/file items and
  `turn/diff/updated`. Fake transport tests exercise those shapes and stale event
  isolation; they do not claim live account/model image acceptance.
- Automated coverage includes schema migration/restart/deletion, immutable input
  copies, payload limits and resource blocking, streamed Markdown item completion,
  screenshot/file preview versus attach, stale send/target checks, prompt insertion
  and pinned read-only activity/snapshots. All 225 desktop tests completed locally
  (six platform-specific skips), plus source smoke. Windows CI runs the new
  domain and Qt cases; installer smoke opens both new dialogs. Manual Windows,
  account/model and physical acceptance remain for W9.

## 8. Acceptance checklist

- [ ] Original Debug UI, simulator, real Codex, Pi pairing and Spotify tests pass.
- [x] Workspace opens independently of Debug; one tray icon and Pi listener (W1; automated coverage).
- [x] Four concurrent turns in separate safe workspaces; fifth blocked (W3 automated coverage).
- [x] Chats and drafts persist across restart; genuine thread continuation works (W2 automated protocol coverage; live account acceptance pending).
- [x] Four slot assignments persist; no hidden automatic reassignment (W2).
- [x] Quick Command targets correct chat, preserves drafts, restores focus (W6 automated coverage; native cross-app acceptance pending).
- [x] Ask/Speak/Music routing occupies bottom row; two primary spares inert (W4; audio/media functionality later).
- [x] Music down/up, duplicate events, chords, disconnect, lost release, lock,
      reconnect and mode transition tested; no accidental AI action.
- [ ] All seven Spotify actions affect Spotify only, not other players.
- [ ] Different simultaneous approvals cannot approve wrong chat/request.
- [ ] Selection/double/long press, review render, stale event, modifier, reconnect,
      lock, timeout and cancellation tests pass for four-session manager.
- [x] Stop captures its selected task; errors do not affect other sessions (W3).
- [x] LEDs reflect independent real states and restore after Music release (W5 automated coverage; physical acceptance pending).
- [x] Dictation stops safely on release/disconnect and never auto-submits (W7 automated coverage; live microphone acceptance pending).
- [x] Rich Markdown/context/diff/prompt features have automated coverage (W8; live account/model acceptance pending).
- [ ] Windows package installs and runs on clean PC; startup optional.
- [ ] Hardware tests on working Pi image recorded separately from simulated CI.

Existing test commands (see desktop README for current details):

```bash
QT_QPA_PLATFORM=offscreen python -m unittest discover -s desktop/tests -v
python -m unittest discover -s keybow_net/tests -v
python -m unittest discover -s pi/tests -v
```

Use existing GitHub Actions desktop-tests and windows-installer workflows;
inspect actual CI outcomes and fix failures before merging implementation.
Do not claim physical acceptance from CI alone.

## 9. Explicit exclusions / open decisions

No persistent layers, automatic foreground-app mapping, general macro engine,
layer overlay, dedicated New Chat key, or automatic remapping of active chats.
No Pi reflash by default. No forced migration away from V1 Debug.
No new hardware beyond possible custom keycaps.

Open proposals: exact physical media chords, LED colours/timing, gesture
thresholds, theme refinements, global shortcut, transcription provider, Codex
process topology, and optional future functions of Spare A/B. Keycap fabrication
and live device testing require owner verification.

## 10. Handoff prompt for the next chat

Read docs/windows-app-plan-v2.md, docs/windows-app-plan.md and desktop/README.md
in CDragu/keybow2040 main. Inspect current implementation and tests. Continue V2
stage by stage, starting W9 after W1/W1.5/W2/W2.5/W3/W4/W5/W6/W7/W8, preserving Debug Mode and the working Pi image.
Use four active conversations, the fixed bottom-row Ask/Speak/Music layout,
two unassigned primary spares and the momentary Spotify modifier. Maintain all
approval safeguards. Write and run tests and update guides as each stage lands.
Use GitHub CI for Windows builds and report actual results; commit reviewable
changes and merge only after checks pass. Do not add persistent layers or
unrequested spare-button features.
