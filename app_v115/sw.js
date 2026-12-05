"use strict";
// Never cache a page, API response, or private research data.
// A failed navigation shows only a generic service-unavailable message.
self.addEventListener("install",event=>event.waitUntil(self.skipWaiting()));
self.addEventListener("activate",event=>event.waitUntil(self.clients.claim()));
self.addEventListener("fetch",event=>{
    const req=event.request;
    const url=new URL(req.url);
    if(req.method!=="GET"||url.origin!==self.location.origin||req.mode!=="navigate"||url.pathname!=="/")return;
    event.respondWith(fetch(req,{cache:"no-store"}).catch(()=>new Response(
        "台股 AI：本機服務尚未啟動或無法連線。請啟動研究 APP 後重新整理。未載入任何研究資料。",
        {status:503,headers:{"Content-Type":"text/plain; charset=utf-8","Cache-Control":"no-store","X-Content-Type-Options":"nosniff"}})));
});
