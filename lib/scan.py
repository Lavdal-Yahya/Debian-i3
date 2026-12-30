#!/usr/bin/python3
"""Conservative secret/path scan. Reports locations, never secret values."""
import re
import subprocess
import sys
from pathlib import Path

PRIVATE = re.compile(r'-----BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY-----')
TOKEN = re.compile(r'\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,}|sk-[A-Za-z0-9_-]{24,})\b')
ASSIGN = re.compile(r'''(?ix)^\s*(?:export\s+)?[A-Z0-9_]*(?:TOKEN|SECRET|PASSWORD|API_KEY)\s*=\s*["']?([^\s"';]+)''')
FORBIDDEN = re.compile(r'(^|/)(?:snapshots|local-backups|\.ssh|\.gnupg|\.cache|\.mozilla|\.config/chromium)(/|$)|(^|/)(?:\.env(?:\..*)?|id_rsa|id_ed25519|.*_history)$|(?:^|/)(?:[^/]*(?:credentials|token)[^/]*|[^/]*\.(?:pem|key))$|^packages/(?:apt-manual\.txt|installed-versions\.tsv|enabled-units\.txt)$')


def scan(root, *, exported=False):
    errors = []
    files = []
    for folder in ('configs', 'scripts'):
        files.extend(p for p in (root / folder).rglob('*') if p.is_file() and not p.name.endswith('.bak'))
    tracked_names = []
    if exported:
        for path in root.rglob('*'):
            if path.is_symlink() or not path.is_dir():
                tracked_names.append(path.relative_to(root).as_posix())
                files.append(path)
    elif (root / '.git').exists():
        tracked = subprocess.run(['git', '-C', str(root), 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                                 capture_output=True, check=True)
        tracked_names = [name for name in tracked.stdout.decode().split('\0') if name]
        files.extend(root / name for name in tracked_names if (root / name).is_file())
    for path in sorted(set(files)):
        if path.is_symlink() or not path.is_file():
            errors.append(f'{path.relative_to(root)}: symlink or irregular file refused')
            continue
        for number, line in enumerate(path.read_text(errors='replace').splitlines(), 1):
            assignment = ASSIGN.search(line)
            literal = assignment.group(1) if assignment and path.suffix != '.py' else ''
            if PRIVATE.search(line) or TOKEN.search(line) or (
                literal and not literal.startswith(('$', '<', 'YOUR_', 'example', 'REDACTED'))):
                errors.append(f'{path.relative_to(root)}:{number}: possible secret; review locally')
            if path.relative_to(root).parts[0] in ('configs', 'scripts') and re.search(r'/home/[^/\s"\']+/', line):
                print(f'[WARN] {path.relative_to(root)}:{number}: hardcoded home path; review portability')
    for name in tracked_names:
        if FORBIDDEN.search(name):
            errors.append(f'{name}: private inventory/state path tracked or staged')
    return errors


if __name__ == '__main__':
    root = Path(sys.argv[1]).absolute()
    errors = scan(root)
    for error in errors:
        print('[FAIL] ' + error, file=sys.stderr)
    if not errors:
        print('[PASS] Configuration secret/path scan (heuristic; manual review required)')
    sys.exit(bool(errors))
