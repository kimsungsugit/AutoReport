from __future__ import annotations

import subprocess

from scripts import setup_portal


def test_set_env_updates_in_place_and_appends(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("JIRA_URL=https://jira\n# comment\nPORTAL_URL=old\n", encoding="utf-8")
    monkeypatch.setattr(setup_portal, "ENV_PATH", env)
    setup_portal.set_env({"PORTAL_URL": "https://new.workers.dev", "PORTAL_PC_SECRET": "abc"})
    text = env.read_text(encoding="utf-8")
    assert "PORTAL_URL=https://new.workers.dev" in text and "PORTAL_URL=old" not in text
    assert text.count("PORTAL_PC_SECRET=abc") == 1 and text.startswith("JIRA_URL=https://jira\n")
    assert setup_portal.read_env()["PORTAL_PC_SECRET"] == "abc"


def test_ensure_database_writes_created_id(tmp_path, monkeypatch):
    toml = tmp_path / "wrangler.toml"
    toml.write_text(f'database_id = "{setup_portal.PLACEHOLDER_ID}"\n', encoding="utf-8")
    monkeypatch.setattr(setup_portal, "WRANGLER_TOML", toml)
    new_id = "1234abcd-0000-4000-8000-0123456789ab"

    def fake(args, capture=True, input_text=None):
        if args[:2] == ["d1", "list"]:
            return subprocess.CompletedProcess(args, 0, "[]", "")
        return subprocess.CompletedProcess(args, 0, f'Created\n"database_id": "{new_id}"\n', "")

    monkeypatch.setattr(setup_portal, "wrangler", fake)
    assert setup_portal.ensure_database() is True
    assert new_id in toml.read_text(encoding="utf-8")


def test_secrets_generated_once(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("", encoding="utf-8")
    monkeypatch.setattr(setup_portal, "ENV_PATH", env)
    first = setup_portal.ensure_secrets_in_env()
    second = setup_portal.ensure_secrets_in_env()
    assert first["PORTAL_PC_SECRET"] == second["PORTAL_PC_SECRET"] and len(first["PORTAL_SIGNING_SECRET"]) >= 40
