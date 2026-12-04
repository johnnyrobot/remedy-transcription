# Remedy Transcription: Vision

Remedy Transcription is a desktop app that turns audio and video into transcripts and captions. It runs on the user's own computer. By default the audio never leaves that computer. An opt-in cloud engine sends the audio to Google instead, and in return can label who is speaking. The app is part of the Remedy family of accessibility and remediation tools, and it is built for any organization that has to caption or transcribe its media.

Use this file to check whether a proposed change fits the product. There is no PRD. This vision is inferred from the code, the README, the release notes and the git history, and the owner has not yet confirmed it. Anything marked **(assumption)** was inferred, not found stated. The questions at the end are still open.

## The problem

People who are deaf or hard of hearing need captions and transcripts to use audio and video. Many organizations hold recordings that have neither. Accessibility laws and policies often require them, so the gap can carry legal risk too.

The usual fixes have costs:

- **Hosted transcription sends the recording to a third party.** Some recordings should not leave the building, and some users cannot get a service approved **(assumption)**.
- **A server you host yourself breaks on YouTube.** YouTube blocks data-center IP addresses. An earlier self-hosted version of this tool kept getting 403 errors, which is why it now runs on the user's machine (`README.md`).
- **Captions can be wrong in ways that are hard to see.** Mistimed cues, words glued together, or speaker labels that name the wrong person all make captions harder to use. Much of the git history fixes problems like these.

## Who it's for

- Staff who produce captions and transcripts for their organization's recordings, such as accessibility, media or communications staff **(assumption)**.
- Anyone who needs a transcript of a file or a YouTube video they have the right to use, and wants it made on their own computer **(assumption)**.
- People who install the app on a Mac with Apple Silicon. Everyone else builds it from source today (see "What it does today").

## What it does today

- **A desktop app.** Built with Tauri 2: a Rust core and a React interface in the system webview. The current release is 1.3.1.
- **One shipped platform.** Every published release (1.0.0, 1.3.0, 1.3.1) has exactly one installer: a signed, notarized and stapled `.dmg` for macOS 11 or later on Apple Silicon. CI compiles and tests the app on macOS, Windows and Linux on every push and pull request, but no Windows or Linux installer is published.
- **Two kinds of input.** A YouTube URL, or a local audio or video file chosen in a picker or dropped on the window (MP3, WAV, M4A, MP4, MKV, MOV, WebM and other common formats). yt-dlp downloads YouTube audio, and ffmpeg turns every source into one 16 kHz mono WAV. When yt-dlp reports a duration over two hours, the YouTube job is refused.
- **On-device engine, the default.** Whisper models in ONNX format run in a Web Worker through Transformers.js, on WebGPU when the machine has it and WebAssembly when it does not. There are five presets: Auto, Fast, Balanced, High Quality (WebGPU only) and Fast English. This engine can transcribe or translate to English, and the user can pick the language. Each model downloads from Hugging Face the first time it is used and is cached by the webview.
- **Google Gemini engine, opt-in per job.** It uses one pinned model, `gemini-3.5-transcribe`, and needs the user's own Google AI Studio API key. It has no translation and no language choice.
  - Audio is uploaded to Google as FLAC. When each request ends, whether it succeeded, failed or was cancelled, the app asks Google to delete the uploaded file. The delete is best effort: its result is not checked.
  - Audio longer than 28 minutes is split into equal parts of at most 25 minutes, with the cuts moved into nearby silence where possible.
  - Before a split run starts, the app shows the duration, the number of parts, an estimated cost and whether speaker labels will be lost, and waits for the user to confirm. The estimate is $0.30 per hour of audio (about $0.005 a minute).
  - Each finished chunk is saved locally for 30 days, so a failed or cancelled run can resume without paying for those chunks again.
  - A run returns the whole transcript or an error. A partial transcript is never saved as a result.
- **Speaker labels from Gemini only.** Labels come back only when the audio fits in one request (28 minutes or less). A split run gets no labels, and the app says why. A caption cue never spans two speakers. Users can rename a speaker; the name is stored per source and survives a re-transcribe. Labels written by the removed local diarizer are dropped when an old transcript is loaded.
- **Captions and exports.** SRT, WebVTT, plain text and JSON, saved where the user chooses. Captions are built from word timestamps. They aim for lines of 42 characters or fewer, 78 characters per caption, and about 6.5 seconds on screen. When a transcript has speaker labels, all four formats include them.
- **A local cache.** Transcripts, jobs, speaker names and Gemini chunk results are kept in a SQLite database in the operating system's app-data folder. Prepared audio is kept for 7 days. A local file is identified by a hash of its contents, so a renamed or moved file still matches. Asking again for the same source, model, task and language returns the stored transcript, and a Re-transcribe button forces a new run.
- **API key storage.** The Gemini key is checked against Google before it is saved. It is then stored in the operating system's credential store (Keychain on macOS, Credential Manager on Windows, Secret Service on Linux builds). It is never written to the app's database, and no command returns it to the interface: the interface can only ask whether a key is set.
- **What goes over the network.** YouTube, through yt-dlp, for URL jobs. Hugging Face, the first time each model is used. The jsDelivr CDN, for ONNX Runtime's WebAssembly files: the app does not set a local path for them, so Transformers.js falls back to its CDN default. Google's Generative Language API, only for Gemini: the key check, uploads, transcription requests and deletes. Audio and transcripts go only to Google, and only on Gemini jobs. The app source names no other hosts.
- **A verified release path.** `npm run release` builds, signs, notarizes and staples the `.dmg`, then checks that Gatekeeper accepts it. Pushing a version tag runs the same script on CI when the signing secrets are set. A separate job downloads each published `.dmg` and fails unless Gatekeeper reports it as notarized. The Apple Silicon ffmpeg and ffprobe binaries come from a pinned mirror and are checked against SHA-256 hashes before each release build.

## Guiding principles

Weigh every change against these.

- **Local by default.** Audio leaves the machine only when the user picks the cloud engine for that job. The engine picker says so in plain words: "your audio is uploaded to Google."
- **Say the trade before the user pays it.** The cost and the loss of speaker labels are shown before a long Gemini run starts. The app does not ask on short runs, so the question still means something when it appears.
- **No label is better than a wrong label.** The local diarizer was put behind a feature flag in 1.1.0 and deleted in 1.2.0, because it split one narrator into many speakers. Neither version was published as a release. Speaker numbers are not matched across chunks, because there is no honest way to do it. Labels from the deleted diarizer are dropped on read.
- **A transcript is complete or it is not saved.** A missing 25-minute stretch would be cached and served every time the file is opened again. Partial work stays in the resume cache and nowhere else.
- **Don't charge the user twice.** Paid chunks are kept and reused. Gemini runs ignore the task and language controls, so those settings cannot cause a cache miss and a second bill.
- **Clean up after the cloud.** The app asks Google to delete uploaded audio on every exit path, instead of leaving it for Google's 48-hour expiry.
- **Keys stay where the operating system keeps secrets.** The key never sits in the database and never travels back to the interface.
- **Prove claims instead of assuming them.** The release workflow checks the published file, not the build log. CI jobs exist for Windows and Linux so that claims about those platforms can fail. `cargo test` was fixed after it was found to run zero tests.
- **The user owns the legal question.** The app supports lawful accessibility work, but whether a given download or transcript is allowed is for the user and their organization to decide (`README.md`).
- **Keep the public repo free of client identifiers.** CI runs `tools/check_client_terms.py` on every push, and it fails if a tracked file names a client.

## Non-goals

- **A server or hosted service.** Everything runs inside the installed app (`README.md`).
- **Cloud transcription as the default.**
- **Local speaker diarization.** It was removed in 1.2.0 **(assumption: removed because it was not accurate enough, not ruled out for good)**.
- **Guessing which speaker is which across chunks.**
- **Deciding whether a download is lawful** (see "The user owns the legal question").
- **Live captioning of meetings or streams** **(assumption)**.
- **Sources beyond YouTube URLs and local files** **(assumption)**.

## What success looks like

Remedy Transcription succeeds if someone can install it, point it at a recording, and get captions they can publish, without an account, a server, or sending audio anywhere they did not choose. The goals, inferred from the code and history **(assumption)**:

1. A new user goes from installer to exported captions without help.
2. Captions are accurate in text and timing, and easy to read.
3. On-device jobs never send audio or transcripts off the machine.
4. Cloud jobs never surprise the user: the cost is known first, and a failure does not waste paid work.
5. Every published installer opens on first launch without a Gatekeeper warning.
6. Every platform the README names has an installer, or the README stops naming it.

No numeric targets exist in the repo. Proposed starting points, to be confirmed:

| Measure | Proposed target |
| --- | --- |
| Outbound calls on an on-device job, other than YouTube and first-use model downloads | None |
| Published installers that fail Gatekeeper | None |
| Gemini chunks paid for twice after a failed or cancelled run | None |
| Partial transcripts saved as complete | None |
| Word error rate on a reference set of recordings | Set once a reference set exists |

## Open questions

1. Which platforms should get published installers? The README says macOS and Windows 10+, but only macOS on Apple Silicon has ever been released. Should there be a Windows installer, an Intel Mac build, or a Linux build (CI already compiles Linux)?
2. Should the README be brought in line with the code on these points?
   - The README lists exports as SRT, TXT and JSON. The app also exports WebVTT.
   - The README says Whisper models are cached in IndexedDB. The code does not configure this, and Transformers.js uses the browser's Cache API by default.
   - The README asks for Node 18+ to build. CI and `.nvmrc` use Node 22, and Vite 8 needs Node 20.19 or later.
   - The README says the local diarizer "shipped in 1.1.0". No 1.1.0 or 1.2.0 release was published; 1.3.0 was the first release after 1.0.0.
   - The README says that diarizer turned one narrator into "four different speakers". The code comments say "dozens", and the 1.3.1 release notes say 52.
   - The README says the only outbound traffic is YouTube and Hugging Face (plus Google for Gemini). The on-device engine also loads ONNX Runtime files from the jsDelivr CDN.
   - The README says later runs work offline. Because of those CDN files, that depends on what the webview has cached, and nobody has tested it.
   - The README says the release workflow fails immediately when signing secrets are missing. The workflow skips the build with a notice instead.
3. The cost estimate of $0.30 per audio hour comes from one measured run and has not been checked against Google's published pricing. Who confirms it, and how should the app present it until then?
4. Should Remedy Transcription work with Remedy Server, and if so, how? For example, should it send transcripts to Remedy Server, share a processing pipeline with it, or call its API? Nothing in the code connects the two today.
5. Should speaker labels ever be offered on audio over 28 minutes, or is "no labels" the lasting answer for split runs?
6. Should Gemini stay the only cloud engine? The code treats engines as a list, and its comments expect that a second cloud engine could be added.
7. Should users be able to correct transcript text in the app before exporting? Today they can only rename speakers.
8. Is the main user one person on one computer, or a team that needs shared history and settings? Today all data stays on one machine.
9. Does reading files from protected macOS folders (Documents, Desktop, external drives) work in the notarized build? The code marks this as unverified, because ffmpeg runs as a child process and may not inherit the user's file permission.
10. Are YouTube-only URLs and the two-hour limit on YouTube videos the right scope?
