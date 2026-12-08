# Local AI — your own AI on a Mac, no cloud

A Mac app for Apple Silicon: chat, photos, voice, image generation and editing, a coding agent, Telegram bots,
and access from your phone. **Everything runs on your computer.** Your chats, photos and files never leave it;
only 🌐 web search goes online, and only when you turn it on.

Built for a **MacBook / Mac mini / iMac with M1 and 16 GB of RAM** (faster on M2–M5).
The interface is in English and Ukrainian (one button to switch).

<p align="center">
  <img src="docs/screenshots/models.jpg" width="49%" alt="Models: what is installed, what is in memory">
  <img src="docs/screenshots/statistics.jpg" width="49%" alt="Statistics: tokens, compute time and cloud cost saved">
</p>
<p align="center">
  <img src="docs/screenshots/help.jpg" width="70%" alt="Built-in help with a cheat sheet of what to type">
</p>

## For businesses

**Want an AI assistant for your store — without sending customer data to someone else's cloud?**
I set up assistants like this one around your data and your workflow: answers from your own documents and
price lists, reading photos and PDFs (invoices, labels, receipts), product images, and a Telegram bot that
replies for you. It runs on a regular Mac — no servers, no monthly API bills.

👉 [Email me](mailto:samokyshyn.yurii@gmail.com) · [More of my work](https://github.com/samokyshynyurii-hub) ·
I also build [shipping automation](https://github.com/samokyshynyurii-hub/shipbot-demo) for online stores.

## What it can do

| | Feature | Model |
|---|---|---|
| 💬 | Chat in English and Ukrainian; understands photos and documents | Gemma 4 12B (MLX) |
| 👨‍💻 | Code; the **Pi** agent writes programs and games by itself in a sandbox (only inside the `File` folder) | Qwen 3.5 9B (32K context) |
| 🎨 | Draws and edits pictures («draw…», «replace the background…»), ~1–2 min | FLUX.2 klein 4B (Q8) |
| ✨ | «High quality» mode — slower but better, ~3–5 min *(optional)* | FLUX.3 klein (Q6) |
| ✂️ | Remove background · 4× upscale | BiRefNet · Real-ESRGAN x4 |
| 🎤 | Dictation and voice messages | Whisper large-v3-turbo |
| 📚 | Knowledge bases from your documents | bge-m3 |
| 🖥 | Computer control: clicks and types to do a task for you *(optional)* | UI-TARS 1.5 7B |
| 🧊 | 3D model from a picture, for games *(optional)* | Hunyuan3D-2mini |
| ✈️ | Telegram bots: friends write, the bot answers and draws (several bots, allowed people) | Gemma 4 + FLUX.2 |
| 🔗 | Connections: chat from your phone, share models between Macs, from anywhere via Tailscale | — |

**Auto** mode picks the model for you: questions → Gemma, code → Qwen, «draw» → FLUX, «do it yourself» → Pi.
Models are loaded and unloaded in turn so everything fits into 16 GB.

## Requirements

- Apple Silicon Mac (M1 or newer), **16 GB** RAM, macOS 13+
- Free disk space: **~45 GB** (base), up to **~75 GB** with all optional parts
- Internet only during installation

## Install

**The easy way — one file.** Download **`Local-AI-Installer.dmg`** from
[Releases](../../releases/latest), open it and double-click **Install Local AI**. Pick the language and the
optional parts, press **Install** and wait (30 minutes to a few hours, depending on your connection — the Mac
won't sleep meanwhile). If anything is interrupted, open the installer again: it resumes where it stopped.
No developer tools are needed.

> macOS may say the app «cannot be verified», because it is not signed with a paid Apple certificate.
> macOS 15+: try to open it once, then **System Settings → Privacy & Security → Open Anyway**.
> macOS 13–14: right-click **Install Local AI → Open → Open**.

**From the terminal** (needs Xcode Command Line Tools: `xcode-select --install`):

```bash
git clone https://github.com/samokyshynyurii-hub/local-ai-mac.git ~/"Local AI"
cd ~/"Local AI"
./install.sh              # base: chat, photos, voice, drawing, Pi, Telegram
./install.sh --all        # + FLUX.3 «high quality», computer control, 3D
```

Optional parts one by one: `--with-flux3`, `--with-computer`, `--with-3d`. Ukrainian interface:
`--ukrainian`. Safe to re-run: finished parts are skipped, interrupted downloads resume.

To build the installer yourself: `setup/make_dmg.sh` → `dist/Local-AI-Installer.dmg` (attach it to a Release).

Then open **Local AI** on your Desktop. The folder must stay at `~/Local AI`.

> If macOS won't open the app: right-click → Open → Open.
> For computer control, allow Local AI in System Settings → Privacy & Security → Accessibility and Screen Recording.

## Using it

Toolbar buttons (hover to see what each one does):

- **Dictation** — speak, the text appears in the message box; say «send» to send it.
- **Models** — what is installed and what is in memory (⏏ to unload), search and download new models with a
  «will it fit?» check, a server for other apps (OpenAI/Anthropic-compatible) and Claude Code on a local model,
  and **Connections** (below).
- **Telegram** — conversations of your bots; connect a bot (token from @BotFather), owner and allowed people.
- **Help** with a cheat sheet of what to type, **Statistics**, **Diagnostics** (checks and repairs itself),
  **Files**, **Update** (with backup and automatic rollback).

## 🔗 Connections (phone, another Mac, anywhere)

In **Models → Connections**:

- **Chat from your phone** — scan the QR code; Local AI opens in the phone's browser (same Wi-Fi).
- **My models for others** — another computer (its Local AI, Claude Code, VS Code, any OpenAI-API app) uses this
  Mac's models. Chat only: nobody can download or delete models remotely.
- **Models from another Mac** — add its address and key; its models appear in your model list.
- **From anywhere** — install [Tailscale](https://tailscale.com) on your devices; Local AI shows addresses that work
  everywhere, encrypted.

Everything is off by default and works only with your access key.

## Privacy

- Ollama runs with a «lock»: it cannot reach the internet (no telemetry, no «recommendations»). New models are
  downloaded by a separate temporary Ollama that stops right after.
- Open WebUI and ComfyUI: telemetry and update checks are off; models work offline.
- Pi runs in a macOS sandbox: it can write only to `~/Local AI/File`, network is local only.
- Your data lives in `~/Local AI/data` (chats, memories), results in `~/Local AI/File`.
  «Read Me → Delete personal data» removes everything personal; models and settings stay.

## Built with

[Ollama](https://github.com/ollama/ollama) · [Open WebUI](https://github.com/open-webui/open-webui) ·
[ComfyUI](https://github.com/comfyanonymous/ComfyUI) + [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) ·
[Pi coding agent](https://pi.dev) · [Ursina](https://www.ursinaengine.org) · [aiohttp](https://github.com/aio-libs/aiohttp).
Models are downloaded from their authors' pages (Hugging Face, ollama.com) and are not stored in this repository.
Each model has its own license — check the model page before using results commercially.

## How it works

Everything is glued together by one router ([`router/auto_router.py`](router/auto_router.py)), which Open WebUI
loads as a «function» and shows as the **Auto** model. For every message it decides who should answer:

```
message ──► «do it yourself», «make a game» ──► Pi agent in a sandbox (big tasks: Gemma plans, Pi builds step by step)
        ├─► «open Chrome and…» ─────────► UI-TARS computer control
        ├─► «remove background», «upscale» ──► BiRefNet / Real-ESRGAN (ComfyUI)
        ├─► «draw…», «replace the sky…» ──► asks «fast or quality?» ──► FLUX.2 / FLUX.3 (ComfyUI)
        ├─► unclear, but about a picture ─► a short Gemma call classifies the intent (JSON)
        ├─► a photo with a question ─────► Gemma 4 (vision)
        ├─► code words or code patterns ──► Qwen 3.5 (code)
        └─► everything else ─────────────► Gemma 4 (chat, documents)
```

Cheap keyword and regex checks come first, so most messages are routed instantly; the model-based classifier
runs only for the ambiguous ones.

**Fitting into 16 GB.** A language model takes 7–10 GB and FLUX up to 13 GB, so they can never be in memory
together. [`router/gpu_guard.py`](router/gpu_guard.py) is a small queue that the router and the Telegram bot
share: while ComfyUI is drawing, nothing loads an Ollama model, and a watchdog unloads anything that slipped in;
while the Pi agent is working, drawing waits until it finishes (a PID flag file that ignores dead processes);
before drawing, Ollama models are unloaded and the router waits until Ollama reports that nothing is loaded.

**Tests.** `python3 -m unittest discover -s tests -v` checks the routing decisions and the memory queue, with no
dependencies to install.

## Layout

```
app/        the app (Swift), start/stop, Telegram, Models window, connections, statistics, diagnostics, updates
router/     the «brain» of the modes: Auto, Agent, Pi, drawing, computer control (an Open WebUI function)
bin/pi/     Pi agent settings and tools (sandbox, game checks, textures, sounds)
setup/      Open WebUI settings template, FLUX.3 and UI-TARS helper scripts
Read Me/    cheat sheet and handy commands
tests/      unit tests for the router and the memory queue
```

Code comments are mostly in Ukrainian; all user-facing text is available in English.

## License

The code in this repository is [MIT](LICENSE). Third-party tools and models it installs keep their own licenses.
