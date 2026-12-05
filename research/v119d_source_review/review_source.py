"""V119D: pinned static review; never execute recovered Python."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'v119b_report_audit'))
from v119b_report_audit import audit, read_pinned

SOURCE_PIN = '320e7fe0efae6b96f182f3ca0aca030edf0b67dc3de97ea43b8b457f1b175d62'
SAFE = frozenset('stock_id symbol ticker signal_date entry_date exit_date entry_price exit_price quantity shares market status selected_mean selected_missing selected_rows selected_ids selected_indices selected_returns rows features labels returns prices open close window_records records fit_records summaries horizon model year calendar sessions technical12 technical_chip15 twse tpex annual quarterly train test predict fit score rank argsort sort mean sum len min max range enumerate zip list dict set tuple int float bool str None True False shape dtype axis index append extend get items values keys array asarray isfinite isnan where unique searchsorted concatenate stack column_stack zeros ones empty full nan dot solve transpose T ast np numpy math statistics Ridge alpha lambda_ train_rows train_dates cutoff selected entry exit price volume date stock_id return_ target y X x train_mask test_mask selected_mask selected_count available_date label_end_date'.split())
NUMBERS = {0, 1, 2, 3, 4, 5, 10, 12, 15, 20, 25, 32, 50, 60, 95, 100, 252, 752, 753, 810, 10000, 1005064, 0.001, 0.0025, 0.005}


def require(ok, code):
    if not ok:
        raise ValueError(code)


def read_source(path, pin=SOURCE_PIN, lines=753):
    p = Path(path).absolute()
    for part in (p, *p.parents):
        st = part.lstat()
        require(not stat.S_ISLNK(st.st_mode) and not getattr(st, 'st_file_attributes', 0) & 0x400, 'REPARSE')
    require(p.is_file() and p.stat().st_size <= 2 * 1024 * 1024, 'SOURCE_SIZE')
    with p.open('rb') as f:
        raw = f.read(2 * 1024 * 1024 + 1)
    require(len(raw) <= 2 * 1024 * 1024 and hashlib.sha256(raw).hexdigest() == pin, 'SOURCE_PIN')
    source = raw.decode('utf-8')
    require(len(source.splitlines()) == lines, 'SOURCE_LINES')
    return source


class Mask(ast.NodeTransformer):
    def __init__(self):
        self.names = {}
        self.masked_literals = 0

    def name(self, value):
        if value in SAFE:
            return value
        if value not in self.names:
            self.names[value] = 'masked_id_' + str(len(self.names) + 1)
        return self.names[value]

    def visit_Constant(self, node):
        v = node.value
        if v is None or type(v) is bool or (type(v) in (int, float) and v in NUMBERS) or (type(v) is str and v in SAFE):
            return node
        self.masked_literals += 1
        return ast.copy_location(ast.Constant(value='REDACTED_LITERAL'), node)

    def generic_visit(self, node):
        for field, value in ast.iter_fields(node):
            if field in ('type_comment', 'kind'):
                setattr(node, field, None)
            elif isinstance(value, str):
                setattr(node, field, self.name(value))
            elif isinstance(value, list):
                setattr(node, field, [self.visit(x) if isinstance(x, ast.AST) else self.name(x) if isinstance(x, str) else x for x in value])
            elif isinstance(value, ast.AST):
                setattr(node, field, self.visit(value))
        return node


def review(source):
    tree = ast.parse(source)
    mask = Mask()
    tree = mask.visit(tree)
    text = '# MASKED STATIC REVIEW ONLY; DO NOT EXECUTE\n' + ast.unparse(tree) + '\n'
    functions = [{'name': n.name, 'start': n.lineno, 'end': n.end_lineno} for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    return text, {'function_map': functions, 'masked_identifier_count': len(mask.names), 'masked_literal_count': mask.masked_literals}


def save(root, text):
    root = Path(root).absolute()
    for part in (root, *root.parents):
        st = part.lstat()
        require(part.is_dir() and not stat.S_ISLNK(st.st_mode) and not getattr(st, 'st_file_attributes', 0) & 0x400 and not (part / '.git').exists(), 'PRIVATE_ROOT')
    folder = Path(tempfile.mkdtemp(prefix='v119d-review-', dir=root))
    raw = text.encode('utf-8')
    p = folder / 'masked-static-review.txt'
    with p.open('xb') as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    require(p.read_bytes() == raw, 'READBACK')
    return folder.name, hashlib.sha256(raw).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('source', 'report', 'root'):
        p.add_argument('--' + name, type=Path, required=True)
    args = p.parse_args()
    try:
        source = read_source(args.source)
        report = read_pinned(args.report)
        parent = audit(report)
        require(parent['sections']['window_records']['top_level_count'] == 752 and parent['sections']['window_records']['all_aliases_same_row_count'] == 0, 'REPORT_SCOPE')
        text, result = review(source)
        name, digest = save(args.root, text)
        require(read_source(args.source) == source and read_pinned(args.report) == report, 'PARENT_CHANGED')
        result.update(status='V119D_STATIC_REVIEW_READY', source_sha256=SOURCE_PIN, parent_sha256=parent['parent_sha256'], private_folder=name, masked_review_sha256=digest, source_executed=False, original_execution_identity_verified=False, new_model_fit_runs=0, approved_execution_labels=0, trade_authorized=False, cost_reprice_status='BLOCKED', model_release='BLOCKED')
        print(json.dumps(result, sort_keys=True, indent=2))
        return 0
    except (OSError, ValueError, SyntaxError, RecursionError, UnicodeError, TypeError):
        print('V119D STATIC REVIEW BLOCKED')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
