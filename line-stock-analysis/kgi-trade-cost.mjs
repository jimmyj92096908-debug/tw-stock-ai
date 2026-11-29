// Estimated KGI standard cash-equity fees, 2026-11-30 source review.
// All monetary inputs/outputs use integer units of NT$0.0001.
// Conservative estimate: round each fee/tax upward to a whole NT dollar.
// This is NOT a verified broker settlement rounding rule.
const UNIT=10000n, RATE_DEN=1000000n, DISC_DEN=10000n;
const ceilDiv=(a,b)=>(a+b-1n)/b;
export function tradeCost({price,shares,side,product='stock',discountBps=10000,tradeDate,dayTradeVerified=false}){
 if(typeof price!=='bigint'||price<=0n||price>1000000000000n||
 !Number.isSafeInteger(shares)||shares<1||shares>9999999||
 !['buy','sell'].includes(side)||!['stock','stock_etf','stock_daytrade'].includes(product)||
 !Number.isInteger(discountBps)||discountBps<1||discountBps>10000)throw Error('Invalid cost inputs');
 if(product==='stock_daytrade'){
  const validDate=typeof tradeDate==='string'&&/^\d{4}-\d{2}-\d{2}$/u.test(tradeDate)&&
   Number.isFinite(Date.parse(tradeDate+'T00:00:00Z'))&&new Date(tradeDate+'T00:00:00Z').toISOString().slice(0,10)===tradeDate;
  if(dayTradeVerified!==true||shares%1000!==0||!validDate||tradeDate<'2017-04-28'||tradeDate>'2027-12-31')
   throw Error('Day trade eligibility or tax period unverified');
 }
 const taxRate=product==='stock_etf'?1000n:product==='stock_daytrade'?1500n:3000n;
 let fee=0n,tax=0n;
 // Estimate one board-lot order and one odd-lot order if both exist.
 for(const [qty,min] of [[shares-shares%1000,20n],[shares%1000,1n]]){
  if(!qty)continue;
  const gross=price*BigInt(qty);
  const f=ceilDiv(gross*1425n*BigInt(discountBps),UNIT*RATE_DEN*DISC_DEN);
  fee+=(f>min?f:min)*UNIT;
  if(side==='sell')tax+=ceilDiv(gross*taxRate,UNIT*RATE_DEN)*UNIT;
 }
 const gross=price*BigInt(shares);
 return {gross,fee,tax,cash:side==='buy'?gross+fee:gross-fee-tax};
}
export function roundTrip({buyPrice,sellPrice,shares,product='stock',discountBps=10000,tradeDate,dayTradeVerified=false}){
 const common={shares,product,discountBps,tradeDate,dayTradeVerified};
 const buy=tradeCost({...common,price:buyPrice,side:'buy'});
 const sell=tradeCost({...common,price:sellPrice,side:'sell'});
 return {buy,sell,netProfit:sell.cash-buy.cash,totalCosts:buy.fee+sell.fee+sell.tax};
}
