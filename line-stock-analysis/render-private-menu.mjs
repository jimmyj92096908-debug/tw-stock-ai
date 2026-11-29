// Local build only. No LINE API, no token, no network.
import { writeFile,mkdir } from 'node:fs/promises';
import { buildRichMenu } from './private-presentation.mjs';
const menu=buildRichMenu();
const output=new URL('./private-menu-dist/',import.meta.url);
await mkdir(output,{recursive:true});
await writeFile(new URL('rich-menu.json',output),JSON.stringify(menu,null,2)+'\n');
const cells=menu.areas.map(({bounds:b,action:a},i)=>{
 const cx=b.x+b.width/2,cy=b.y+b.height/2;
 return '<rect x="'+(b.x+20)+'" y="'+(b.y+20)+'" width="'+(b.width-40)+'" height="'+(b.height-40)+'" rx="32" fill="#214D40"/>'+
 '<text x="'+cx+'" y="'+(cy-60)+'" font-size="48" fill="#A7F3D0" text-anchor="middle">0'+(i+1)+'</text>'+
 '<text x="'+cx+'" y="'+(cy+45)+'" font-size="94" font-weight="bold" fill="#FFFFFF" text-anchor="middle">'+a.label+'</text>';
}).join('');
await writeFile(new URL('rich-menu.svg',output),'<svg xmlns="http://www.w3.org/2000/svg" width="2500" height="1686" viewBox="0 0 2500 1686"><rect width="2500" height="1686" fill="#102F28"/><g font-family="Noto Sans CJK TC, sans-serif">'+cells+'</g></svg>');
console.log('Private rich menu JSON and SVG built locally; NOT uploaded.');
