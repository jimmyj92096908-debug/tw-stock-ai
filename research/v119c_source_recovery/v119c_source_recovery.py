"""Recover the exact V119A Python here-string from a user-supplied history file.
Read only; no code execution, no private source output, no report changes.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import stat

LIMIT = 64 * 1024 * 1024
MARKERS = ('V119A_WALK_FORWARD_RESEARCH_COMPLETE', 'keyed_feature_sha256',
           'fit_records', 'window_records', 'selected_mean', 'quarantine_applied')
# Preserve only a fixed list of structural identifiers; never output arbitrary names.
KEYS = frozenset('stock_id symbol ticker signal_date entry_date exit_date entry_price exit_price quantity shares market status selected_mean selected_missing selected_rows selected_ids selected_indices selected_returns rows features labels returns prices open close window_records records fit_records summaries horizon model year calendar sessions'.split())

def read_history(path):
    p = Path(path).absolute()
    for part in (p, *p.parents):
        st = part.lstat()
        if stat.S_ISLNK(st.st_mode) or getattr(st, 'st_file_attributes', 0) & 0x400:
            raise ValueError('REPARSE_PATH')
    if not p.is_file() or p.stat().st_size > LIMIT:
        raise ValueError('HISTORY_SIZE_OR_TYPE')
    with p.open('rb') as f:
        data = f.read(LIMIT+1)
    if len(data) > LIMIT:
        raise ValueError('HISTORY_SIZE')
    return data.decode('utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig')


def candidates(text):
    """PSReadLine stores continuation lines with trailing backticks.
    Also handle a copied PowerShell transcript with >> prefixes.
    Require complete here-string and syntactically valid Python, never eval.
    """
    lines = text.splitlines()
    for transcript in (False, True):
        for escaped in (False, True):
            body = None
            for line in lines:
                if transcript and line.startswith('>> '):
                    line = line[3:]
                elif transcript and line == '>>':
                    line = ''
                if escaped and line.endswith('`'):
                    line = line[:-1]
                if re.search(r"@'\s*$", line):
                    body = []
                    continue
                if body is None:
                    continue
                if re.match(r"^\s*'@(?:\s|\||$)", line):
                    source = '\n'.join(body)+'\n'
                    body = None
                    if not all(m in source for m in MARKERS):
                        continue
                    try:
                        tree = ast.parse(source)
                    except (SyntaxError, ValueError, RecursionError):
                        continue
                    yield source, tree
                else:
                    body.append(line)


def inspect(text):
    unique = {}
    for source, tree in candidates(text):
        unique[hashlib.sha256(source.encode('utf-8')).hexdigest()] = (source, tree)
    result = {'status':'V119C_SOURCE_REVIEW', 'unique_valid_candidates':len(unique),
              'source_executed':False, 'source_exported':False, 'new_model_fit_runs':0,
              'approved_execution_labels':0, 'cost_reprice_status':'BLOCKED',
              'trade_authorized':False,'model_release':'BLOCKED'}
    if len(unique) != 1:
        return result, None
    digest, (source, tree) = next(iter(unique.items()))
    fields = {k:0 for k in sorted(KEYS)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value,str) and n.value in fields:
            fields[n.value] += 1
        elif isinstance(n, ast.Name) and n.id in fields:
            fields[n.id] += 1
    result.update(status='V119C_SOURCE_RECOVERED_STATIC_ONLY', source_sha256=digest,
                  source_lines=len(source.splitlines()), field_references=fields,
                  function_count=sum(isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) for n in ast.walk(tree)))
    return result, source


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--history',type=Path,required=True)
    args=p.parse_args()
    try:
        result,_=inspect(read_history(args.history))
    except (OSError,ValueError,UnicodeError,RecursionError):
        print('V119C SOURCE READ BLOCKED'); return 1
    print(json.dumps(result,sort_keys=True,indent=2))
    return 0 if result['unique_valid_candidates']==1 else 2

if __name__=='__main__':
    raise SystemExit(main())
