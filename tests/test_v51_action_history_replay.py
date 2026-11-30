import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from scripts.v51_action_history_replay import replay_pair
from scripts.v51_action_history_pilot import plan,parameters,SOURCES,inspect
from tests.test_v51_action_history_pilot import payload

def fixture(folder,raw):
    target=plan()[2]
    m,k,a,b=target
    stem=f"{m}-{k}-{a.isoformat()[:7]}"
    receipt={"market":m,"kind":k,"source":SOURCES[m,k],"start":a.isoformat(),"end":b.isoformat(),
             "params":parameters(m,a,b),"research_only":True,"response_sha256":hashlib.sha256(raw).hexdigest()}
    (folder/(stem+".response.json")).write_bytes(raw)
    (folder/(stem+".receipt.json")).write_text(json.dumps(receipt))
    status,found,n,outside=inspect(raw,m,k,a,b)
    return target,{**receipt,"status":status,"source_rows":n,"outside_rows":outside,"candidate_occurrences":len(found)},stem

class Replay(unittest.TestCase):
    def test_original_status_not_overridden_for_admission(self):
        with TemporaryDirectory() as root:
            f=Path(root)
            obj=json.loads(payload())
            obj["stat"]="ok"
            target,evidence,_=fixture(f,json.dumps(obj).encode())
            found,diagnostic=replay_pair(f,target,evidence)
            self.assertEqual(found,[])
            self.assertEqual(diagnostic["quarantined_structural_candidates"],1)
            self.assertEqual(diagnostic["stat_text"],"ok")
    def test_valid_replay_and_tamper(self):
        with TemporaryDirectory() as root:
            f=Path(root)
            target,evidence,stem=fixture(f,payload())
            self.assertEqual(len(replay_pair(f,target,evidence)[0]),1)
            with self.assertRaises(ValueError):
                replay_pair(f,target,{**evidence,"candidate_occurrences":0})
            (f/(stem+".response.json")).write_bytes(payload()+b" ")
            with self.assertRaises(ValueError):
                replay_pair(f,target,evidence)
    def test_structural_outside_period_quarantined(self):
        with TemporaryDirectory() as root:
            f=Path(root)
            obj=json.loads(payload("111/07/01"))
            obj["stat"]="ok"
            target,evidence,_=fixture(f,json.dumps(obj).encode())
            found,diagnostic=replay_pair(f,target,evidence)
            self.assertEqual(found,[])
            self.assertEqual(diagnostic["structure_only_status"],"outside_requested_period")
            self.assertEqual(diagnostic["quarantined_structural_candidates"],0)
