from pathlib import Path
from types import SimpleNamespace
import subprocess
import sys

from applypilot import library
from applypilot.apply import launcher
from applypilot.apply import prompt
from applypilot.apply import chrome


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
    monkeypatch.setattr(
        library,
        "launch_chrome",
        lambda worker_id, port, headless, profile_dir=None: calls.setdefault(
            "chrome", (worker_id, port, headless, profile_dir)
        ) or object(),
    )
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


def test_apply_one_passes_persistent_chrome_profile(monkeypatch, tmp_path: Path):
    resume_pdf = tmp_path / "resume.pdf"
    resume_pdf.write_bytes(b"%PDF-1.4")
    resume_text = tmp_path / "resume.txt"
    resume_text.write_text("Resume text", encoding="utf-8")
    profile = tmp_path / "linkedin-profile"
    calls = {}

    monkeypatch.setattr(library.config, "check_tier", lambda *_: None)
    monkeypatch.setattr(library.config, "load_profile", lambda: {})
    monkeypatch.setattr(library.config, "ensure_dirs", lambda: None)
    monkeypatch.setattr(library, "get_agent_backend", lambda *_args, **_kwargs: SimpleNamespace(name="codex", model="gpt-test"))
    monkeypatch.setattr(library, "launch_chrome", lambda **kwargs: calls.setdefault("chrome", kwargs) or object())
    monkeypatch.setattr(library, "cleanup_worker", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(library, "run_job", lambda *_args, **_kwargs: ("applied", 1))

    library.apply_one(
        url="https://www.linkedin.com/jobs/view/1",
        title="Engineer",
        company="Example Co",
        location="Singapore",
        description="Build services.",
        resume_pdf=resume_pdf,
        resume_text=resume_text,
        chrome_profile_dir=profile,
    )

    assert calls["chrome"]["profile_dir"] == profile


def test_apply_one_reuses_existing_browser_without_launching(monkeypatch, tmp_path: Path):
    resume_pdf = tmp_path / "resume.pdf"
    resume_pdf.write_bytes(b"%PDF-1.4")
    resume_text = tmp_path / "resume.txt"
    resume_text.write_text("Resume text", encoding="utf-8")
    calls = {}

    monkeypatch.setattr(library.config, "check_tier", lambda *_: None)
    monkeypatch.setattr(library.config, "load_profile", lambda: {})
    monkeypatch.setattr(library.config, "ensure_dirs", lambda: None)
    monkeypatch.setattr(library, "get_agent_backend", lambda *_args, **_kwargs: SimpleNamespace(name="codex", model="gpt-test"))
    monkeypatch.setattr(library, "cdp_available", lambda port: calls.setdefault("port", port) == 9222)
    monkeypatch.setattr(library, "launch_chrome", lambda **_kwargs: (_ for _ in ()).throw(AssertionError("should not launch")))
    monkeypatch.setattr(library, "run_job", lambda *_args, **_kwargs: ("applied", 1))

    library.apply_one(
        url="https://www.linkedin.com/jobs/view/1",
        title="Engineer",
        company="Example Co",
        location="Singapore",
        description="Build services.",
        resume_pdf=resume_pdf,
        resume_text=resume_text,
        reuse_existing_browser=True,
    )

    assert calls["port"] == 9222


def test_apply_one_uses_requested_devtools_port(monkeypatch, tmp_path: Path):
    resume_pdf = tmp_path / "resume.pdf"
    resume_pdf.write_bytes(b"%PDF-1.4")
    resume_text = tmp_path / "resume.txt"
    resume_text.write_text("Resume text", encoding="utf-8")
    calls = {}

    monkeypatch.setattr(library.config, "check_tier", lambda *_: None)
    monkeypatch.setattr(library.config, "load_profile", lambda: {})
    monkeypatch.setattr(library.config, "ensure_dirs", lambda: None)
    monkeypatch.setattr(library, "get_agent_backend", lambda *_args, **_kwargs: SimpleNamespace(name="codex", model="gpt-test"))
    monkeypatch.setattr(library, "cdp_available", lambda port: calls.setdefault("cdp", port) == 9223)
    def fake_run(_job, **kwargs):
        calls["run"] = kwargs
        return "applied", 1

    monkeypatch.setattr(library, "run_job", fake_run)

    library.apply_one(
        url="https://www.linkedin.com/jobs/view/1",
        title="Engineer",
        company="Example Co",
        location="Singapore",
        description="Build services.",
        resume_pdf=resume_pdf,
        resume_text=resume_text,
        reuse_existing_browser=True,
        cdp_port=9223,
    )

    assert calls["cdp"] == 9223
    assert calls["run"]["port"] == 9223


def test_existing_browser_error_names_requested_session(monkeypatch, tmp_path: Path):
    resume_pdf = tmp_path / "resume.pdf"
    resume_pdf.write_bytes(b"%PDF-1.4")
    resume_text = tmp_path / "resume.txt"
    resume_text.write_text("Resume text", encoding="utf-8")

    monkeypatch.setattr(library.config, "check_tier", lambda *_: None)
    monkeypatch.setattr(library.config, "load_profile", lambda: {})
    monkeypatch.setattr(library.config, "ensure_dirs", lambda: None)
    monkeypatch.setattr(library, "get_agent_backend", lambda *_args, **_kwargs: SimpleNamespace(name="codex", model="gpt-test"))
    monkeypatch.setattr(library, "cdp_available", lambda _port: False)

    try:
        library.apply_one(
            url="https://example.com/jobs/1",
            title="Engineer",
            company="Example Co",
            location="Singapore",
            description="Build services.",
            resume_pdf=resume_pdf,
            resume_text=resume_text,
            reuse_existing_browser=True,
            cdp_port=9223,
            managed_browser_label="Managed system Chrome",
        )
    except RuntimeError as exc:
        assert "Managed system Chrome" in str(exc)
        assert "9223" in str(exc)
    else:
        raise AssertionError("expected an unavailable browser error")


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


def test_tailored_resume_uses_pdf_for_upload(tmp_path: Path):
    resume_pdf = tmp_path / "resume.pdf"
    resume_pdf.write_bytes(b"%PDF-1.4")
    resume_text = tmp_path / "resume.txt"
    resume_text.write_text("Resume text", encoding="utf-8")

    text, upload_path, label = launcher._resolve_resume_artifacts(
        {"title": "Engineer", "tailored_resume_path": str(resume_pdf)},
        require_tailored=True,
    )

    assert text == "Resume text"
    assert upload_path == resume_pdf
    assert label == "tailored resume"


def test_prompt_requires_manual_captcha_handoff():
    section = prompt._build_captcha_section()

    assert "Do NOT attempt to bypass" in section
    assert "RESULT:CAPTCHA" in section
    assert "CapSolver" not in section


def test_result_parser_uses_final_marker():
    output = "Plan: RESULT:APPLIED\nFinal assessment: RESULT:LOGIN_ISSUE"

    assert launcher._last_result_marker(output) == "LOGIN_ISSUE"


def test_full_prompt_allows_configured_employer_account_registration(monkeypatch, tmp_path: Path):
    profile = {
        "personal": {
            "full_name": "Candidate Name",
            "email": "candidate@example.com",
            "password": "not-a-real-password",
            "phone": "123",
            "city": "Singapore",
        },
        "work_authorization": {},
        "compensation": {"salary_expectation": "100000"},
        "experience": {},
        "availability": {},
        "eeo_voluntary": {},
    }
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(prompt.config, "load_profile", lambda: profile)
    monkeypatch.setattr(prompt.config, "load_search_config", lambda: {})
    built = prompt.build_prompt(
        job={"url": "https://example.com/job", "title": "Engineer", "site": "Example", "fit_score": 10},
        resume_text="Resume",
        resume_source_path=resume,
        resume_label="tailored resume",
        dry_run=True,
    )

    assert "register with the configured employer email and password" in built
    assert "Employer ATS email: candidate@example.com" in built
    assert "Employer ATS password: not-a-real-password" in built
    assert "Do not create accounts on SSO providers" in built


def test_full_prompt_disables_registration_without_password(monkeypatch, tmp_path: Path):
    profile = {
        "personal": {"full_name": "Candidate Name", "email": "candidate@example.com", "phone": "123", "city": "Singapore"},
        "work_authorization": {},
        "compensation": {"salary_expectation": "100000"},
        "experience": {},
        "availability": {},
        "eeo_voluntary": {},
    }
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(prompt.config, "load_profile", lambda: profile)
    monkeypatch.setattr(prompt.config, "load_search_config", lambda: {})
    built = prompt.build_prompt(
        job={"url": "https://example.com/job", "title": "Engineer", "site": "Example", "fit_score": 10},
        resume_text="Resume",
        resume_source_path=resume,
        resume_label="tailored resume",
        dry_run=True,
    )

    assert "No employer account password is configured" in built


def test_cleanup_only_kills_tracked_chrome(monkeypatch):
    class Process:
        pid = 123

        def poll(self):
            return None

    tracked = Process()
    monkeypatch.setattr(chrome, "_chrome_procs", {0: tracked})
    killed = []
    monkeypatch.setattr(chrome, "_kill_process_tree", lambda pid: killed.append(pid))

    chrome.cleanup_on_exit()

    assert killed == [123]
