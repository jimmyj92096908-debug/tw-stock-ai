"""Pinned V119A research replay with selection-only instrumentation.
Never imports or executes the masked review. --run explicitly executes the
previously recovered, pinned source with its original dependencies.
No per-stock export; original report writing is replaced by parity checks.
"""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'v119d_source_review'))
from review_source import read_source, Mask, read_pinned, audit, SOURCE_PIN
from selection_capture import Capture

MASK_PIN='b5a36ea193187ac43d71de49e04265b846f41ea78d2a5551eaa5ab3b2efa2e64'
PREFIX='_v119e_'

def require(ok, msg):
    if not ok: raise ValueError(msg)

def hook(s): return ast.parse(s).body[0]

def one(items,code):
    require(len(items)==1,code);return items[0]

def instrument(source, mask_pin=MASK_PIN):
    masked=ast.parse(source); mask=Mask();mask.visit(masked)
    review='# MASKED STATIC REVIEW ONLY; DO NOT EXECUTE\n'+ast.unparse(masked)+'\n'
    require(hashlib.sha256(review.encode()).hexdigest()==mask_pin,'MASK_PIN')
    names={v:k for k,v in mask.names.items()}
    def n(k): return names['masked_id_'+str(k)]
    tree=ast.parse(source)
    require(not any(isinstance(x,ast.Name) and x.id.startswith(PREFIX) for x in ast.walk(tree)),'RESERVED_NAME')
    callback=one([x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name==n(77)],'CALLBACK')
    require(len(callback.args.args)==6,'CALLBACK_ARGS')
    args=[a.arg for a in callback.args.args]
    callback.body.insert(1,hook(f'_v119e_capture.key({args[0]}, {args[1]}, {args[2]}, {args[5]})'))
    evaluate=one([x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name==n(122)],'EVALUATE')
    marketloop=one([x for x in evaluate.body if isinstance(x,ast.For)],'MARKET_LOOP')
    selected=one([x for x in marketloop.body if isinstance(x,ast.Assign) and any(isinstance(t,ast.Name) and t.id==n(129) for t in x.targets)],'SELECTION')
    marketloop.body.insert(marketloop.body.index(selected)+1,hook(f'_v119e_capture.select(market, {n(129)}, y)'))
    # Locate the only original loop calling the evaluator in real evaluation.
    forloop=one([x for x in ast.walk(tree) if isinstance(x,ast.For) and isinstance(x.iter,ast.Call) and isinstance(x.iter.func,ast.Name) and x.iter.func.id==n(122)],'REAL_EVAL_LOOP')
    parents=[x for x in ast.walk(tree) if hasattr(x,'body') and isinstance(x.body,list) and forloop in x.body]
    parent=one(parents,'REAL_EVAL_PARENT'); at=parent.body.index(forloop)
    parent.body.insert(at,hook(f'_v119e_capture.begin({n(65)}, {n(73)}, {n(59)}, {n(147)}, y, {n(123)})'))
    require(len(forloop.body)==1 and isinstance(forloop.body[0],ast.Expr),'RECORD_APPEND_SCOPE')
    forloop.body.append(hook('_v119e_capture.window(records[-1])'))
    parent.body.insert(at+2,hook('_v119e_capture.end()'))
    # The original mkdir/report write block is removed entirely.
    out=one([x for x in tree.body if isinstance(x,ast.Assign) and any(isinstance(t,ast.Name) and t.id==n(164) for t in x.targets)],'OUTPUT_BOUNDARY')
    tree.body=tree.body[:tree.body.index(out)]
    tree.body.append(hook('_v119e_result = _v119e_capture.finish(fit_records, records, summaries, _v119e_parent)'))
    return compile(ast.fix_missing_locations(tree),'<pinned-v119e-replay>','exec')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True);p.add_argument('--report',type=Path,required=True)
    p.add_argument('--base',type=Path);p.add_argument('--vault',type=Path);p.add_argument('--repo-commit');p.add_argument('--run',action='store_true')
    a=p.parse_args()
    try:
        source=read_source(a.source); parent=read_pinned(a.report); audit(parent)
        require(len(parent['window_records'])==752,'WINDOW_COUNT')
        code=instrument(source)
        if not a.run:
            print(json.dumps(dict(status='V119E_INSTRUMENTATION_READY',source_sha256=SOURCE_PIN,source_executed=False,model_release='BLOCKED')));return 0
        require(a.base and a.vault and a.repo_commit and len(a.repo_commit)==40 and all(c in '0123456789abcdef' for c in a.repo_commit),'RUN_SCOPE')
        def git(*args): return subprocess.check_output(['git',*args],text=True).strip()
        require(git('rev-parse','HEAD')==a.repo_commit and not git('status','--porcelain','--untracked-files=normal'),'ORIGINAL_WORKTREE')
        require(Path(git('rev-parse','--show-toplevel')).resolve()==Path.cwd().resolve(),'WORKTREE_ROOT')
        require(a.base.is_dir() and a.vault.is_file(),'PRIVATE_INPUT')
        # Match original stdin invocation: working directory first on import path.
        sys.path.insert(0,str(Path.cwd()));sys.argv=['-',str(a.base),str(a.vault)]
        env={'__name__':'__main__','_v119e_capture':Capture(r['signal_date'] for r in parent['window_records']), '_v119e_parent':parent}
        exec(code,env)
        require(read_source(a.source)==source and read_pinned(a.report)==parent,'PARENT_CHANGED')
        result=env['_v119e_result'];result.update(source_sha256=SOURCE_PIN,dependency_commit=a.repo_commit,actual_replay_fit_runs=len(env['fit_records']),original_execution_identity_verified=False)
        print(json.dumps(result,indent=2,sort_keys=True));return 0
    except Exception as e:
        print('V119E BLOCKED:',type(e).__name__);return 1

if __name__=='__main__':raise SystemExit(main())
