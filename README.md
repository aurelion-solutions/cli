# Aurelion CLI

Aurelion CLI (`al`) is the command line interface for interacting with Aurelion platform services.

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

A command names what it is about, then what to do with it. `--help` works
at every level.

```sh
al app list
al app create --name <name> --code <code> [--required-tags <json>] [--config <json>]
al app update --app-id <uuid> [--name <name>] [--required-tags <json>] [--inactive]
al app delete --app-id <uuid>
al app connectors tags <instance_id> --tags <json>
al workflows list
al workflows run <name> --args '{"<arg>": <value>}'
al workflows runs list --workflow <name> --status failed
al workflows runs again <run_id>
```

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

# Commands

| Command | What it is about |
|---|---|
| `al app` | Applications, their connectors, targets and agents |
| `al auth` | Signing in to backplanes and choosing between them |
| `al workflows` | Workflows and their runs |
| `al inventory`, `al persons`, `al employees`, `al employee-records`, `al nhi` | Who and what has access |
| `al estate` | Infrastructure the connectors found |
| `al policy`, `al sod`, `al scan`, `al findings`, `al feedback` | Policies, checks and what they find |
| `al lake`, `al datalake`, `al inventory-reconcile` | Raw data and bringing it into the inventory |
| `al secrets`, `al llm`, `al logs` | Secret providers, model profiles, the platform's log |

---

# Development

`al` is a thin client built with [Typer](https://typer.tiangolo.com/): the
logic lives in the backplane, reached over its HTTP API.

```sh
uv sync --extra dev
uv run al --help
uv run pytest
```

Each group of commands is a folder of `al/` with a Typer application `app`
in its `cli.py`; `main.py` puts them together. A new group is a new folder
and a line in `main.py`.

---

# License

Apache License 2.0 — see `LICENSE`.
