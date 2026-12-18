"""Check original Git objects and scan source without printing secret values."""
import os
import subprocess
from pathlib import Path

from detect_secrets import SecretsCollection
from detect_secrets.settings import default_settings


def git(*args):
    return subprocess.check_output(["git", *args])


# These two public Git object IDs from ac53552 are checksums, not credentials.
# Only these lines are exempt from the high-entropy detector.
original = {
    "data": "4faee89abb55b457754a6b125e6089a1503c777d",  # pragma: allowlist secret
    "ASSIGNMENT.md": "660ec8036aeeada32fe07c384e8b3ae4a0f899f8",  # pragma: allowlist secret
}
for path, oid in original.items():
    if git("rev-parse", "HEAD:" + path).decode().strip() != oid:
        raise SystemExit(f"Original {path} changed")
if git("diff", "--name-only", "HEAD", "--", *original) or git("ls-files", "--others", "--", "data"):
    raise SystemExit("Uncommitted changes to original inputs")

files = git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split(b"\0")
secrets = SecretsCollection()
with default_settings():
    for raw in filter(None, files):
        path = Path(os.fsdecode(raw))
        if path.is_symlink() or not path.is_file():
            raise SystemExit("Unexpected repository file type")
        if (path.name.startswith(("actions_log.jsonl", ".env", ".coverage"))
                or any(part.startswith(".venv") for part in path.parts)):
            raise SystemExit("Runtime or environment artifact in submission")
        secrets.scan_file(path.as_posix())
if secrets:
    for name, finding in secrets:
        print(f"{name!r}:{finding.line_number} possible {finding.type}")
    raise SystemExit("Secret scan failed")
print(f"Original inputs unchanged. Scanned {len(files) - 1} files with detect-secrets.")
