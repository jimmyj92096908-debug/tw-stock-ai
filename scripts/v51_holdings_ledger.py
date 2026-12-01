"""Opt-in immutable encrypted holdings snapshots; no account or transaction ledger."""
import hashlib
import hmac
import os
from pathlib import Path
import re
from scripts.v51_portfolio import parse_holdings
from scripts.v51_next_lagged_chip import seal,open_state
from scripts.v51_daily_bundle import file_meta
from scripts.v51_archive_reconcile import _is_reparse

PATTERN=re.compile(r"v51-holdings-([0-9]{6})\.v51seed")
LIMIT=65536
MAX_VERSIONS=1000

class Ledger:
    def __init__(self,root,secret):
        self.root=Path(os.path.abspath(root))
        if not self.root.is_dir() or any(_is_reparse(p) or os.path.lexists(p/".git") for p in (self.root,*self.root.parents)):
            raise ValueError("HOLDINGS_ROOT")
        self.key=hmac.digest(secret,b"V51 private holdings ledger key v1","sha256")

    def paths(self):
        found={}
        for p in self.root.glob("v51-holdings-*.v51seed"):
            m=PATTERN.fullmatch(p.name)
            if not m or _is_reparse(p) or not p.is_file():
                raise ValueError("HOLDINGS_PATH")
            found[int(m.group(1))]=p
            if len(found)>MAX_VERSIONS:
                raise ValueError("HOLDINGS_LIMIT")
        if sorted(found)!=list(range(1,len(found)+1)):
            raise ValueError("HOLDINGS_SEQUENCE")
        return [found[i] for i in sorted(found)]

    def latest(self):
        rows=[]
        parent=None
        paths=self.paths()
        for i,p in enumerate(paths,1):
            meta=file_meta(self.root,p,LIMIT)
            with p.open("rb") as f:
                raw=f.read(LIMIT+1)
            sha=hashlib.sha256(raw).hexdigest()
            if len(raw)>LIMIT or sha!=meta["sha256"]:
                raise ValueError("HOLDINGS_DRIFT")
            obj=open_state(raw,self.key)
            if (not isinstance(obj,dict) or set(obj)!={"schema","version","parent_sha256","holdings"}
                or obj["schema"]!="V51_HOLDINGS_SNAPSHOT_V1" or type(obj["version"]) is not int
                or obj["version"]!=i or obj["parent_sha256"]!=parent or not isinstance(obj["holdings"],str)):
                raise ValueError("HOLDINGS_BINDING")
            rows=parse_holdings(obj["holdings"])
            if file_meta(self.root,p,LIMIT)!=meta:
                raise ValueError("HOLDINGS_DRIFT")
            parent=sha
        if self.paths()!=paths:
            raise ValueError("HOLDINGS_CONCURRENT_UPDATE")
        return rows,len(paths),parent

    def save(self,rows):
        text="\n".join(f"{s} {q} {c:f}" for s,q,c in rows)
        if parse_holdings(text)!=rows:
            raise ValueError("HOLDINGS_INPUT")
        _,version,parent=self.latest()
        if version>=MAX_VERSIONS:
            raise ValueError("HOLDINGS_LIMIT")
        new=version+1
        path=self.root/f"v51-holdings-{new:06d}.v51seed"
        obj={"schema":"V51_HOLDINGS_SNAPSHOT_V1","version":new,"parent_sha256":parent,"holdings":text}
        # Existing exclusive hardlink publication and authenticated readback.
        sha=seal(path,self.key,obj)
        actual,n,digest=self.latest()
        if actual!=rows or n!=new or digest!=sha:
            raise ValueError("HOLDINGS_SAVE_NOT_CONFIRMED")
        return new
