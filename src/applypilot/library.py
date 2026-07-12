"""Public library entry points for embedding ApplyPilot in another application."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from applypilot import config
from applypilot.agent import get_agent_backend
from applypilot.apply.chrome import cdp_available, cleanup_worker, launch_chrome
from applypilot.apply.launcher import BASE_CDP_PORT, run_job


@dataclass(frozen=True)
class ApplyResult:
    """Outcome of one direct ApplyPilot application run."""

    status: str
    duration_ms: int
    url: str
    dry_run: bool

    @property
    def success(self) -> bool:
        return self.status == "applied"


def apply_one(
    *,
    url: str,
    title: str,
    company: str,
    location: str,
    description: str,
    resume_pdf: str | Path,
    resume_text: str | Path,
    agent: str = "codex",
    model: str | None = None,
    dry_run: bool = True,
    headless: bool = False,
    chrome_profile_dir: str | Path | None = None,
    reuse_existing_browser: bool = False,
    cdp_port: int = BASE_CDP_PORT,
    managed_browser_label: str = "managed browser",
) -> ApplyResult:
    """Run ApplyPilot against one externally supplied job.

    The caller provides paired ``.pdf`` and ``.txt`` resume artifacts. ApplyPilot
    keeps responsibility for its own profile, browser lifecycle, agent backend,
    form completion, and optional final submission. ``chrome_profile_dir`` lets
    an embedding application supply a persistent, user-authenticated profile.
    Set ``reuse_existing_browser`` only for a browser already started with the
    matching DevTools port. ``cdp_port`` lets an embedding application keep
    several explicitly managed browser sessions separate. ``managed_browser_label``
    is used only to give the user an actionable connection error.
    """
    resume_pdf = Path(resume_pdf).expanduser().resolve()
    resume_text = Path(resume_text).expanduser().resolve()
    if resume_pdf.suffix.lower() != ".pdf" or not resume_pdf.exists():
        raise FileNotFoundError(f"ApplyPilot requires a resume PDF: {resume_pdf}")
    if resume_text.suffix.lower() != ".txt" or not resume_text.exists():
        raise FileNotFoundError(f"ApplyPilot requires resume text: {resume_text}")
    if resume_pdf.with_suffix(".txt") != resume_text:
        raise ValueError("ApplyPilot resume artifacts must share the same filename stem")

    backend = get_agent_backend(agent, model=model)
    previous_backend = os.environ.get("APPLYPILOT_AGENT")
    os.environ["APPLYPILOT_AGENT"] = backend.name
    try:
        config.check_tier(3, "direct auto-apply")
        config.load_profile()
        config.ensure_dirs()

        port = cdp_port
        job: dict[str, Any] = {
            "url": url,
            "application_url": url,
            "title": title or "Untitled role",
            "site": company or "Unknown company",
            "location": location,
            "full_description": description,
            "fit_score": 10,
            "tailored_resume_path": str(resume_pdf),
            "cover_letter_path": None,
        }

        chrome_process = None
        if reuse_existing_browser:
            if not cdp_available(port):
                raise RuntimeError(
                    f"No controllable {managed_browser_label} session is available on port {port}. "
                    f"Start {managed_browser_label} first, then retry."
                )
        else:
            chrome_process = launch_chrome(
                worker_id=0,
                port=port,
                headless=headless,
                profile_dir=chrome_profile_dir,
            )
        try:
            status, duration_ms = run_job(
                job,
                port=port,
                worker_id=0,
                model=backend.model,
                dry_run=dry_run,
                agent=backend.name,
                require_tailored=True,
            )
        finally:
            if chrome_process is not None:
                cleanup_worker(worker_id=0, process=chrome_process)
    finally:
        if previous_backend is None:
            os.environ.pop("APPLYPILOT_AGENT", None)
        else:
            os.environ["APPLYPILOT_AGENT"] = previous_backend

    return ApplyResult(status=status, duration_ms=duration_ms, url=url, dry_run=dry_run)
