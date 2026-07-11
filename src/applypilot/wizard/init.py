"""ApplyPilot first-time setup wizard.

Interactive flow that creates ~/.applypilot/ with:
  - resume.txt (and optionally resume.pdf)
  - profile.json
  - searches.yaml
  - .env (LLM provider configuration)
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt

from applypilot.config import (
    APP_DIR,
    ENV_PATH,
    PROFILE_PATH,
    RESUME_PATH,
    RESUME_PDF_PATH,
    RESUME_TEX_PATH,
    SEARCH_CONFIG_PATH,
    ensure_dirs,
)
from applypilot.resume import ingest_resume_source

console = Console()


def _load_existing_profile() -> dict:
    """Load the existing profile if present."""
    if not PROFILE_PATH.exists():
        return {}
    try:
        return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _load_existing_search_config() -> dict:
    """Load the existing search config if present."""
    if not SEARCH_CONFIG_PATH.exists():
        return {}
    try:
        import yaml

        return yaml.safe_load(SEARCH_CONFIG_PATH.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _load_existing_env() -> dict[str, str]:
    """Parse the current .env file into a simple key/value mapping."""
    env: dict[str, str] = {}
    if not ENV_PATH.exists():
        return env

    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip()
    return env


def _set_env_var(key: str, value: str) -> None:
    """Create or update a key in ~/.applypilot/.env."""
    lines: list[str] = []
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                lines.append(line)
                continue
            if line.split("=", 1)[0].strip() == key:
                continue
            lines.append(line)
    lines.append(f"{key}={value}")
    ENV_PATH.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Resume
# ---------------------------------------------------------------------------

def _setup_resume() -> None:
    """Prompt for resume file and copy into APP_DIR."""
    console.print(Panel(
        "[bold]Step 1: Resume[/bold]\n"
        "Point to your master resume file (.txt, .pdf, or .tex).\n"
        "LaTeX resumes will be copied, converted to text for AI stages, and compiled to PDF when possible."
    ))

    if RESUME_PATH.exists() or RESUME_PDF_PATH.exists() or RESUME_TEX_PATH.exists():
        if Confirm.ask("Keep existing resume files and skip this step?", default=True):
            console.print("[green]Keeping existing resume files.[/green]")
            return

    while True:
        path_str = Prompt.ask("Resume file path")
        src = Path(path_str.strip().strip('"').strip("'")).expanduser().resolve()

        if not src.exists():
            console.print(f"[red]File not found:[/red] {src}")
            continue

        suffix = src.suffix.lower()
        if suffix not in (".txt", ".pdf", ".tex"):
            console.print("[red]Unsupported format.[/red] Provide a .txt, .pdf, or .tex file.")
            continue

        if suffix == ".pdf":
            shutil.copy2(src, RESUME_PDF_PATH)
            console.print(f"[green]Copied to {RESUME_PDF_PATH}[/green]")

            # Also ask for a plain-text version for LLM consumption
            txt_path_str = Prompt.ask(
                "Plain-text version of your resume (.txt)",
                default="",
            )
            if txt_path_str.strip():
                txt_src = Path(txt_path_str.strip().strip('"').strip("'")).expanduser().resolve()
                if txt_src.exists():
                    shutil.copy2(txt_src, RESUME_PATH)
                    console.print(f"[green]Copied to {RESUME_PATH}[/green]")
                else:
                    console.print("[yellow]File not found, skipping plain-text copy.[/yellow]")
        else:
            artifacts = ingest_resume_source(src)
            for label, path in artifacts.items():
                console.print(f"[green]Created {label.replace('_', ' ')}:[/green] {path}")
            if suffix == ".tex" and RESUME_PDF_PATH.exists():
                console.print(f"[green]Compiled LaTeX resume to:[/green] {RESUME_PDF_PATH}")
            elif suffix == ".tex":
                console.print("[yellow]LaTeX source copied, but PDF compilation was skipped or failed.[/yellow]")
        break


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

def _setup_profile() -> dict:
    """Walk through profile questions and return a nested profile dict."""
    console.print(Panel("[bold]Step 2: Profile[/bold]\nTell ApplyPilot about yourself. This powers scoring, tailoring, and auto-fill."))

    existing = _load_existing_profile()
    profile: dict = dict(existing)

    personal_existing = existing.get("personal", {})
    work_auth_existing = existing.get("work_authorization", {})
    compensation_existing = existing.get("compensation", {})
    experience_existing = existing.get("experience", {})
    skills_existing = existing.get("skills_boundary", {})
    resume_facts_existing = existing.get("resume_facts", {})
    availability_existing = existing.get("availability", {})

    # -- Personal --
    console.print("\n[bold cyan]Personal Information[/bold cyan]")
    full_name = Prompt.ask("Full name", default=personal_existing.get("full_name", ""))
    profile["personal"] = {
        "full_name": full_name,
        "preferred_name": Prompt.ask("Preferred/nickname (leave blank to use first name)", default=personal_existing.get("preferred_name", "")),
        "email": Prompt.ask("Email address", default=personal_existing.get("email", "")),
        "phone": Prompt.ask("Phone number", default=personal_existing.get("phone", "")),
        "city": Prompt.ask("City", default=personal_existing.get("city", "")),
        "province_state": Prompt.ask("Province/State (e.g. Ontario, California)", default=personal_existing.get("province_state", "")),
        "country": Prompt.ask("Country", default=personal_existing.get("country", "")),
        "postal_code": Prompt.ask("Postal/ZIP code", default=personal_existing.get("postal_code", "")),
        "address": Prompt.ask("Street address (optional, used for form auto-fill)", default=personal_existing.get("address", "")),
        "linkedin_url": Prompt.ask("LinkedIn URL", default=personal_existing.get("linkedin_url", "")),
        "github_url": Prompt.ask("GitHub URL (optional)", default=personal_existing.get("github_url", "")),
        "portfolio_url": Prompt.ask("Portfolio URL (optional)", default=personal_existing.get("portfolio_url", "")),
        "website_url": Prompt.ask("Personal website URL (optional)", default=personal_existing.get("website_url", "")),
        "password": Prompt.ask("Job site password (used for login walls during auto-apply)", password=True, default=personal_existing.get("password", "")),
    }

    # -- Work Authorization --
    console.print("\n[bold cyan]Work Authorization[/bold cyan]")
    profile["work_authorization"] = {
        "legally_authorized_to_work": Confirm.ask(
            "Are you legally authorized to work in your target country?",
            default=bool(work_auth_existing.get("legally_authorized_to_work", False)),
        ),
        "require_sponsorship": Confirm.ask(
            "Will you now or in the future need sponsorship?",
            default=bool(work_auth_existing.get("require_sponsorship", False)),
        ),
        "work_permit_type": Prompt.ask(
            "Work permit type (e.g. Citizen, PR, Open Work Permit — leave blank if N/A)",
            default=work_auth_existing.get("work_permit_type", ""),
        ),
    }

    # -- Compensation --
    console.print("\n[bold cyan]Compensation[/bold cyan]")
    salary = Prompt.ask("Expected annual salary (number)", default=compensation_existing.get("salary_expectation", ""))
    salary_currency = Prompt.ask("Currency", default=compensation_existing.get("salary_currency", "USD"))
    salary_range_default = ""
    if compensation_existing.get("salary_range_min") or compensation_existing.get("salary_range_max"):
        salary_range_default = f"{compensation_existing.get('salary_range_min', '')}-{compensation_existing.get('salary_range_max', '')}".strip("-")
    salary_range = Prompt.ask("Acceptable range (e.g. 80000-120000)", default=salary_range_default)
    range_parts = salary_range.split("-") if "-" in salary_range else [salary, salary]
    profile["compensation"] = {
        "salary_expectation": salary,
        "salary_currency": salary_currency,
        "salary_range_min": range_parts[0].strip(),
        "salary_range_max": range_parts[1].strip() if len(range_parts) > 1 else range_parts[0].strip(),
    }

    # -- Experience --
    console.print("\n[bold cyan]Experience[/bold cyan]")
    current_title = Prompt.ask("Current/most recent job title", default=experience_existing.get("current_title", ""))
    target_role = Prompt.ask(
        "Target role (what you're applying for, e.g. 'Senior Backend Engineer')",
        default=experience_existing.get("target_role", current_title),
    )
    profile["experience"] = {
        "years_of_experience_total": Prompt.ask("Years of professional experience", default=experience_existing.get("years_of_experience_total", "")),
        "education_level": Prompt.ask("Highest education (e.g. Bachelor's, Master's, PhD, Self-taught)", default=experience_existing.get("education_level", "")),
        "current_title": current_title,
        "target_role": target_role,
    }

    # -- Skills Boundary --
    console.print("\n[bold cyan]Skills[/bold cyan] (comma-separated)")
    langs = Prompt.ask(
        "Programming languages",
        default=", ".join(skills_existing.get("programming_languages", [])),
    )
    frameworks = Prompt.ask(
        "Frameworks & libraries",
        default=", ".join(skills_existing.get("frameworks", [])),
    )
    tools = Prompt.ask(
        "Tools & platforms (e.g. Docker, AWS, Git)",
        default=", ".join(skills_existing.get("tools", [])),
    )
    profile["skills_boundary"] = {
        "programming_languages": [s.strip() for s in langs.split(",") if s.strip()],
        "frameworks": [s.strip() for s in frameworks.split(",") if s.strip()],
        "tools": [s.strip() for s in tools.split(",") if s.strip()],
    }

    # -- Resume Facts (preserved truths for tailoring) --
    console.print("\n[bold cyan]Resume Facts[/bold cyan]")
    console.print("[dim]These are preserved exactly during resume tailoring — the AI will never change them.[/dim]")
    companies = Prompt.ask(
        "Companies to always keep (comma-separated)",
        default=", ".join(resume_facts_existing.get("preserved_companies", [])),
    )
    projects = Prompt.ask(
        "Projects to always keep (comma-separated)",
        default=", ".join(resume_facts_existing.get("preserved_projects", [])),
    )
    school = Prompt.ask("School name(s) to preserve", default=resume_facts_existing.get("preserved_school", ""))
    metrics = Prompt.ask(
        "Real metrics to preserve (e.g. '99.9% uptime, 50k users')",
        default=", ".join(resume_facts_existing.get("real_metrics", [])),
    )
    profile["resume_facts"] = {
        "preserved_companies": [s.strip() for s in companies.split(",") if s.strip()],
        "preserved_projects": [s.strip() for s in projects.split(",") if s.strip()],
        "preserved_school": school.strip(),
        "real_metrics": [s.strip() for s in metrics.split(",") if s.strip()],
    }

    # -- EEO Voluntary (defaults) --
    profile["eeo_voluntary"] = {
        "gender": existing.get("eeo_voluntary", {}).get("gender", "Decline to self-identify"),
        "race_ethnicity": existing.get("eeo_voluntary", {}).get("race_ethnicity", "Decline to self-identify"),
        "veteran_status": existing.get("eeo_voluntary", {}).get("veteran_status", "Decline to self-identify"),
        "disability_status": existing.get("eeo_voluntary", {}).get("disability_status", "Decline to self-identify"),
    }

    # -- Availability --
    profile["availability"] = {
        "earliest_start_date": Prompt.ask("Earliest start date", default=availability_existing.get("earliest_start_date", "Immediately")),
    }

    # Save
    PROFILE_PATH.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")
    console.print(f"\n[green]Profile saved to {PROFILE_PATH}[/green]")
    return profile


# ---------------------------------------------------------------------------
# Search config
# ---------------------------------------------------------------------------

def _setup_searches() -> None:
    """Generate a searches.yaml from user input."""
    console.print(Panel("[bold]Step 3: Job Search Config[/bold]\nDefine what you're looking for."))

    existing = _load_existing_search_config()
    default_location = "Remote"
    if isinstance(existing.get("defaults"), dict) and existing["defaults"].get("location"):
        default_location = str(existing["defaults"]["location"])
    elif isinstance(existing.get("locations"), list) and existing["locations"]:
        first_location = existing["locations"][0]
        if isinstance(first_location, dict) and first_location.get("location"):
            default_location = str(first_location["location"])

    default_distance = "0"
    if isinstance(existing.get("defaults"), dict) and existing["defaults"].get("distance") is not None:
        default_distance = str(existing["defaults"]["distance"])

    existing_roles: list[str] = []
    if isinstance(existing.get("queries"), list):
        for item in existing["queries"]:
            if isinstance(item, dict) and item.get("query"):
                existing_roles.append(str(item["query"]))

    location = Prompt.ask("Target location (e.g. 'Remote', 'Canada', 'New York, NY')", default=default_location)
    distance_str = Prompt.ask("Search radius in miles (0 for remote-only)", default=default_distance)
    try:
        distance = int(distance_str)
    except ValueError:
        distance = int(default_distance) if default_distance.isdigit() else 0

    roles_raw = Prompt.ask(
        "Target job titles (comma-separated, e.g. 'Backend Engineer, Full Stack Developer')",
        default=", ".join(existing_roles),
    )
    roles = [r.strip() for r in roles_raw.split(",") if r.strip()]

    if not roles:
        console.print("[yellow]No roles provided. Using a default set.[/yellow]")
        roles = existing_roles or ["Software Engineer"]

    # Build YAML content
    lines = [
        "# ApplyPilot search configuration",
        "# Edit this file to refine your job search queries.",
        "",
        "defaults:",
        f'  location: "{location}"',
        f"  distance: {distance}",
        "  hours_old: 72",
        "  results_per_site: 50",
        "",
        "locations:",
        f'  - location: "{location}"',
        f"    remote: {str(distance == 0).lower()}",
        "",
        "queries:",
    ]
    for i, role in enumerate(roles):
        lines.append(f'  - query: "{role}"')
        lines.append(f"    tier: {min(i + 1, 3)}")

    SEARCH_CONFIG_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    console.print(f"[green]Search config saved to {SEARCH_CONFIG_PATH}[/green]")


# ---------------------------------------------------------------------------
# AI Features
# ---------------------------------------------------------------------------

def _setup_ai_features() -> None:
    """Ask about AI scoring/tailoring — optional LLM configuration."""
    existing_env = _load_existing_env()
    console.print(Panel(
        "[bold]Step 4: AI Features (optional)[/bold]\n"
        "An LLM powers job scoring, resume tailoring, and cover letters.\n"
        "Without this, you can still discover and enrich jobs.\n"
        "Codex is available here as a tailoring provider."
    ))

    if not Confirm.ask("Enable AI scoring and resume tailoring?", default=True):
        console.print("[dim]Discovery-only mode. You can configure AI later with [bold]applypilot init[/bold].[/dim]")
        return

    console.print(
        "Supported providers: [bold]Gemini[/bold] (recommended, free tier), "
        "OpenAI, local (Ollama/llama.cpp), [bold]Codex[/bold]"
    )
    provider = Prompt.ask(
        "Provider",
        choices=["gemini", "openai", "local", "codex"],
        default=existing_env.get("LLM_PROVIDER", "gemini") if existing_env.get("LLM_PROVIDER", "gemini") in {"gemini", "openai", "local", "codex"} else "gemini",
    )

    if provider == "gemini":
        api_key = Prompt.ask(
            "Gemini API key (from aistudio.google.com)",
            password=True,
            default=existing_env.get("GEMINI_API_KEY", ""),
        )
        model = Prompt.ask("Model", default=existing_env.get("LLM_MODEL", "gemini-2.0-flash"))
        _set_env_var("LLM_PROVIDER", "gemini")
        _set_env_var("GEMINI_API_KEY", api_key)
        _set_env_var("LLM_MODEL", model)
    elif provider == "openai":
        api_key = Prompt.ask(
            "OpenAI API key",
            password=True,
            default=existing_env.get("OPENAI_API_KEY", ""),
        )
        model = Prompt.ask("Model", default=existing_env.get("LLM_MODEL", "gpt-4o-mini"))
        _set_env_var("LLM_PROVIDER", "openai")
        _set_env_var("OPENAI_API_KEY", api_key)
        _set_env_var("LLM_MODEL", model)
    elif provider == "local":
        url = Prompt.ask("Local LLM endpoint URL", default=existing_env.get("LLM_URL", "http://localhost:8080/v1"))
        model = Prompt.ask("Model name", default=existing_env.get("LLM_MODEL", "local-model"))
        _set_env_var("LLM_PROVIDER", "local")
        _set_env_var("LLM_URL", url)
        _set_env_var("LLM_MODEL", model)
    elif provider == "codex":
        model = Prompt.ask("Codex model", default=existing_env.get("LLM_MODEL", "gpt-5.4-mini"))
        _set_env_var("LLM_PROVIDER", "codex")
        _set_env_var("LLM_MODEL", model)
        console.print(
            "[yellow]Codex selected.[/yellow] This configures scoring, tailoring, and cover letters."
        )
        ok, detail = _check_codex_login()
        if ok:
            console.print(f"[green]Codex login detected.[/green] {detail}")
        else:
            console.print(f"[yellow]Codex is not logged in yet.[/yellow] {detail}")
            if Confirm.ask("Run `codex login` now?", default=True):
                subprocess.run(["codex", "login"], check=False)
                ok, detail = _check_codex_login()
                if ok:
                    console.print(f"[green]Codex login detected.[/green] {detail}")
                else:
                    console.print(f"[yellow]Codex login still missing.[/yellow] {detail}")
    console.print(f"[green]AI configuration saved to {ENV_PATH}[/green]")


# ---------------------------------------------------------------------------
# Auto-Apply
# ---------------------------------------------------------------------------

def _check_codex_login() -> tuple[bool, str]:
    """Check whether Codex is logged in."""
    try:
        proc = subprocess.run(
            ["codex", "login", "status"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        return False, str(exc)

    output = (proc.stdout or proc.stderr or "").strip()
    ok = proc.returncode == 0 and bool(output)
    return ok, output or f"exit code {proc.returncode}"


def _setup_auto_apply() -> None:
    """Configure autonomous job application (requires an agent CLI)."""
    existing_env = _load_existing_env()
    console.print(Panel(
        "[bold]Step 5: Auto-Apply (optional)[/bold]\n"
        "ApplyPilot can autonomously fill and submit job applications\n"
        "using Claude Code or Codex as the browser agent."
    ))

    if not Confirm.ask("Enable autonomous job applications?", default=True):
        console.print("[dim]You can apply manually using the tailored resumes ApplyPilot generates.[/dim]")
        return

    agent_choices = []
    if shutil.which("claude"):
        agent_choices.append("claude")
    if shutil.which("codex"):
        agent_choices.append("codex")
    if not agent_choices:
        agent_choices = ["claude", "codex"]

    default_agent = existing_env.get("APPLYPILOT_AGENT") or (
        "codex" if existing_env.get("LLM_PROVIDER") == "codex" and "codex" in agent_choices else "claude" if "claude" in agent_choices else agent_choices[0]
    )
    if default_agent not in agent_choices:
        default_agent = "claude" if "claude" in agent_choices else agent_choices[0]
    agent = Prompt.ask("Agent CLI", choices=agent_choices, default=default_agent)
    _set_env_var("APPLYPILOT_AGENT", agent)

    if agent == "codex":
        ok, detail = _check_codex_login()
        if ok:
            console.print(f"[green]Codex login detected.[/green] {detail}")
        else:
            console.print(f"[yellow]Codex is not logged in yet.[/yellow] {detail}")
            if Confirm.ask("Run `codex login` now?", default=True):
                subprocess.run(["codex", "login"], check=False)
    else:
        if shutil.which("claude"):
            console.print("[green]Claude Code CLI detected.[/green]")
        else:
            console.print(
                "[yellow]Claude Code CLI not found on PATH.[/yellow]\n"
                "Install it from: [bold]https://claude.ai/code[/bold]\n"
                "Auto-apply won't work until Claude Code is installed."
            )

    # Optional: CapSolver for CAPTCHAs
    console.print("\n[dim]Some job sites use CAPTCHAs. CapSolver can handle them automatically.[/dim]")
    if Confirm.ask("Configure CapSolver API key? (optional)", default=False):
        capsolver_key = Prompt.ask("CapSolver API key")
        # Append to existing .env or create
        if ENV_PATH.exists():
            existing = ENV_PATH.read_text(encoding="utf-8")
            if "CAPSOLVER_API_KEY" not in existing:
                ENV_PATH.write_text(
                    existing.rstrip() + f"\nCAPSOLVER_API_KEY={capsolver_key}\n",
                    encoding="utf-8",
                )
        else:
            ENV_PATH.write_text(f"# ApplyPilot configuration\nCAPSOLVER_API_KEY={capsolver_key}\n", encoding="utf-8")
        console.print("[green]CapSolver key saved.[/green]")
    else:
        console.print("[dim]Skipped. Add CAPSOLVER_API_KEY to .env later if needed.[/dim]")


# ---------------------------------------------------------------------------
# Main entry
# ---------------------------------------------------------------------------

def run_wizard() -> None:
    """Run the full interactive setup wizard."""
    console.print()
    console.print(
        Panel.fit(
            "[bold green]ApplyPilot Setup Wizard[/bold green]\n\n"
            "This will create your configuration at:\n"
            f"  [cyan]{APP_DIR}[/cyan]\n\n"
            "You can re-run this anytime with [bold]applypilot init[/bold].",
            border_style="green",
        )
    )

    ensure_dirs()
    console.print(f"[dim]Created {APP_DIR}[/dim]\n")

    # Step 1: Resume
    _setup_resume()
    console.print()

    # Step 2: Profile
    _setup_profile()
    console.print()

    # Step 3: Search config
    _setup_searches()
    console.print()

    # Step 4: AI features (optional LLM)
    _setup_ai_features()
    console.print()

    # Step 5: Auto-apply (Claude Code or Codex detection)
    _setup_auto_apply()
    console.print()

    # Done — show tier status
    from applypilot.config import get_tier, TIER_LABELS, TIER_COMMANDS

    tier = get_tier()

    tier_lines: list[str] = []
    for t in range(1, 4):
        label = TIER_LABELS[t]
        cmds = ", ".join(f"[bold]{c}[/bold]" for c in TIER_COMMANDS[t])
        if t <= tier:
            tier_lines.append(f"  [green]✓ Tier {t} — {label}[/green]  ({cmds})")
        elif t == tier + 1:
            tier_lines.append(f"  [yellow]→ Tier {t} — {label}[/yellow]  ({cmds})")
        else:
            tier_lines.append(f"  [dim]✗ Tier {t} — {label}  ({cmds})[/dim]")

    unlock_hint = ""
    if tier == 1:
        unlock_hint = "\n[dim]To unlock Tier 2: configure an LLM provider (re-run [bold]applypilot init[/bold]).[/dim]"
    elif tier == 2:
        unlock_hint = "\n[dim]To unlock Tier 3: install Claude Code CLI or Codex, plus Chrome.[/dim]"

    console.print(
        Panel.fit(
            "[bold green]Setup complete![/bold green]\n\n"
            f"[bold]Your tier: Tier {tier} — {TIER_LABELS[tier]}[/bold]\n\n"
            + "\n".join(tier_lines)
            + unlock_hint,
            border_style="green",
        )
    )
