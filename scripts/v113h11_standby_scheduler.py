"""V113H.11 standby scheduled entry. No vault/network/research in either mode.

Separate host selection and explicit credential provisioning are prerequisites
for an active research scheduler. This entry deliberately remains read-only.
"""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
from scripts import v113h10_windows_credential as c

m=c.m;o=c.o;v=c.v;f=c.f;require=c.require
PARENT_NAME="v113h10-credential-preflight-20261205-170822-464.json"
PARENT_SHA="0df7a46f68724b0742a942b154679cb3f359506a8d43f7f325a547dd3f47c8da"
TASK_NAME="TwStockAI-V113H11-Standby"
PLAN={"task_name":TASK_NAME,"enabled":False,"logon_type":"Interactive",
    "run_level":"Limited","multiple_instances":"IgnoreNew","start_when_available":False,
    "execution_limit_minutes":10,"mode":"READ_ONLY_STANDBY",
    "research_run_authorized":False,"real_credential_provisioned":False}

def preflight(root):
    c.preflight(root)
    p=v.c.b.a.pinned(m.safe_file(root/PARENT_NAME,root),PARENT_SHA,1024*1024)
    require(p["status"]=="V113H10_WINDOWS_CREDENTIAL_PREFLIGHT_COMPLETE"
        and p["synthetic_dpapi_roundtrip"] is True and p["ciphertext_tamper_rejected"] is True
        and p["wrong_entropy_rejected"] is True and p["real_credential_provisioned"] is False
        and p["scheduler_installed"] is False and p["model_release"]=="BLOCKED","PARENT_SCOPE")
    return p

def observe(root,now):
    r=m.progress(root,now)
    return {**r,"mode":"READ_ONLY_STANDBY","research_run_authorized":False,
        "credential_opened":False,"network_requested":False,"trade_authorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument("--standby",action="store_true")
    group.add_argument("--output",type=Path)
    z=p.parse_args();root=z.root.absolute()
    preflight(root)
    now=datetime.now(timezone.utc)
    if z.standby:
        try:r=observe(root,now)
        except (ValueError,KeyError,TypeError,OSError):
            r={"status":"INTEGRITY_REVIEW","mode":"READ_ONLY_STANDBY",
                "research_run_authorized":False,"credential_opened":False,
                "network_requested":False,"trade_authorized":False,"model_release":"BLOCKED"}
        print(json.dumps(r,indent=2,allow_nan=False))
        return 0 if r["status"]=="WAITING_SCHEDULE" else 2
    out=z.output.absolute()
    require(out.parent==root and out.suffix==".json" and not m.present(out),"OUTPUT_SCOPE")
    plans=m.schedule()
    require(len(plans)==18,"PLAN_COUNT")
    health=observe(root,now)
    r={"status":"V113H11_STANDBY_PLAN_COMPLETE","parent_sha256":PARENT_SHA,
        "plan":PLAN,"schedule":plans,"schedule_sha256":v.a.digest(plans),
        "health":health,"scheduler_installed":False,"live_scheduler_enabled":False,
        "real_vaults_opened":0,"http_requests":0,"production_neon_writes":0,
        "line_messages_sent":0,"orders_submitted":0,"trade_authorized":False,
        "profitability_verified":False,"model_release":"BLOCKED"}
    o.write(out,r);print(json.dumps({**r,"report_sha256":f.file_sha(out)},indent=2,allow_nan=False))
    return 0

if __name__=="__main__":raise SystemExit(main())
