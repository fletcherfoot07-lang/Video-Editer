// node frames.js <outdir> <duration> <fps> <exit|none> [t1,t2,... for stills|-] [WxH]
const {chromium}=require('playwright');const fs=require('fs');
(async()=>{const [out,dur,fps,exit,st,size]=process.argv.slice(2);const stills=st&&st!=='-'?st:null;const [VW,VH]=(size||'1920x1080').split('x').map(Number);fs.mkdirSync(out,{recursive:true});
const b=await chromium.launch();const p=await b.newPage({viewport:{width:VW,height:VH},deviceScaleFactor:1});
await p.goto('file://'+process.cwd()+'/anim.html?w='+VW+'&h='+VH);await p.waitForSelector('body[data-ready]');
const ex=exit==='none'?null:+exit;
const times=stills?stills.split(',').map(Number):[...Array(Math.round(dur*fps)).keys()].map(i=>i/fps);
let i=0;for(const t of times){await p.evaluate(([t,ex])=>render(t,ex),[t,ex]);
 await p.screenshot({path:`${out}/f${String(i++).padStart(4,'0')}.png`,omitBackground:true});}
await b.close();})();
