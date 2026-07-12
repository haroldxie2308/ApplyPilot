from pathlib import Path
from types import SimpleNamespace
import subprocess
import sys

from applypilot import library


def test_apply_one_runs_external_job_without_database(monkeypatch, tmp_path: Path):
    resume_pdf = tmp_path / "resume.pdf"
    resume_pdf.write_bytes(b"%PDF-1.4")
    resume_text = tmp_path / "resume.txt"
    resume_text.write_text("Resume text", encoding="utf-8")
    calls = {}

    monkeypatch.setattr(library.config, "check_tier", lambda required, feature: calls.setdefault("tier", (required, feature)))
    monkeypatch.setattr(library.config, "load_profile", lambda: {"personal": {"full_name": "Candidate"}})
    monkeypatch.setattr(library.config, "ensure_dirs", lambda: calls.setdefault("dirs", True))
    monkeypatch.setattr(library, "get_agent_backend", lambda agent, model=None: SimpleNamespace(name=agent, model=model or "gpt-test"))
    monkeypatch.setattr(library, "launch_chrome", lambda worker_id, port, headless: calls.setdefault("chrome", (worker_id, port, headless)) or object())
    monkeypatch.setattr(library, "cleanup_worker", lambda worker_id, process: calls.setdefault("cleanup", (worker_id, process)))

    def fake_run(job, **kwargs):
        calls["job"] = job
        calls["run"] = kwargs
        return "applied", 321

    monkeypatch.setattr(library, "run_job", fake_run)

    result = library.apply_one(
        url="https://example.com/jobs/1",
        title="Engineer",
        company="Example Co",
        location="Singapore",
        description="Build services.",
        resume_pdf=resume_pdf,
        resume_text=resume_text,
        agent="codex",
        model="gpt-test",
        dry_run=True,
    )

    assert result.success is True
    assert result.duration_ms == 321
    assert calls["job"]["tailored_resume_path"] == str(resume_pdf)
    assert calls["run"]["dry_run"] is True


def test_library_imports_from_a_worker_thread():
    script = """
import threading
errors = []
def load():
    try:
        import applypilot.library
    except Exception as exc:
        errors.append(repr(exc))
thread = threading.Thread(target=load)
thread.start()
thread.join()
assert not errors, errors
"""
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr or result.stdout
