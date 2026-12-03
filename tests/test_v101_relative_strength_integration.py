import unittest
from datetime import date,timedelta
from decimal import Decimal as D
from scripts import v101_relative_strength_integration as v

def fixture():
    cal=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(125)]
    stocks=[]; refs=[]; mem=[]
    for m,s,step in (("twse","2330",2),("twse","2317",1),("twse","2303",1),("tpex","6488",3),("tpex","3105",1)):
        rows=[{"date":d,"open":100+i*step,"high":101+i*step,"low":99+i*step,"close":100+i*step} for i,d in enumerate(cal)]
        stocks.append({"market":m,"stock_id":s,"price_basis":"raw","rows":rows})
        mem.append({"market":m,"stock_id":s,"effective_date":cal[0],"observed_date":cal[0],"sector":"electronics"})
    for m,kind,code,step in (("twse","market","TAIEX",1),("tpex","market","OTC",2),("twse","sector","electronics",1),("tpex","sector","electronics",1)):
        refs.extend({"market":m,"kind":kind,"code":code,"date":d,"observed_date":d,
                     "close":100+i*step,"basis":"price_return","source":"synthetic"} for i,d in enumerate(cal))
    roster=[(x["market"],x["stock_id"]) for x in stocks]
    return cal,stocks,refs,mem,roster

def run(c,s,r,m,u,**kw):
    return v.analyze(c,s,r,m,as_of=c[-1],expected_roster=u,**({"min_cohort":2}|kw))

def row(a,s):
    return next(x for x in a["rows"] if x["stock_id"]==s)

class RelativeStrength(unittest.TestCase):
    def test_market_specific_and_sector(self):
        a=run(*fixture())
        x=row(a,"6488")["fields"]
        self.assertAlmostEqual(float(x["rs_market120"]),(472/112)/(348/108)-1)
        self.assertAlmostEqual(float(x["rs_sector120"]),(472/112)/(224/104)-1)
        self.assertEqual(D(row(a,"2317")["fields"]["rs_market60"]),0)
    def test_ties_and_market_separation(self):
        a=run(*fixture())
        self.assertEqual(D(row(a,"2330")["ranks"]["rs_market20"]),1)
        self.assertEqual(D(row(a,"2317")["ranks"]["rs_market20"]),D(".25"))
        self.assertEqual(D(row(a,"2303")["ranks"]["rs_market20"]),D(".25"))
        self.assertEqual(D(row(a,"6488")["ranks"]["rs_market20"]),1)
    def test_late_observed_reference(self):
        c,s,r,m,u=fixture()
        for x in r:
            if x["market"]=="twse" and x["kind"]=="market" and x["date"]==c[-2]:
                x["observed_date"]="2025-01-01"
        a=run(c,s,r,m,u)
        self.assertIsNone(row(a,"2330")["fields"]["rs_market20"])
        self.assertIsNotNone(row(a,"6488")["fields"]["rs_market20"])
    def test_missing_reference_not_imputed(self):
        c,s,r,m,u=fixture()
        r=[x for x in r if not (x["market"]=="twse" and x["kind"]=="market" and x["date"]==c[-40])]
        f=row(run(c,s,r,m,u),"2330")["fields"]
        self.assertIsNotNone(f["rs_market20"])
        self.assertIsNone(f["rs_market60"])
    def test_future_membership_not_used(self):
        c,s,r,m,u=fixture()
        m.append({**m[0],"sector":"new","effective_date":c[-2],"observed_date":"2025-01-01"})
        self.assertEqual(row(run(c,s,r,m,u),"2330")["membership"]["sector"],"electronics")
    def test_unknown_membership(self):
        c,s,r,m,u=fixture()
        m.append({**m[0],"effective_date":c[-1],"observed_date":c[-1],"sector":None})
        a=run(c,s,r,m,u)
        self.assertEqual(a["missing_sector_membership"],1)
        self.assertIsNone(row(a,"2330")["fields"]["rs_sector20"])
        self.assertIsNotNone(row(a,"2330")["fields"]["rs_market20"])
    def test_missing_stock_conservation(self):
        c,s,r,m,u=fixture()
        a=run(c,s[1:],r,m,u)
        self.assertEqual(a["expected_roster"],5)
        self.assertEqual(a["stock_histories"],4)
        x=next(x for x in a["cohorts"] if x["market"]=="twse" and x["kind"]=="market" and x["horizon"]==20)
        self.assertEqual((x["expected"],x["numeric"],x["missing"],x["ranked"]),(3,2,1,2))
        self.assertIsNone(row(a,"2330")["ranks"]["rs_market20"])
    def test_minimum_cohort(self):
        a=run(*fixture(),min_cohort=4)
        self.assertIsNone(row(a,"2330")["ranks"]["rs_market20"])
        self.assertIsNotNone(row(a,"2330")["fields"]["rs_market20"])
    def test_duplicate_reference(self):
        c,s,r,m,u=fixture()
        with self.assertRaisesRegex(ValueError,"BENCHMARK_DUPLICATE"):
            run(c,s,r+[r[0]],m,u)
    def test_wrong_market_and_basis(self):
        c,s,r,m,u=fixture()
        r[0]["code"]="OTC"
        with self.assertRaisesRegex(ValueError,"BENCHMARK_MARKET"):
            run(c,s,r,m,u)
        c,s,r,m,u=fixture()
        r[0]["basis"]="total_return"
        with self.assertRaisesRegex(ValueError,"BENCHMARK_BASIS_OR_SOURCE"):
            run(c,s,r,m,u)
    def test_membership_conflict(self):
        c,s,r,m,u=fixture()
        with self.assertRaisesRegex(ValueError,"MEMBERSHIP_CONFLICT"):
            run(c,s,r,m+[{**m[0],"sector":"other"}],u)
    def test_excluded_and_duplicate_identity(self):
        c,s,r,m,u=fixture()
        with self.assertRaisesRegex(ValueError,"STOCK_IDENTITY"):
            run(c,s,r,m,u+[("twse","1589")])
        with self.assertRaisesRegex(ValueError,"ROSTER"):
            run(c,s,r,m,u+u[:1])
        with self.assertRaisesRegex(ValueError,"STOCK_SCOPE"):
            run(c,s+s[:1],r,m,u)
    def test_mixed_reference_source(self):
        c,s,r,m,u=fixture()
        r[0]["source"]="another"
        with self.assertRaisesRegex(ValueError,"BENCHMARK_SOURCE_MIX"):
            run(c,s,r,m,u)
    def test_old_membership_conflict_after_newer(self):
        c,s,r,m,u=fixture()
        newer={**m[0],"effective_date":c[-1],"observed_date":c[-1]}
        with self.assertRaisesRegex(ValueError,"MEMBERSHIP_CONFLICT"):
            run(c,s,r,[newer]+m+[{**m[0],"sector":"other"}],u)
    def test_no_false_release(self):
        a=run(*fixture())
        self.assertFalse(a["historical_availability_verified"])
        self.assertFalse(a["source_authenticity_verified"])
        self.assertFalse(a["trade_authorized"])
        self.assertEqual(a["model_release"],"BLOCKED")
        self.assertEqual(a["approved_training_rows"],0)

if __name__=="__main__":
    unittest.main()
