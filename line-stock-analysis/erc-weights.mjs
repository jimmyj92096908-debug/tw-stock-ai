// Long-only equal risk contribution research solver.
// Cyclic coordinate descent on 0.5*x'C*x - sum(log(x_i))/n.
// Strictly positive definite covariance required; fail closed, no ridge
// added silently. Return normalized weights only after risk budget residual.
export function solveERC(cov){
 const n=Array.isArray(cov)?cov.length:0;
 if(n<2||n>30||cov.some(r=>!Array.isArray(r)||r.length!==n||r.some(x=>typeof x!=='number'||!Number.isFinite(x))))return null;
 const scale=Math.max(...cov.map((r,i)=>r[i]));
 if(!Number.isFinite(scale)||scale<=0)return null;
 const c=cov.map(r=>r.map(v=>v/scale));
 const l=Array.from({length:n},()=>Array(n).fill(0));
 for(let i=0;i<n;i++)for(let j=0;j<=i;j++){
  if(Math.abs(c[i][j]-c[j][i])>1e-12)return null;
  let v=c[i][j];for(let k=0;k<j;k++)v-=l[i][k]*l[j][k];
  if(i===j){if(v<=1e-10)return null;l[i][j]=Math.sqrt(v)}
  else l[i][j]=v/l[j][j];
 }
 const b=1/n,x=c.map((r,i)=>Math.sqrt(b/r[i]));
 for(let iter=1;iter<=10000;iter++){
  for(let i=0;i<n;i++){
   let a=0;for(let j=0;j<n;j++)if(i!==j)a+=c[i][j]*x[j];
   const root=Math.sqrt(a*a+4*c[i][i]*b);
   // Stable quadratic root on both signs of the off-diagonal term.
   x[i]=a>=0?2*b/(root+a):(root-a)/(2*c[i][i]);
   if(!Number.isFinite(x[i])||x[i]<=0)return null;
  }
  const total=x.reduce((a,b)=>a+b,0),w=x.map(v=>v/total);
  const rc=w.map((v,i)=>v*c[i].reduce((s,q,j)=>s+q*w[j],0));
  const v=rc.reduce((a,b)=>a+b,0);
  if(!(v>0)||!Number.isFinite(v))return null;
  const shares=rc.map(z=>z/v),residual=Math.max(...shares.map(z=>Math.abs(z-b)));
  if(residual<=1e-8)return {weights:w,contributionShares:shares,maxResidual:residual,iterations:iter};
 }
 return null;
}
