from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

MOBILE_ROOT_NAMES = {"android", "mobile", "apps-android", "app-android"}
MOBILE_SUFFIXES = {".kt", ".kts", ".java", ".swift"}
IGNORED_PARTS = {
    ".git",
    ".gradle",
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


def discover_mobile_files(root: Path) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*")
        if path.is_file() and _is_mobile_candidate(path, root)
    )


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
    return violations


def scan_repository(root: Path) -> tuple[list[Path], list[Violation]]:
    files = discover_mobile_files(root)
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
    files, violations = scan_repository(root)

    if manifest_errors or violations:
        print("Client security boundary FAILED")
        for error in manifest_errors:
            print(f"- manifest: {error}")
        for item in violations:
            print(f"- {item.path}:{item.line} [{item.rule}] {item.excerpt}")
        return 1

    if files:
        print(f"Client security boundary OK: scanned {len(files)} mobile production files")
    else:
        print("Client security boundary OK: canonical repository is currently server-only")
    return 0


if __name__ == "__main__":
    sys.exit(main())
