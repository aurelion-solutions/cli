"""`al workflows`: what there is, and starting a run."""

import json

import pytest
from typer.testing import CliRunner

from conftest import WORKFLOW_RUN as RUN
from main import app

runner = CliRunner()

BROKEN = {
    "name": "baseline.check",
    "version": 0,
    "cartridge": "products.atlas",
    "file": "atlas/workflows/baseline.check.yaml",
    "products": ["atlas"],
    "triggers": [],
    "steps": 0,
    "problem": "not a workflow: it has no steps",
    "last_run": None,
}


def test_list_says_what_keeps_a_workflow_from_running(backplane) -> None:
    backplane.body = {"items": [BROKEN]}

    result = runner.invoke(app, ["workflows", "list"])

    assert result.exit_code == 0
    assert "baseline.check" in result.output
    assert "problem: not a workflow: it has no steps" in result.output


def test_show_takes_a_workflow_whose_file_does_not_read(backplane) -> None:
    backplane.body = BROKEN | {"definition": None, "body": "workflow: {}"}

    result = runner.invoke(app, ["workflows", "show", "baseline.check"])

    assert result.exit_code == 0
    assert "it has no steps" in result.output


def test_show_says_where_each_step_leads(backplane) -> None:
    call = {"type": "call", "engine": "noop", "action": "echo"}
    backplane.body = BROKEN | {
        "problem": "",
        "body": "",
        "definition": {
            "steps": [
                call
                | {
                    "name": "compare",
                    "next": [
                        {"to": "ask", "on": "if", "if": "${args.found}"},
                        {"to": "clear", "on": "else"},
                    ],
                },
                {
                    "name": "ask",
                    "type": "wait_for_event",
                    "event": "drift.accepted",
                    "next": [{"to": "clear", "on": "always"}],
                },
                call | {"name": "clear", "next": []},
            ]
        },
    }

    result = runner.invoke(app, ["workflows", "show", "baseline.check"])

    assert (
        "compare  noop.echo  -> ask (if ${args.found}), clear (else)" in result.output
    )
    assert "ask  waits for drift.accepted  -> clear\n" in result.output


def test_run_sends_the_args_and_who_asks(backplane) -> None:
    backplane.status, backplane.body = 201, RUN

    result = runner.invoke(
        app, ["workflows", "run", "smoke.echo", "--args", '{"foo": 1}']
    )

    assert result.exit_code == 0
    assert RUN["id"] in result.output
    (request,) = backplane.asked
    assert (request.method, request.url.path) == (
        "POST",
        "/api/v0/workflows/smoke.echo/runs",
    )
    assert json.loads(request.content) == {"args": {"foo": 1}, "by": "ann"}


@pytest.mark.parametrize("args", ["not-json", "[1, 2]"])
def test_run_asks_nothing_when_args_are_no_json_object(backplane, args: str) -> None:
    result = runner.invoke(app, ["workflows", "run", "smoke.echo", "--args", args])

    assert result.exit_code == 2
    assert "Invalid --args JSON" in result.output
    assert backplane.asked == []


@pytest.mark.parametrize(
    ("status", "detail", "said"),
    [
        (400, "does not fit: text is required", "text is required"),
        (404, "not found", "No workflow 'smoke.echo'"),
        (422, "the workflow cannot be run: no such action", "no such action"),
    ],
)
def test_run_says_why_it_did_not_start(
    backplane, status: int, detail: str, said: str
) -> None:
    backplane.status, backplane.body = status, {"detail": detail}

    result = runner.invoke(app, ["workflows", "run", "smoke.echo"])

    assert result.exit_code == 1
    assert said in result.output
