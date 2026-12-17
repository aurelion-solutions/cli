"""`al workflows runs`: listing, reading, stopping and starting again."""

import json

import pytest
from typer.testing import CliRunner

from conftest import WORKFLOW_RUN as RUN
from main import app

runner = CliRunner()

RUN_ID = RUN["id"]


def test_list_pages_by_the_run_the_last_page_ended_with(backplane) -> None:
    backplane.body = {"items": [RUN], "total": 7, "next": RUN_ID}

    result = runner.invoke(
        app,
        [
            "workflows",
            "runs",
            "list",
            "--workflow",
            "smoke.echo",
            "--status",
            "failed",
            "--status",
            "cancelled",
            "--limit",
            "1",
            "--before",
            RUN_ID,
        ],
    )

    assert result.exit_code == 0
    assert f"next page: --before {RUN_ID}" in result.output
    (request,) = backplane.asked
    assert request.url.path == "/api/v0/workflow-runs"
    assert sorted(request.url.params.multi_items()) == [
        ("before", RUN_ID),
        ("limit", "1"),
        ("status", "cancelled"),
        ("status", "failed"),
        ("workflow", "smoke.echo"),
    ]


def test_get_says_which_step_failed_and_why(backplane) -> None:
    step = {
        "name": "boom",
        "status": "failed",
        "attempt": 2,
        "taken_by": "host-1",
        "started_at": "2026-12-16T10:00:00Z",
        "finished_at": "2026-12-16T10:00:01Z",
        "error": "asked to fail",
    }
    backplane.body = RUN | {"status": "failed", "steps": [step]}

    result = runner.invoke(app, ["workflows", "runs", "get", RUN_ID])

    assert result.exit_code == 0
    assert "boom  failed  attempt=2  taken_by=host-1" in result.output
    assert "asked to fail" in result.output


@pytest.mark.parametrize("verb", ["cancel", "again"])
def test_a_verb_is_sent_to_its_run_with_who_asks(backplane, verb: str) -> None:
    backplane.body = RUN

    result = runner.invoke(app, ["workflows", "runs", verb, RUN_ID])

    assert result.exit_code == 0
    (request,) = backplane.asked
    assert request.url.path == f"/api/v0/workflow-runs/{RUN_ID}/{verb}"
    assert json.loads(request.content) == {"by": "ann"}


def test_cancel_of_a_run_that_is_over_fails(backplane) -> None:
    backplane.status, backplane.body = 409, {"detail": "it is over already"}

    result = runner.invoke(app, ["workflows", "runs", "cancel", RUN_ID])

    assert result.exit_code == 1
    assert "it is over already" in result.output
