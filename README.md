# Aurelion CLI

Aurelion CLI (`al`) is the command line interface for interacting with Aurelion platform services.

It provides a unified interface for multiple platform products such as:

- IGA (Identity Governance & Administration)
- IDP (Identity Provider)
- Future modules such as DCAP, SWG, XDR

The CLI acts as a thin client that communicates with Aurelion backend services over HTTP APIs.

---

# Installation

Each release on [GitHub](https://github.com/aurelion-solutions/cli/releases)
carries `al` ready to run, no Python needed:

| System | Install |
|---|---|
| macOS (Apple Silicon) | `brew install aurelion-solutions/tap/al` |
| Debian, Ubuntu | `sudo apt install ./al_<version>_<amd64\|arm64>.deb` |
| RHEL, Rocky, Fedora | `sudo dnf install ./al-<version>-1.<x86_64\|aarch64>.rpm` |
| Windows | unpack `al-<version>-windows-x86_64.zip`, put the folder on `PATH` |

`SHA256SUMS` beside them holds the checksums.

From a checkout (Python 3.13+, `uv`):

```sh
uv tool install --editable .
```

puts `al` in `~/.local/bin`, running the code of this directory: a change
or a `git pull` needs no new install. For development, `uv sync --extra dev`
and `uv run pytest`.

---

# Basic Usage

The CLI is structured by product and domain.

General command format:

al <product> <domain> <action>

Examples:

al iga applications list  
al idp auth login  
al app create --name <name> --code <code> [--required-tags <json>] [--config <json>]  
al app update --app-id <uuid> [--name <name>] [--required-tags <json>] [--inactive]  
al app delete --app-id <uuid>  
al app connectors tags <instance_id> --tags <json>

---

# Signing In

The backplane answers only a signed-in person. `al auth login <address>`
asks the backplane where to sign in (its issuer, Glyph, from
`/.well-known/oauth-protected-resource`), opens the browser there, and
takes the answer back on a port of `127.0.0.1`. The backplane becomes the
current one: commands talk to it until another is picked.

```sh
al auth login https://backplane.aurelion.test
al auth list                                   # * marks the current one
al auth use https://backplane.aurelion.test    # pick another one signed in to
al auth logout                                 # the current one, or name it
```

The backplanes and their tokens are kept in `~/.config/aurelion/cli.json`
(`$XDG_CONFIG_HOME/aurelion` if set), readable only by its owner, beside
the error log `cli.log`. A token is sent only to the backplane it was
taken for. `--base-url` or `AURELION_API_URL` points one command
elsewhere.

The token lasts as long as Glyph grants it; when it ends, the backplane
answers 401 and `al auth login` is needed again. Certificates are checked
against the system's trusted ones, so a CA trusted there (the test
environment's `aurelion-ca`) is trusted by `al` too.

---

# Command Structure

Example hierarchy:

al  
├── app  
│   ├── create  
│   ├── delete  
│   └── reconcile  
│       └── run  
├── secrets  
│   ├── list  
│   ├── create  
│   ├── get  
│   ├── delete  
│   └── provider  
│       ├── list  
│       ├── create  
│       ├── get  
│       └── delete  
├── iga  
│   └── applications  
│       └── list  
└── idp  
    └── auth  
        └── login  

Each product provides its own command tree.

---

# Architecture

The CLI is built using Typer.

Key principles:

- Thin client — all business logic lives in backend services  
- Plugin architecture — products register their own CLI modules  
- Communication with backend via HTTP APIs  
- Modular command structure

High-level architecture:

CLI (Typer)  
→ API client  
→ Aurelion backend services

---

# Project Structure

Typical project layout:

aurelion-cli/  
├── al/  
│   ├── main.py  
│   ├── client.py  
│   ├── plugins.py  
│   ├── app/  
│   │   └── cli.py  
│   ├── iga/  
│   │   └── cli.py  
│   └── idp/  
│       └── cli.py  
├── pyproject.toml  
└── README.md  

`main.py` loads and registers CLI plugins.

Each product exposes its own Typer application.

---

# Adding a New Product

To add a new product CLI module:

1. Create a directory inside `al/`.

Example:

al/dcap/

2. Create `cli.py` inside it.

3. Expose a Typer application named `app`.

Example:

import typer

app = typer.Typer()

@app.command()
def example():
    print("dcap command")

The plugin loader will automatically register the module.

The command will become available as:

al dcap example

---

# Development

Run CLI locally:

python -m al.main

Example:

python -m al.main iga applications list

---

# Planned Features

- authentication configuration
- environment switching
- CLI profiles
- richer terminal output (tables, progress)
- streaming operations
- administrative platform commands

---

# License

Apache License 2.0 — see `LICENSE`.
