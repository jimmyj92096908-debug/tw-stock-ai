import test from 'node:test';
import assert from 'node:assert/strict';
import {createHmac} from 'node:crypto';
import {buildReplyMessages,buildRichMenu,menuCommands,isPrivateUiOwner} from '../private-presentation.mjs';
import {parseStockCode} from '../handler.mjs';
import {createSingleAccountCandidate} from '../single-account-candidate.mjs';
const owner='U'+'a'.repeat(32);
test('nine buttons map to existing exact commands, fully cover menu, no overlap',()=>{
 const m=buildRichMenu();
 assert.deepEqual(m.size,{width:2500,height:1686});
 assert.equal(m.selected,false);
 assert.equal(m.areas.length,9);
 assert.equal(m.areas.reduce((a,b)=>a+b.bounds.width*b.bounds.height,0),2500*1686);
 for(const [i,a] of m.areas.entries()){
  const b=a.bounds;assert.ok(b.x>=0&&b.y>=0&&b.x+b.width<=2500&&b.y+b.height<=1686);
  assert.equal(a.action.text,menuCommands()[i]);
  assert.ok(['list','help','status','research','market','strategy'].includes(parseStockCode(a.action.text).kind));
  for(const other of m.areas.slice(i+1)){
   const o=other.bounds;assert.ok(b.x+b.width<=o.x||o.x+o.width<=b.x||b.y+b.height<=o.y||o.y+o.height<=b.y);
  }
 }
});
test('plain default, enhanced quick replies, flex menu preserves original full text',()=>{
 assert.deepEqual(buildReplyMessages('test'),[{type:'text',text:'test'}]);
 const q=buildReplyMessages('report',{enhanced:true});
 assert.equal(q.length,1);assert.equal(q[0].quickReply.items.length,9);
 const f=buildReplyMessages('help',{enhanced:true,menu:true});
 assert.equal(f.length,2);assert.equal(f[0].text,'help');
 assert.equal(f[1].type,'flex');assert.equal(f[1].contents.body.contents.length,4);
 assert.ok(Buffer.byteLength(JSON.stringify(f[1].contents))<30000);
 assert.throws(()=>buildReplyMessages('x'.repeat(4901)));
});
test('owner check fails closed',()=>{
 assert.equal(isPrivateUiOwner(true,owner,owner),true);
 for(const [enabled,id,user] of [[false,owner,owner],[true,'',owner],[true,'U-bad','U-bad'],[true,owner,'U-other']])
  assert.equal(isPrivateUiOwner(enabled,id,user),false);
});
test('signed candidate sends visual options only to configured owner',async()=>{
 for(const [enabled,user,want] of [[true,owner,true],[false,owner,false],[true,'U-other',false]]){
  const sent=[];
  const store={recordInbound:async()=>{},claimReply:async()=>({acquired:true,attemptKey:'fake'}),completeReply:async()=>{},failReply:async()=>{}};
  const h=createSingleAccountCandidate({query:async()=>{throw Error('unexpected query')},store,sendReply:async(...args)=>sent.push(args),channelSecret:'fake',privateUiEnabled:enabled,privateUiOwner:owner});
  const body=JSON.stringify({events:[{type:'message',source:{type:'user',userId:user},webhookEventId:'test',replyToken:'fake',message:{type:'text',text:'功能選單'}}]});
  const sig=createHmac('sha256','fake').update(body).digest('base64');
  const r=await h(new Request('https://test.invalid/webhook',{method:'POST',body,headers:{'x-line-signature':sig}}));
  assert.equal(r.status,200);assert.equal(sent.length,1);
  assert.deepEqual(sent[0][2],want?{enhanced:true,menu:true}:undefined);
 }
});
