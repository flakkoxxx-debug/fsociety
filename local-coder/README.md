# Local Coder

A fully local coding assistant. It runs a locally hosted model and serves a small chat UI
in your browser at `http://127.0.0.1:8765`. The UI supports tool use (read, list and write files,
run commands in a workspace folder) and MCP servers. Nothing is sent to a cloud service.

- **Windows:** uses [Ollama] (`setup_local_coder.bat`).
- **Android (Pixel 9 and similar), via Termux:** uses llama.cpp (`termux/install_termux.sh`). See below.

## Android (Termux)

Untested on a device so far. Expect a slow first build.

1. Install **Termux** from F-Droid (the Play Store build is outdated).
2. Copy this repo onto the phone (for example `git clone` inside Termux).
3. Run `bash local-coder/termux/install_termux.sh`. It builds llama.cpp, downloads the default
   model (about 1.9 GB: Qwen2.5 3B Instruct, abliterated, Q4_K_M, from
   `mradermacher/Qwen2.5-3B-Instruct-abliterated-GGUF`) and starts the app.
4. Open `http://127.0.0.1:8765` in Chrome on the phone.

Later runs: `bash ~/start_local_coder.sh`.

To use a different model, set `MODEL_URL` to a `.gguf` file URL before running the installer.
Larger models (7B and up) load on a Pixel 9 but are slow. The model must support tool calling.

The default model is a general-purpose chat model, not a coding model. It is a conversion of
`huihui-ai/Qwen2.5-3B-Instruct-abliterated`. Check the upstream license before commercial use.
The download URL was checked on Hugging Face, but the model has not been run on a device yet.

## Requirements

- Windows 10 (1803 or later) or Windows 11, with `winget` and `curl` available
- About 6 GB of free disk space for the default model
- 8 GB or more of RAM (or a GPU with 8 GB VRAM) for a comfortable speed

The installer installs Python 3.12 and Ollama with winget if they are missing.

## Install

1. Clone or download this repository.
2. Double-click `local-coder\setup_local_coder.bat`, or run it from Command Prompt.
3. Wait for the model to download. Your browser opens the chat UI when it is ready.

The app is installed to `%USERPROFILE%\LocalCoder`. The model is stored by Ollama.

Run the installer again at any time to update the app files and start it.

## Using it

- Type a request and press Enter (Shift+Enter for a new line).
- `read_file`, `list_dir`, `write_file` and `run_command` work inside
  `%USERPROFILE%\LocalCoder\workspace`.
- `write_file` and `run_command` ask for approval each time. Tick **Auto-approve** to skip the prompt.
  `run_command` is not sandboxed: it runs with your Windows user's permissions, so only auto-approve
  when you trust what the model is doing.

## Adding MCP servers

Copy `mcp.json.example` to `%USERPROFILE%\LocalCoder\mcp.json` and edit it, then restart the app.
MCP tools appear in the sidebar and always ask for approval. Servers started with `npx` need
Node.js, and their first run downloads the package from npm.

## Changing the model

Edit `MODEL` near the top of `setup_local_coder.bat`. The model must support tool calling,
or the tool features will not work. Search for "abliterate" or any other tag on
[ollama.com/search](https://ollama.com/search).

Note: the default tag `huihui_ai/qwen2.5-coder-abliterate:7b` has not been verified against
the Ollama library. If the download fails, check the name and update `MODEL`.

## Troubleshooting

- **Python opens the Microsoft Store:** install Python from python.org and tick "Add to PATH".
- **"Ollama: offline" in the sidebar:** start Ollama from the Start menu, then reload the page.
- **Model download fails:** check the model name (see above).

## Files

| File | Purpose |
| --- | --- |
| `setup_local_coder.bat` | Installer: checks Python and Ollama, pulls the model, copies `app.py`, starts the app |
| `app.py` | Local web server, chat UI, tool handling and MCP client (standard library only) |
| `mcp.json.example` | Example MCP server configuration |

[Ollama]: https://ollama.com
