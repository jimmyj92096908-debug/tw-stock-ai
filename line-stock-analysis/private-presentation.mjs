// No network or credentials. UI is opt-in and only for the configured owner.
const COMMANDS=Object.freeze(['今日選股','短線','波段','長線','市場趨勢','資料狀態','模型狀態','清單','功能選單']);
export const menuCommands=()=>[...COMMANDS];
const action=text=>({type:'message',label:text,text});
export function isPrivateUiOwner(enabled,owner,user){
 return enabled===true && typeof owner==='string' && /^U[0-9a-f]{32}$/u.test(owner) && owner===user;
}
export function quickReply(){
 return {items:COMMANDS.map(text=>({type:'action',action:action(text)}))};
}
export function buildRichMenu(){
 const xs=[0,833,1666,2500],ys=[0,562,1124,1686];
 return {size:{width:2500,height:1686},selected:false,name:'TW STOCK AI private v1',
 chatBarText:'投資功能選單',areas:COMMANDS.map((text,i)=>{
 const c=i%3,r=Math.floor(i/3);
 return {bounds:{x:xs[c],y:ys[r],width:xs[c+1]-xs[c],height:ys[r+1]-ys[r]},action:action(text)};
 })};
}
export function buildReplyMessages(text,{enhanced=false,menu=false}={}){
 if(typeof text!=='string'||text.length===0||text.length>4900)throw Error('Invalid reply text');
 const plain={type:'text',text};
 if(!enhanced)return [plain];
 if(!menu)return [{...plain,quickReply:quickReply()}];
 // Preserve complete help text as fallback; one reply request, two messages.
 const contents=[];
 for(let i=0;i<COMMANDS.length;i+=3){
  contents.push({type:'box',layout:'horizontal',spacing:'sm',contents:COMMANDS.slice(i,i+3).map(cmd=>({
   type:'button',style:'secondary',height:'sm',action:action(cmd)
  }))});
 }
 return [plain,{type:'flex',altText:'TW STOCK AI 功能選單',contents:{
  type:'bubble',size:'giga',
  header:{type:'box',layout:'vertical',backgroundColor:'#173D32',contents:[
   {type:'text',text:'TW STOCK AI',weight:'bold',size:'xl',color:'#FFFFFF'},
   {type:'text',text:'私人投資助理',size:'sm',color:'#A7F3D0'}]},
  body:{type:'box',layout:'vertical',spacing:'md',contents:[
   ...contents,{type:'text',text:'既有資料查詢｜非正式 AI 預測',size:'xs',color:'#666666',wrap:true}
  ]}
 },quickReply:quickReply()}];
}
