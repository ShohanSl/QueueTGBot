from __future__ import annotations

import os
import subprocess

import queue_tg_bot.sleep_manager as sleep_manager


def test_finalize_run_does_not_suspend_when_disabled(monkeypatch) -> None:
    def _fail(*args, **kwargs):  # pragma: no cover
        raise AssertionError("subprocess.run should not be called")

    monkeypatch.setattr(sleep_manager.shutil, "which", lambda _: "/usr/bin/systemctl")
    monkeypatch.setattr(sleep_manager.subprocess, "run", _fail)

    sleep_manager.finalize_run(sleep_enabled=False)


def test_finalize_run_requests_suspend_when_enabled(monkeypatch) -> None:
    monkeypatch.setenv("SLEEP_TARGET", "suspend")
    monkeypatch.setattr(sleep_manager.shutil, "which", lambda _: "/usr/bin/systemctl")
    monkeypatch.setattr(sleep_manager.os, "geteuid", lambda: 0)

    called: list[list[str]] = []

    def _fake_run(args, **kwargs):
        called.append(list(args))
        return subprocess.CompletedProcess(args=args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(sleep_manager.subprocess, "run", _fake_run)

    sleep_manager.finalize_run(sleep_enabled=True)

    assert called == [["/usr/bin/systemctl", "suspend"]]


def test_finalize_run_falls_back_to_suspend_on_unknown_target(monkeypatch) -> None:
    monkeypatch.setenv("SLEEP_TARGET", "unknown-action")
    monkeypatch.setattr(sleep_manager.shutil, "which", lambda _: "/usr/bin/systemctl")
    monkeypatch.setattr(sleep_manager.os, "geteuid", lambda: 0)

    called: list[list[str]] = []

    def _fake_run(args, **kwargs):
        called.append(list(args))
        return subprocess.CompletedProcess(args=args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(sleep_manager.subprocess, "run", _fake_run)

    sleep_manager.finalize_run(sleep_enabled=True)

    assert called == [["/usr/bin/systemctl", "suspend"]]
