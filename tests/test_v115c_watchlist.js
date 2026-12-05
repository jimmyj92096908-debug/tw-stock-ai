"use strict";
const {test}=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");
const html=fs.readFileSync(path.join(__dirname,"../app_v115/watchlist.html"),"utf8");
const js=html.match(/<script>([\s\S]*?)<\/script>/)[1];
const core=js.match(/\/\/ BEGIN WATCHLIST CORE([\s\S]*?)\/\/ END WATCHLIST CORE/)[1];
const c=vm.createContext({});
vm.runInContext(core,c);
const run=s=>vm.runInContext(s,c);
test("entire browser script parses",()=>{new vm.Script(js)});
test("initial and persisted watchlists",()=>{
    assert.equal(run("decodeWatch(null).size"),0);
    assert.equal(run("decodeWatch('[\"twse:2330\",\"twse:2330\",\"tpex:6488\"]').size"),2);
});
test("invalid storage and exclusions fail closed",()=>{
    for(const raw of ['{}','bad','["twse:1589"]','["tpex:1808"]','["twse:abc"]','["unknown:2330"]']){
        assert.throws(()=>run("decodeWatch("+JSON.stringify(raw)+")"));
    }
});
test("toggle is nonmutating and market qualified",()=>{
    assert.equal(run("(()=>{const s=new Set(['twse:2330']);const n=changeWatch(s,'tpex:2330');return s.size===1&&n.size===2&&changeWatch(n,'twse:2330').size===1})()"),true);
});
test("capacity rejects additions but allows removal",()=>{
    assert.equal(run("(()=>{const s=new Set(Array.from({length:200},(_,i)=>'twse:'+String(2000+i)));return changeWatch(s,'twse:2000').size})()"),199);
    assert.throws(()=>run("changeWatch(new Set(Array.from({length:200},(_,i)=>'twse:'+String(2000+i))),'twse:9999')"),/WATCH_LIMIT/);
});
test("chip history excludes other markets and future dates, missing is null",()=>{
    const groups=[
        {market:"twse",date:"2026-12-01",details:{"2330":{chip_source_date:"2026-11-30",factors:{foreign_net20_over_volume20_lag1:.1,trust_net20_over_volume20_lag1:0}}}},
        {market:"twse",date:"2026-12-02",details:{}},
        {market:"tpex",date:"2026-12-02",details:{}},
        {market:"twse",date:"2026-12-03",details:{}}];
    const rows=JSON.parse(run("JSON.stringify(chipRows("+JSON.stringify(groups)+",'twse','2330','2026-12-02'))"));
    assert.deepEqual(rows,[{date:"2026-12-01",source:"2026-11-30",values:[.1,0,null]},{date:"2026-12-02",source:null,values:[null,null,null]}]);
});
