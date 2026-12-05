"""Read-only, pinned V119A report eligibility audit. No training or repricing."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import stat

PIN = '192e2c85994163f1a458dc639b3bb633f5706c672d3fde978f602d309a3b3236'
LIMIT = 128 * 1024 * 1024
EXPECTED = {
    'status': 'V119A_WALK_FORWARD_RESEARCH_COMPLETE',
    'matrix_rows': 1005064, 'matrix_dates': 810, 'quarantine_applied': 95,
    'model_fit_runs': 32, 'ridge_lambda': 2, 'hyperparameter_search_runs': 0,
    'model_selected': False, 'pooled_training': True,
    'pooled_feature_cross_rank': True, 'market_separate_evaluation': True,
    'evaluation_denominator_preserved': True,
    'historical_availability_verified': False,
    'historical_periods_previously_examined': True, 'true_prospective_holdout': False,
    'survivorship_bias_present': True, 'corporate_action_coverage_verified': False,
    'raw_price_research_only': True, 'decrypted_matrix_persisted': False,
    'model_artifacts_persisted': 0, 'full_strategy_profitability_verified': False,
    'approved_training_rows': 0, 'approved_total_return_labels': 0,
    'approved_execution_labels': 0, 'trade_authorized': False, 'model_release': 'BLOCKED',
}
# Fixed names only: never emit dynamic keys, values, paths or raw rows.
ALIASES = {
    'stock': {'stock_id', 'symbol', 'ticker'},
    'entry_date': {'entry_date', 'buy_date', 'entry_session'},
    'exit_date': {'exit_date', 'sell_date', 'exit_session'},
    'entry_price': {'entry_price', 'buy_price', 'entry_price_cents', 'entry_open'},
    'exit_price': {'exit_price', 'sell_price', 'exit_price_cents', 'exit_close'},
    'quantity': {'quantity', 'shares', 'filled_quantity', 'hypothetical_quantity'},
    'lot': {'lot', 'lot_type', 'trade_unit'},
    'status': {'status', 'execution_status', 'fill_status'},
    'signal_date': {'signal_date', 'prediction_date', 'as_of_date'},
    'market': {'market', 'exchange'},
}


def require(ok, code):
    if not ok:
        raise ValueError(code)


def unique(pairs):
    result = {}
    for k, v in pairs:
        require(k not in result, 'DUPLICATE_JSON_KEY')
        result[k] = v
    return result


def bad_constant(_):
    raise ValueError('NONFINITE_JSON')


def read_pinned(path, pin=PIN):
    path = Path(path).absolute()
    for p in (path, *path.parents):
        st = p.lstat()
        require(not stat.S_ISLNK(st.st_mode) and not
                (getattr(st, 'st_file_attributes', 0) & 0x400), 'REPARSE_PATH')
    require(path.is_file() and path.stat().st_size <= LIMIT, 'REPORT_SIZE_OR_TYPE')
    with path.open('rb') as f:
        raw = f.read(LIMIT + 1)
    require(len(raw) <= LIMIT, 'REPORT_SIZE')
    require(hashlib.sha256(raw).hexdigest() == pin, 'PARENT_HASH_MISMATCH')
    return json.loads(raw, object_pairs_hook=unique, parse_constant=bad_constant)


def inventory(root):
    counts = Counter(); full = 0; nodes = 0; stack = [root]
    while stack:
        value = stack.pop(); nodes += 1
        require(nodes <= 4000000, 'INVENTORY_BUDGET')
        if isinstance(value, dict):
            found = {name for name, aliases in ALIASES.items()
                     if any(k in value and value[k] is not None for k in aliases)}
            counts.update(found)
            full += found == set(ALIASES)
            stack.extend(v for v in value.values() if isinstance(v, (dict, list)))
        elif isinstance(value, list):
            stack.extend(v for v in value if isinstance(v, (dict, list)))
    return {'containers_scanned': nodes, 'nonnull_alias_row_counts':
            {k: counts[k] for k in sorted(ALIASES)}, 'all_aliases_same_row_count': full}


def audit(report):
    require(type(report) is dict, 'REPORT_TYPE')
    for k, expected in EXPECTED.items():
        v = report.get(k)
        require(type(v) is type(expected) and v == expected, 'PARENT_SCOPE_' + k)
    for k, count in [('fits', 32), ('summaries', 16)]:
        require(type(report.get(k)) in (list, dict) and len(report[k]) == count,
                'PARENT_COUNT_' + k)
    require(type(report.get('window_records')) in (list, dict), 'WINDOW_RECORD_SCOPE')
    sections = {k: {'container_type': type(report[k]).__name__,
                    'top_level_count': len(report[k]), **inventory(report[k])}
                for k in ('fits', 'summaries', 'window_records')}
    return {'status': 'V119B_REPORT_INTAKE_COMPLETE', 'parent_sha256': PIN,
            'matrix_rows': 1005064, 'model_fit_runs_parent': 32,
            'matched_groups_parent': 16, 'sections': sections,
            'historical_execution_evidence_verified': False,
            'cost_reprice_status': 'BLOCKED', 'model_selection_status': 'BLOCKED',
            'new_model_fit_runs': 0, 'new_hyperparameter_search_runs': 0,
            'approved_training_rows': 0, 'approved_execution_labels': 0,
            'approved_total_return_labels': 0, 'trade_authorized': False,
            'model_release': 'BLOCKED'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report', required=True, type=Path)
    args = p.parse_args()
    try:
        result = audit(read_pinned(args.report))
    except (ValueError, OSError, RecursionError) as e:
        # Avoid paths, report contents and parser excerpts in terminal logs.
        print('V119B BLOCKED:', type(e).__name__)
        return 1
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
