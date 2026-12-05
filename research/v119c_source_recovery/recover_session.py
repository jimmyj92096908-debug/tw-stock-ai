"""V119C1: local-only, normalized source recovery; never executes source."""
import ast
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from v119c_source_recovery import MARKERS, LIMIT, candidates, read_history, inspect


def collect(bodies, history):
    if type(bodies) is not list or any(type(s) is not str for s in bodies):
        raise ValueError('INPUT_SCHEMA')
    unique = {}
    for s in bodies:
        s = s.replace('\r\n', '\n').replace('\r', '\n').rstrip('\n') + '\n'
        if not all(m in s for m in MARKERS):
            continue
        try:
            ast.parse(s)
        except (SyntaxError, ValueError, RecursionError):
            continue
        unique[hashlib.sha256(s.encode('utf-8')).hexdigest()] = s
    live_count = len(unique)
    for s, _ in candidates(history):
        s = s.rstrip('\n') + '\n'
        unique[hashlib.sha256(s.encode('utf-8')).hexdigest()] = s
    result = dict(status='V119C1_SOURCE_REVIEW', live_valid_candidates=live_count,
                  disk_marker_presence_count=sum(m in history for m in MARKERS),
                  marker_count=len(MARKERS), unique_valid_candidates=len(unique),
                  source_executed=False, source_uploaded=False, source_saved_local=False,
                  original_execution_identity_verified=False, model_release='BLOCKED',
                  cost_reprice_status='BLOCKED', trade_authorized=False)
    return result, next(iter(unique.values())) if len(unique) == 1 else None


def save_private(root, source):
    root = Path(root).absolute()
    for part in (root, *root.parents):
        st = part.lstat()
        if stat.S_ISLNK(st.st_mode) or getattr(st, 'st_file_attributes', 0) & 0x400 or not part.is_dir() or (part / '.git').exists():
            raise ValueError('PRIVATE_ROOT')
    folder = Path(tempfile.mkdtemp(prefix='v119c1-source-', dir=root))
    path = folder / 'recovered-v119a.py.txt'
    raw = source.encode('utf-8')
    with path.open('xb') as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    if path.read_bytes() != raw:
        raise ValueError('READBACK')
    return folder.name, hashlib.sha256(raw).hexdigest()


def main():
    try:
        if len(sys.argv) != 3:
            raise ValueError('ARGS')
        raw = sys.stdin.buffer.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError('INPUT_SIZE')
        bodies = json.loads(raw.decode('utf-8-sig'))
        history = read_history(sys.argv[1])
        result, source = collect(bodies, history)
        if source is not None:
            name, digest = save_private(sys.argv[2], source)
            result.update(status='V119C1_SOURCE_RECOVERED_STATIC_ONLY', source_saved_local=True,
                          source_sha256=digest, source_lines=len(source.splitlines()),
                          private_folder=name)
        print(json.dumps(result, sort_keys=True, indent=2))
        return 0 if source is not None else 2
    except (OSError, ValueError, UnicodeError, RecursionError):
        print('V119C1 INPUT OR PRIVATE STORAGE BLOCKED')
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
