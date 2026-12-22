"""Scenario: init-records-repo tells the teacher the next steps and refuses the placeholder."""

from __future__ import annotations

import secrets

from sunreeview.cli import main as cli_main


def test_init_records_repo_prints_next_steps_and_refuses_placeholder(tmp_path, capsys):
    """The command tells the teacher what to do next and rejects the OWNER placeholder."""
    owner = "t" + secrets.token_hex(3)
    folder = tmp_path / "records"
    assert cli_main(["ops", "init-records-repo", str(folder), "--records-repo", f"{owner}/r"]) == 0
    out = capsys.readouterr().out
    assert "Actions" in out and "roster.yml" in out and f"{owner}/r" in out
    other = tmp_path / "other"
    assert cli_main(["ops", "init-records-repo", str(other), "--records-repo", "OWNER/NAME"]) == 1
    assert "placeholder" in capsys.readouterr().out
    assert not other.exists()
