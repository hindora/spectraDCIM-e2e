"""Run settings, read from `.env.<target>` then `.env` then the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def _need(name: str) -> str:
    v = os.environ.get(name, "").strip()
    if not v:
        raise RuntimeError(f"{name} is not set (see .env.example)")
    return v


def _flag(name: str, default: bool = False) -> bool:
    v = os.environ.get(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    target: str
    sim_url: str              # simulator base, e.g. http://faber:8001 (API under /api)
    sim_user: str
    sim_password: str = field(repr=False)   # pytest prints Settings in tracebacks
    dcim_url: str             # platform UI base; the API is under /api/v1 on the same host
    dcim_api_url: str         # platform API base, ends in /api/v1
    dcim_user: str
    dcim_password: str = field(repr=False)
    verify_tls: bool
    site: str | None          # prefer devices in this datacenter code
    exclude_sites: tuple[str, ...]
    timeout_scale: float
    ui_timeout_s: int
    ledger_path: Path
    report_dir: Path

    def scaled(self, seconds: float) -> float:
        return seconds * self.timeout_scale


def load(target: str) -> Settings:
    for f in (ROOT / f".env.{target}", ROOT / ".env"):
        if f.exists():
            load_dotenv(f, override=False)
    dcim_url = _need("DCIM_URL").rstrip("/")
    return Settings(
        target=target,
        sim_url=_need("SIM_URL").rstrip("/"),
        sim_user=os.environ.get("SIM_USER", "admin"),
        sim_password=_need("SIM_PASSWORD"),
        dcim_url=dcim_url,
        dcim_api_url=os.environ.get("DCIM_API_URL", f"{dcim_url}/api/v1").rstrip("/"),
        dcim_user=os.environ.get("DCIM_USER", "admin"),
        dcim_password=_need("DCIM_PASSWORD"),
        verify_tls=_flag("E2E_VERIFY_TLS", True),
        site=os.environ.get("E2E_SITE") or None,
        exclude_sites=tuple(s.strip() for s in os.environ.get("E2E_EXCLUDE_SITES", "").split(",")
                            if s.strip()),
        timeout_scale=float(os.environ.get("E2E_TIMEOUT_SCALE", "1.0")),
        ui_timeout_s=int(os.environ.get("E2E_UI_TIMEOUT_S", "45")),
        ledger_path=ROOT / os.environ.get("E2E_LEDGER", f".e2e-ledger.{target}.json"),
        report_dir=ROOT / "reports",
    )
