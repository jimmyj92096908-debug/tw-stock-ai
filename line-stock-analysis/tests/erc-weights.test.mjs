import test from 'node:test';
import assert from 'node:assert/strict';
import {solveERC} from '../erc-weights.mjs';
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-7);
test('diagonal covariance reproduces inverse volatility',()=>{
 const r=solveERC([[.01,0,0],[0,.04,0],[0,0,.09]]);
 assert.ok(r);near(r.weights[0],6/11);near(r.weights[1],3/11);near(r.weights[2],2/11);
 assert.ok(r.maxResidual<=1e-8);
});
test('correlated assets converge to equal risk contributions',()=>{
 for(const c of [[[.04,.015,.004],[.015,.09,.006],[.004,.006,.01]],[[1,-.8],[-.8,1]]]){
  const r=solveERC(c);assert.ok(r);near(r.weights.reduce((a,b)=>a+b,0),1);
  for(const v of r.contributionShares)near(v,1/c.length);
  assert.ok(r.weights.every(x=>x>0));
 }
});
test('singular, indefinite, asymmetric or malformed covariance blocks',()=>{
 for(const c of [[[1,1],[1,1]],[[1,2],[2,1]],[[1,.1],[.2,1]],[[1,0],[0,0]],[[NaN,0],[0,1]],null])assert.equal(solveERC(c),null);
});
