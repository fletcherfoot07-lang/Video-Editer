// node frames.js <outdir> <duration> <fps> <exit|none> [t1,t2,... for stills]
const {chromium}=require('playwright');const fs=require('fs');
(async()=>{const [out,dur,fps,exit,stills]=process.argv.slice(2);fs.mkdirSync(out,{recursive:true});
const b=await chromium.launch();const p=await b.newPage({viewport:{width:1920,height:1080},deviceScaleFactor:1});
await p.goto('file://'+process.cwd()+'/anim.html');await p.waitForSelector('body[data-ready]');
const ex=exit==='none'?null:+exit;
const times=stills?stills.split(',').map(Number):[...Array(Math.round(dur*fps)).keys()].map(i=>i/fps);
let i=0;for(const t of times){await p.evaluate(([t,ex])=>render(t,ex),[t,ex]);
 await p.screenshot({path:`${out}/f${String(i++).padStart(4,'0')}.png`,omitBackground:true});}
await b.close();})();
