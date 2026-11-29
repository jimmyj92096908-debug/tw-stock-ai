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

// Ordinary-stock price grid applicable on the reviewed 2026-11-30 date.
// The announced 2027-07-05 change is deliberately not applied early.
// This is a reference threshold, not an executable order or daily limit check.
const MAX_PRICE=1000000000000n;
export function stockTick2026(price){
 if(typeof price!=='bigint'||price<=0n||price>MAX_PRICE)throw Error('Invalid stock price');
 return price<100000n?100n:price<500000n?500n:price<1000000n?1000n:
 price<5000000n?5000n:price<10000000n?10000n:50000n;
}
function continuousSellNumerator(price,shares){
 let net=0n;
 for(const [qty,min] of [[shares-shares%1000,20n],[shares%1000,1n]]){
  if(!qty)continue;
  const gross=price*BigInt(qty),minimum=min*UNIT*RATE_DEN, proportional=gross*1425n;
  net+=gross*(RATE_DEN-3000n)-(minimum>proportional?minimum:proportional);
 }
 return net;
}
export function stockBreakEven2026(buyPrice,shares){
 const buy=tradeCost({price:buyPrice,shares,side:'buy'});
 const need=buy.cash*RATE_DEN;
 // The continuous relaxation is monotone and is an upper bound on actual
 // proceeds. It locates a rigorous lower bound for the first passing tick.
 if(continuousSellNumerator(MAX_PRICE,shares)<need)return null;
 let lo=1n,hi=MAX_PRICE;
 while(lo<hi){
  const mid=(lo+hi)/2n;
  if(continuousSellNumerator(mid,shares)>=need)hi=mid;
  else lo=mid+1n;
 }
 let p=ceilDiv(lo,stockTick2026(lo))*stockTick2026(lo);
 // Rounded fees need not be monotone at tiny lot sizes. Check every legal
 // tick from the lower bound, not binary search on rounded net proceeds.
 for(let i=0;i<1000&&p<=MAX_PRICE;i++){
  if(tradeCost({price:p,shares,side:'sell'}).cash>=buy.cash)return p;
  p+=stockTick2026(p);
 }
 return null;
}
