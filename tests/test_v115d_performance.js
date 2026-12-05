"use strict";
const {test}=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");
const html=fs.readFileSync(path.join(__dirname,"../app_v115/performance.html"),"utf8");
const js=html.match(/<script>([\s\S]*?)<\/script>/)[1];
const core=js.match(/\/\/ BEGIN PERFORMANCE CORE([\s\S]*?)\/\/ END PERFORMANCE CORE/)[1];
const c=vm.createContext({});
vm.runInContext(core,c);
const run=s=>vm.runInContext(s,c);
test("browser script parses",()=>{new vm.Script(js)});
test("money and returns preserve unknown versus zero",()=>{
    assert.equal(run("money(null)"),"—");
    assert.equal(run("money(0)"),"0.00");
    assert.equal(run("money(100000000)"),"1,000,000.00");
    assert.equal(run("pct(null)"),"尚未完成");
    assert.equal(run("pct(0)"),"0.00%");
});
test("position filter does not merge research windows",()=>{
    const rows=JSON.parse(run("JSON.stringify(filterPositions([{stock_id:'2330'},{stock_id:'2317'}],'2330'))"));
    assert.deepEqual(rows,[{stock_id:"2330"}]);
});
