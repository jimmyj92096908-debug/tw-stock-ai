import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from scripts import v111_tpex_classification_events as b

def html(number):
    title="財團法人中華民國證券櫃檯買賣中心　公告"
    if number=="11202011201":
        body="發文日期：中華民國112年5月23日　發文字號："+number+" 自112年7月3日起實施。"
        body+="二、本次計有56家上櫃公司調整產業類別（明細如附件）："
        for i,(k,ids) in enumerate(list(b.NEW_2023.items())[:4],1):
            body+=f"{i}、{k}："+"、".join("公司("+s+")" for s in ids.split())+f"，共計{len(ids.split())}家。"
        body+="(二)其他調整產業類別情形："
        body+="；".join("調整至「"+k+"」計有"+"及".join("公司("+s+")" for s in ids.split())+"等公司" for k,ids in list(b.NEW_2023.items())[4:])+"。"
        body+="三、本次計有30家興櫃公司調整至新增產業類別：公司(2949)"
    else:
        body="發文日期：中華民國115年5月19日　發文字號："+number+" 自115年6月1日起實施。"
        body+="".join(f"公司（股票代號：{s}）由「{old}」調整為「{new}」。" for s,old,new in b.CHANGES_2026)
    return ("<html><head><style>ignore</style></head><body>"+title+body+"</body></html>").encode("utf-8")

def events():
    return [e for num in b.SOURCES for e in b.events_from_text(num,b.document_text(html(num),num))]

def factors():
    return [{"market":"tpex","date":d,"sector_label":label,"model_admitted":False,
        "historical_available_at":None,"source_sha256":"fixture","common_price_rank_score":"50",
        "windows":{"20":None,"60":None,"120":None}}
        for d in ("2023-06-30","2023-07-03","2026-05-29","2026-06-01")
        for label in sorted(set(b.LABELS.values())-{None})]

class ClassificationEvents(unittest.TestCase):
    def test_notice_parity_and_exclusion(self):
        z=events()
        self.assertEqual(len(z),69)
        self.assertEqual(sum(e["old_category"] is None for e in z),56)
        self.assertNotIn("2949",{e["stock_id"] for e in z})
        self.assertNotIn("1589",{e["stock_id"] for e in z})

    def test_notice_tamper(self):
        for num,old,new in (("11202011201","3085","3086"),("11502011171","鋼鐵工業","其他"),
                            ("11202011201","112年7月3日","112年7月4日")):
            raw=html(num).replace(old.encode(),new.encode())
            with self.assertRaises(ValueError):
                b.events_from_text(num,b.document_text(raw,num))

    def test_links_never_infer_prior_or_missing_index(self):
        z=b.link(events(),factors())
        self.assertEqual(len(z),82)
        self.assertEqual(sum(r["link_status"]=="NO_ARCHIVED_INDEX" for r in z),8)
        self.assertEqual(sum(r["side"]=="PRE_EFFECTIVE" for r in z),13)
        self.assertTrue(all(r["date"]!="2023-06-30" for r in z))
        self.assertTrue(all(r["model_admitted"] is False and r["historical_available_at"] is None
            and r["historical_membership_verified"] is False for r in z))
        self.assertTrue(all(r["windows"] is None for r in z if r["link_status"]=="NO_ARCHIVED_INDEX"))

    def test_missing_and_wrong_market(self):
        z=factors()
        bad=[r for r in z if not(r["date"]=="2026-06-01" and r["sector_label"]=="半導體業")]
        with self.assertRaisesRegex(ValueError,"MISSING_INDEX_ROW"):b.link(events(),bad)
        ev=events();ev[0]["market"]="twse"
        with self.assertRaisesRegex(ValueError,"EVENT_SCOPE"):b.link(ev,z)

    def test_cache_replay_and_tamper(self):
        with TemporaryDirectory() as tmp:
            store=Path(tmp)
            calls=[];pauses=[]
            def get(num):calls.append(num);return html(num)
            z,receipts,count=b.load_sources(store,2,fetcher=get,pause=pauses.append)
            self.assertEqual(count,2)
            self.assertEqual(calls,list(b.SOURCES))
            self.assertEqual(pauses,[5])
            again,again_receipts,count=b.load_sources(store,0,fetcher=lambda _:self.fail("network"))
            self.assertEqual((z,receipts),(again,again_receipts))
            self.assertEqual(count,0)
            (store/"11202011201"/"source.html").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError,"RECEIPT_PARITY"):b.load_sources(store,0)

    def test_catalog_hash(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"catalog.json";path.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError,"INPUT_SHA"):b.gate(path)


    def test_first_run_creates_store_and_replays(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).absolute()
            catalog=root/"catalog.json"
            store=root/"v111b-tpex-classification-source"
            prior={"rows":factors(),"event_stock_count":47,"event_candidate_rows":94}
            calls=[]
            real_load=b.load_sources
            def load(path,limit):
                self.assertTrue(path.is_dir())
                def get(num):
                    calls.append(num)
                    return html(num)
                return real_load(path,limit,fetcher=get,pause=lambda _:None)
            with patch.object(b,"gate",return_value=prior),patch.object(b,"load_sources",side_effect=load):
                first=b.run(root,catalog,store,2)
                self.assertEqual(first["tpex_event_count"],69)
                self.assertEqual(first["tpex_index_linked_rows"],74)
                self.assertEqual(first["http_requests"],2)
                self.assertEqual(first["approved_training_rows"],0)
                self.assertEqual(first["model_release"],"BLOCKED")
                again=b.run(root,catalog,store,0)
                self.assertEqual(again,{**first,"http_requests":0})
                self.assertEqual(calls,list(b.SOURCES))

    def test_missing_offline_and_invalid_catalog_do_not_create_store(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).absolute()
            catalog=root/"catalog.json"
            store=root/"v111b-tpex-classification-source"
            with patch.object(b,"gate",side_effect=ValueError("INVALID_CATALOG")) as gate:
                with self.assertRaisesRegex(ValueError,"SOURCE_STORE_NOT_SAVED"):
                    b.run(root,catalog,store,0)
                gate.assert_not_called()
                with self.assertRaisesRegex(ValueError,"INVALID_CATALOG"):
                    b.run(root,catalog,store,2)
                self.assertFalse(store.exists())

    def test_store_file_and_reparse_rejected(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).absolute()
            catalog=root/"catalog.json"
            store=root/"v111b-tpex-classification-source"
            store.write_bytes(b"keep")
            with patch.object(b,"gate") as gate:
                with self.assertRaisesRegex(ValueError,"STORE_SCOPE"):
                    b.run(root,catalog,store,2)
                gate.assert_not_called()
            self.assertEqual(store.read_bytes(),b"keep")
            store.unlink();store.mkdir()
            original=b.p._is_reparse
            with patch.object(b.p,"_is_reparse",side_effect=lambda q:q==store or original(q)),patch.object(b,"gate") as gate:
                with self.assertRaisesRegex(ValueError,"STORE_SCOPE"):
                    b.run(root,catalog,store,2)
                gate.assert_not_called()

if __name__=="__main__":unittest.main()
