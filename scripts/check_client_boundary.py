from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

MOBILE_ROOT_NAMES = {"android", "mobile", "apps-android", "app-android"}
MOBILE_SUFFIXES = {".kt", ".kts", ".java", ".swift"}
WEB_SUFFIXES = {".ts", ".tsx", ".js", ".jsx"}
IGNORED_PARTS = {
    ".git",
    ".gradle",
    ".next",
    "build",
    "dist",
    "node_modules",
    "test",
    "tests",
    "androidtest",
    "uitest",
    "fixtures",
    "samples",
    "demo",
}
TEXT_SUFFIXES = MOBILE_SUFFIXES | {".xml", ".gradle", ".properties"}

PROVIDER_HOSTS = (
    "api.coingecko.com",
    "finnhub.io",
    "api.twelvedata.com",
    "api.binance.com",
    "api.kraken.com",
    "api.coinbase.com",
    "api.openai.com",
    "api.anthropic.com",
    "openrouter.ai",
    "api.alpaca.markets",
    "paper-api.alpaca.markets",
    "api.yookassa.ru",
    "api.stripe.com",
    "alphavantage.co",
    "api.stlouisfed.org",
    "supabase.co/rest/v1",
)

SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(?:api[_-]?key|secret|service[_-]?role|private[_-]?key|access[_-]?token|bearer[_-]?token)\b"
    r"\s*(?::|=)\s*[\"'][^\"'${}]{8,}[\"']"
)
BODY_LOGGING = re.compile(r"(?:HttpLoggingInterceptor\.)?Level\.BODY|setLevel\s*\([^)]*BODY")
FAKE_LIVE_SYMBOL = re.compile(
    r"(?i)\b(?:simulate|simulated|fake|mock|random)(?:Live)?(?:Price|Pnl|PnL|Portfolio|Balance|Quote)\b"
)
DANGEROUS_SINK = re.compile(r"\bdangerouslySetInnerHTML\b|\beval\s*\(")


@dataclass(frozen=True, slots=True)
class Violation:
    path: str
    line: int
    rule: str
    excerpt: str


def _is_mobile_candidate(path: Path, root: Path) -> bool:
    relative = path.relative_to(root)
    parts = {part.lower() for part in relative.parts}
    if parts & IGNORED_PARTS:
        return False
    if path.suffix.lower() in MOBILE_SUFFIXES:
        return True
    return bool(parts & MOBILE_ROOT_NAMES) and path.suffix.lower() in TEXT_SUFFIXES


def _is_web_candidate(path: Path, root: Path) -> bool:
    relative = path.relative_to(root)
    if relative.parts[:2] != ("apps", "web"):
        return False
    parts = {part.lower() for part in relative.parts}
    if parts & IGNORED_PARTS:
        return False
    name_lower = path.name.lower()
    if ".test." in name_lower or ".spec." in name_lower:
        return False
    return path.suffix.lower() in WEB_SUFFIXES


def discover_mobile_files(root: Path) -> list[Path]:
    return sorted(
        path for path in root.rglob("*") if path.is_file() and _is_mobile_candidate(path, root)
    )


def discover_web_files(root: Path) -> list[Path]:
    web_root = root / "apps" / "web"
    if not web_root.exists():
        return []
    return sorted(
        path for path in web_root.rglob("*") if path.is_file() and _is_web_candidate(path, root)
    )


def discover_client_files(root: Path) -> tuple[list[Path], list[Path]]:
    return discover_mobile_files(root), discover_web_files(root)


def scan_file(path: Path, root: Path) -> list[Violation]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return []

    violations: list[Violation] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("//") or stripped.startswith("#"):
            continue
        if SECRET_ASSIGNMENT.search(line):
            violations.append(
                Violation(
                    str(path.relative_to(root)),
                    line_number,
                    "embedded_service_secret",
                    _redact(line),
                )
            )
        if BODY_LOGGING.search(line):
            violations.append(
                Violation(
                    str(path.relative_to(root)),
                    line_number,
                    "production_http_body_logging",
                    stripped[:160],
                )
            )
        lowered = line.lower()
        if any(host in lowered for host in PROVIDER_HOSTS):
            violations.append(
                Violation(
                    str(path.relative_to(root)),
                    line_number,
                    "direct_privileged_provider_host",
                    stripped[:160],
                )
            )
        if FAKE_LIVE_SYMBOL.search(line):
            violations.append(
                Violation(
                    str(path.relative_to(root)),
                    line_number,
                    "simulated_or_mock_live_state_in_production_source",
                    stripped[:160],
                )
            )
        if DANGEROUS_SINK.search(line):
            violations.append(
                Violation(
                    str(path.relative_to(root)),
                    line_number,
                    "dangerous_dom_or_eval_sink",
                    stripped[:160],
                )
            )
    return violations


def scan_repository(root: Path) -> tuple[list[Path], list[Violation]]:
    mobile_files, web_files = discover_client_files(root)
    files = sorted({*mobile_files, *web_files})
    violations = [violation for path in files for violation in scan_file(path, root)]
    return files, violations


def verify_manifest(root: Path) -> list[str]:
    manifest = root / "docs" / "architecture" / "canonical-boundaries.json"
    if not manifest.exists():
        return ["missing docs/architecture/canonical-boundaries.json"]
    try:
        payload = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"invalid canonical-boundaries.json: {exc}"]

    expected = {
        "canonical_repo": "Jokersochi/sentinel-markets-ai",
        "execution_mode": "paper_only",
        "real_orders_enabled": False,
        "client_trust": "untrusted",
        "client_service_secrets_allowed": False,
        "client_authoritative_market_state_allowed": False,
        "client_real_execution_allowed": False,
    }
    errors = []
    for key, value in expected.items():
        if payload.get(key) != value:
            errors.append(f"canonical boundary {key!r} must be {value!r}")
    return errors


def _redact(line: str) -> str:
    return re.sub(r"([\"'])[^\"']{8,}([\"'])", r"\1<redacted>\2", line.strip())[:160]


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    manifest_errors = verify_manifest(root)
    mobile_files, web_files = discover_client_files(root)
    files = sorted({*mobile_files, *web_files})
    violations = [violation for path in files for violation in scan_file(path, root)]

    if manifest_errors or violations:
        print("Client security boundary FAILED")
        for error in manifest_errors:
            print(f"- manifest: {error}")
        for item in violations:
            print(f"- {item.path}:{item.line} [{item.rule}] {item.excerpt}")
        return 1

    if files:
        print(
            f"Client security boundary OK: scanned {len(mobile_files)} mobile "
            f"and {len(web_files)} web production files"
        )
    else:
        print("Client security boundary OK: canonical repository is currently server-only")
    return 0


if __name__ == "__main__":
    sys.exit(main())
