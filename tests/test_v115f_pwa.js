"use strict";
const {test}=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const dir=path.join(__dirname,"../app_v115");
const html=fs.readFileSync(path.join(dir,"pwa.html"),"utf8");
const sw=fs.readFileSync(path.join(dir,"sw.js"),"utf8");
test("PWA browser script and worker parse",()=>{
    new vm.Script(html.match(/<script>([\s\S]*?)<\/script>/)[1]);
    new vm.Script(sw);
});
function worker(fetch){
    const handlers={};
    vm.runInNewContext(sw,{self:{location:{origin:"http://127.0.0.1:8767"},
        addEventListener:(name,fn)=>handlers[name]=fn},URL,Response,fetch});
    return handlers.fetch;
}
test("API and other routes are not intercepted",()=>{
    const fn=worker(()=>{throw Error("must not fetch")});
    for(const req of [
        {method:"GET",url:"http://127.0.0.1:8767/api/research",mode:"cors"},
        {method:"POST",url:"http://127.0.0.1:8767/",mode:"navigate"},
        {method:"GET",url:"https://example.test/",mode:"navigate"},
        {method:"GET",url:"http://127.0.0.1:8767/icon-192.png",mode:"no-cors"}]){
        fn({request:req,respondWith:()=>{throw Error("unexpected intercept")}});
    }
});
test("navigation uses network without cache and fails closed",async()=>{
    let result,opts;
    const req={method:"GET",url:"http://127.0.0.1:8767/",mode:"navigate"};
    worker(async(r,o)=>{opts=o;return new Response("fresh")})({request:req,respondWith:p=>result=p});
    assert.equal(await (await result).text(),"fresh");
    assert.equal(opts.cache,"no-store");
    worker(async()=>{throw Error("offline")})({request:req,respondWith:p=>result=p});
    const r=await result;
    assert.equal(r.status,503);
    assert.equal(r.headers.get("Cache-Control"),"no-store");
    assert.match(await r.text(),/未載入任何研究資料/);
});
