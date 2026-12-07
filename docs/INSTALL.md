# Installing Canon Research

## The one-command install

**Mac or Linux** (Terminal):

```bash
curl -LsSf https://raw.githubusercontent.com/canon-research/canon/main/scripts/install.sh | sh
```

**Windows** (PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/canon-research/canon/main/scripts/install.ps1 | iex"
```

What it does, step by step:

1. Installs [uv](https://docs.astral.sh/uv/), a small open-source tool that manages Python for you, if you don't have it. It lives in your home folder and needs no admin rights.
2. Downloads the latest Canon release from GitHub and installs it, with its own private copy of Python.
3. Adds a launcher: **Canon Research** on your Desktop (Mac: a `.command` file; Windows: a shortcut), or in your applications menu on Linux.
4. Starts Canon and opens it in your browser.

## Starting Canon later

Double-click **Canon Research** on your Desktop, or type `canon` in a terminal. A small window stays open while Canon runs; close it (or press Ctrl+C) to stop Canon. Canon opens at http://127.0.0.1:8000, or the next free port.

On a Mac, the first time you double-click the launcher macOS may ask whether to open it: choose **Open**. If it says the file can't be opened, right-click it and choose **Open**.

## Where your data lives

Everything is in one folder: `Canon Research` in your home folder (`~/Canon Research` on Mac and Linux, `C:\Users\<you>\Canon Research` on Windows). Your library is the file `canon.db` in it. Back up that folder to back up everything. To keep it somewhere else, start Canon with `canon --data /path/to/folder`, or set `CANON_HOME`.

Canon only talks to the internet when you switch on an outside service (OpenAlex, Crossref, Claude…) on the **Settings** page. Set `CANON_OFFLINE=1` to forbid all network use.

## Turning on AI (optional)

Every feature works without AI. To add AI judgments, open **Settings & integrations**:

- **Claude**: paste an API key from console.anthropic.com into the *Claude (Anthropic)* card. Each AI run shows its cost, and long runs ask for a spending cap.
- **A free local model**: install [Ollama](https://ollama.com), run `ollama pull llama3.1:8b`, and that is it: Canon finds a running Ollama by itself and uses the first chat model you have pulled (pick another on the Settings page). Nothing leaves your computer. For semantic search, also run `ollama pull nomic-embed-text` and set *Embeddings for semantic search* to `ollama`.

## Updating

Run the install command again. Your library is kept.

## Uninstalling

```bash
uv tool uninstall canon-research
```

Then delete the launcher and, if you want, the `Canon Research` folder with your library.

## Other ways to run it

- **Docker**: `git clone https://github.com/canon-research/canon && cd canon && docker compose up`, then open http://localhost:8000. Data lives in a Docker volume.
- **From source**: see "Run from source" in the [README](../README.md).
- **For several people**: run Canon on a shared machine with `canon --host 0.0.0.0`, then switch on multi-user mode on the **Members & sharing** page (see [features/collaboration.md](features/collaboration.md)). Put it behind HTTPS if it is reachable from the internet.

## For maintainers: making a release

Push a tag such as `v0.2.0`. The `Release` workflow builds the web app, puts it and the sample corpus inside a Python wheel, smoke-tests the installed app, and publishes a GitHub release. The install scripts always fetch the latest release.
