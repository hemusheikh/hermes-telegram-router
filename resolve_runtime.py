"""Hermes Telegram Router 4.2.0: read-only Hermes Python and source-root discovery, without executing shell launchers.

Hermes is frequently installed as a SOURCE CHECKOUT plus a managed venv.
An isolated Python probe must explicitly include that source root on sys.path;
otherwise a healthy interpreter is incorrectly rejected.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys

HOME = Path.home()
CHECK_CODE = (
    "import sys; "
    "sys.path.insert(0, sys.argv[1]); "
    "import gateway.run; "
    "import hermes_cli.model_switch"
)
COMMON_ROOTS = ('.hermes/hermes-agent', '.hermes-agent', '.local/share/hermes-agent')
COMMON_ENVS = ('venv', '.venv', 'env', '.env')


def _launcher_roots():
    """Extract path hints from a short shell shim AS TEXT, never execute/source it."""
    roots = []
    shims = [HOME/'.local/bin/hermes', HOME/'.hermes/bin/hermes']
    for shim in shims:
        try:
            if not shim.is_file() or shim.stat().st_size > 16384:
                continue
            text = shim.read_text(encoding='utf-8', errors='replace')
            # Typical: exec "$HOME/.hermes/hermes-agent/venv/bin/hermes" "$@"
            text = text.replace('${HOME}', str(HOME)).replace('$HOME', str(HOME))
            for match in re.finditer(r'(/[^\s"\'`;|&]+)/(?:venv|\.venv|env|\.env)/bin/(?:python[0-9.]*(?:m)?|hermes(?:-agent)?)', text):
                roots.append(Path(match.group(1)))
            for match in re.finditer(r'(/[^\s"\'`;|&]+)/(?:hermes|cli\.py)', text):
                roots.append(Path(match.group(1)))
        except (OSError, UnicodeError):
            continue
    return roots


def roots():
    found = []
    override = os.environ.get('HERMES_ROUTER_SOURCE_ROOT', '').strip()
    if override:
        p = Path(override).expanduser()
        if not p.is_absolute():
            raise ValueError('HERMES_ROUTER_SOURCE_ROOT must be an absolute path')
        found.append(p)
    found.extend(_launcher_roots())
    found.extend(HOME/part for part in COMMON_ROOTS)
    unique = []
    seen = set()
    for root in found:
        if str(root) not in seen:
            seen.add(str(root))
            if (root/'gateway/run.py').is_file() and (root/'hermes_cli/model_switch.py').is_file():
                unique.append(root)
    return unique


def collect():
    pairs = []
    explicit = os.environ.get('HERMES_ROUTER_PYTHON','').strip()
    for root in roots():
        pylist = []
        if explicit:
            p = Path(explicit).expanduser()
            if not p.is_absolute():
                raise ValueError('HERMES_ROUTER_PYTHON must be an absolute path')
            pylist.append(p)
        for env in COMMON_ENVS:
            pylist.extend([root/env/'bin/python', root/env/'bin/python3', root/env/'bin/python3.14'])
        for py in pylist:
            if (str(py),str(root)) not in [(str(a),str(b)) for a,b in pairs]:
                pairs.append((py,root))
    return pairs


def probe(py: Path, root: Path):
    if not py.is_file() or not os.access(py,os.X_OK):
        return False, 'not executable'
    try:
        p = subprocess.run([str(py), '-B', '-I', '-c', CHECK_CODE, str(root)],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=20, cwd='/')
        if p.returncode == 0:
            return True, ''
        # Only a short final line, no environment variables or traceback dumped.
        lines = p.stderr.strip().splitlines()
        return False, (lines[-1][:180] if lines else 'import returned nonzero')
    except (OSError,subprocess.TimeoutExpired) as exc:
        return False, type(exc).__name__


def main():
    try:
        pairs=collect()
    except ValueError as exc:
        print('STOP:',exc,file=sys.stderr)
        return 2
    if not pairs:
        print('STOP: No Hermes source checkout + managed Python candidate found.',file=sys.stderr)
        print('Tip: inspect the 78-byte launcher and managed venv before reinstalling anything.',file=sys.stderr)
        return 2
    for py,root in pairs:
        ok,reason=probe(py,root)
        if ok:
            print(str(py)+'\t'+str(root))
            return 0
        print('PROBE FAILED:',py.name, 'root='+str(root), reason,file=sys.stderr)
    print('STOP: No verified Hermes runtime; no installation or config changes.',file=sys.stderr)
    print('Only if known: HERMES_ROUTER_PYTHON=/absolute/venv/python and HERMES_ROUTER_SOURCE_ROOT=/absolute/repo',file=sys.stderr)
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
