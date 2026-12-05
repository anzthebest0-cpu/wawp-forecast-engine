const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const base="http://127.0.0.1:8765";
const html=fs.readFileSync("scripts/titan_public_preview.html","utf8");
// Synthetic geometry fixture only. Never use these images as weather guidance.
const init=new Date(Date.now()-3600000).toISOString(),a=new Date(Date.now()+3600000).toISOString(),b=new Date(Date.now()+7200000).toISOString();
const models=["gfs","ifs"],catalog={labels:{gfs:"GFS 0.25°",ifs:"IFS 0.1°"},products:{rain:{title:"Accumulated rainfall",unit:"mm"}},report:{domains:["kolaka"],sources:Object.fromEntries(models.map(m=>[m,{cycle:init}]))},comparisons:[a,b].map((t,i)=>({product:"rain",domain:"kolaka",valid_utc:t,window_utc:[new Date(Date.parse(t)-3600000).toISOString(),t],panels:models.map(m=>({model:m,init_utc:init,valid_utc:t,lead:i+2,qc:[],path:"fixture.svg",dimensions:[649,830]}))}))};
const raster='<svg xmlns="http://www.w3.org/2000/svg" width="649" height="830"><rect width="649" height="830" fill="white"/><rect x="73" y="95" width="540" height="540" fill="#a9c9df"/><rect x="73" y="678" width="540" height="20" fill="#345578"/><text x="73" y="738" font-size="15">SYNTHETIC GEOMETRY ONLY — legend</text></svg>';
(async()=>{const browser=await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{});try{
 fs.mkdirSync("titan-review-screenshots",{recursive:true});
 for(const [width,height] of [[360,500],[390,544],[784,601],[1126,604],[1570,675],[1680,930],[1920,1290]]){
  const p=await browser.newPage({viewport:{width,height}}),errors=[];
  p.on("pageerror",e=>errors.push(e.message));
  await p.route("**/*",r=>{const u=new URL(r.request().url());if(u.origin!==base)return r.abort();if(u.pathname==="/titan/")return r.fulfill({contentType:"text/html",body:html});if(u.pathname.endsWith("/catalog.js"))return r.fulfill({contentType:"application/javascript",body:"window.TITAN_CATALOG="+JSON.stringify(catalog)});if(u.pathname.endsWith("/fixture.svg"))return r.fulfill({contentType:"image/svg+xml",body:raster});return r.abort();});
  await p.goto(base+"/titan/?embedded=1&theme=dark");
  const img=p.locator("#panels img").first();
  await img.evaluate(async x=>{await x.decode();await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));});
  assert(await p.locator("#primary-controls").isVisible());
  for(const id of ["product","domain","focus-choice","zone","valid","map-prev","map-next","timeline","open-settings"]){const bounds=await p.locator("#"+id).boundingBox();assert(bounds&&bounds.y>=0&&bounds.y+bounds.height<height,`${width}: ${id} inaccessible without scrolling`);}
  assert(await p.locator("#control-rail").evaluate(x=>x.scrollHeight<=x.clientHeight+1));
  const fit=await img.evaluate(x=>{const r=x.getBoundingClientRect();return {top:r.top,bottom:r.bottom,height:r.height,width:r.width,viewport:innerHeight,ratio:r.width/r.height,native:x.naturalWidth/x.naturalHeight};});
  console.log("TITAN_MAP_FIT_FIXTURE",width,height,JSON.stringify(fit));
  await p.screenshot({path:"titan-review-screenshots/map-fit-"+width+"x"+height+".png"});
  assert(fit.top>=0&&fit.bottom<=height+2&&fit.height>=159&&Math.abs(fit.ratio-fit.native)<.03,JSON.stringify({width,...fit}));
  // The default canvas fills available height, up to the native image's
  // resolution; deliberate enlargement is reserved for the inspector.
  if(width>=1126&&height>=604)assert(fit.height>=Math.min(height-190,830)-1,JSON.stringify({width,...fit}));
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  const first=await p.locator("#valid").inputValue();await p.locator("#map-next").click();assert.notEqual(await p.locator("#valid").inputValue(),first);
  await p.locator("#map-prev").click();assert.equal(await p.locator("#valid").inputValue(),first);
  await p.locator("#map-expand").click();assert(!(await p.locator("#primary-controls").isVisible()));assert(await p.locator("#valid").isVisible());await p.locator("#map-expand").click();
  assert(await p.locator("#primary-controls").isVisible());
  await p.locator("#dual").click();assert.equal(await p.locator("#panels article").count(),2);
  assert(await p.locator("#dual-choice").isVisible());
  await p.locator("#focus").click();await p.locator("#panels .map").click();assert(await p.locator("#zoom").evaluate(x=>x.open));
  const inspect=async()=>p.locator("#zoom-scroll").evaluate(x=>{const i=document.querySelector("#zoom-img"),r=i.getBoundingClientRect(),b=x.getBoundingClientRect(),close=document.querySelector("#close").getBoundingClientRect();return {w:x.clientWidth,h:x.clientHeight,sw:x.scrollWidth,sh:x.scrollHeight,iw:r.width,ih:r.height,top:r.top,bottom:r.bottom,stageTop:b.top,stageBottom:b.bottom,closeTop:close.top,closeBottom:close.bottom,scrollTop:x.scrollTop,scrollLeft:x.scrollLeft};});
  await p.locator("#zoom-img").evaluate(async x=>{await x.decode();await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));});
  let z=await inspect();assert(z.sw<=z.w+1&&z.sh<=z.h+1&&z.top>=z.stageTop-1&&z.bottom<=z.stageBottom+1&&z.closeTop>=0&&z.closeBottom<=height,JSON.stringify({width,...z}));assert(Math.abs(z.iw/z.ih-649/830)<.02);assert(z.ih>=Math.min(z.h,z.w*830/649)-2);
  await p.screenshot({path:"titan-review-screenshots/inspector-fit-"+width+"x"+height+".png"});
  await p.locator("#plus").click();assert.equal(await p.locator("#zoom-level").textContent(),"150%");z=await inspect();assert(z.sh>z.h||z.sw>z.w);assert(z.closeBottom<=height);
  if(width>=850){const box=await p.locator("#zoom-scroll").boundingBox();await p.mouse.move(box.x+box.width/2,box.y+box.height/2);await p.mouse.down();await p.mouse.move(box.x+box.width/2,box.y+box.height/2+55,{steps:5});await p.mouse.up();const dragged=await inspect();assert(dragged.scrollTop<z.scrollTop||dragged.scrollLeft!==z.scrollLeft);}
  await p.locator("#fit").click();z=await inspect();assert(z.sh<=z.h+1&&z.sw<=z.w+1&&z.scrollTop===0&&z.scrollLeft===0);
  if(width===390){const cdp=await p.context().newCDPSession(p),box=await p.locator("#zoom-scroll").boundingBox(),x=box.x+box.width/2,y=box.y+box.height/2;await cdp.send("Emulation.setTouchEmulationEnabled",{enabled:true,maxTouchPoints:2});await cdp.send("Input.dispatchTouchEvent",{type:"touchStart",touchPoints:[{x:x-30,y,id:0},{x:x+30,y,id:1}]});await cdp.send("Input.dispatchTouchEvent",{type:"touchMove",touchPoints:[{x:x-65,y,id:0},{x:x+65,y,id:1}]});await cdp.send("Input.dispatchTouchEvent",{type:"touchEnd",touchPoints:[]});assert(parseInt(await p.locator("#zoom-level").textContent(),10)>100,"Pinch must enlarge the fitted image");await p.locator("#fit").click();await cdp.send("Emulation.setTouchEmulationEnabled",{enabled:false});await cdp.detach();}
  await p.keyboard.press("Escape");assert(!(await p.locator("#zoom").evaluate(x=>x.open)));
  await p.locator("#open-settings").click();assert(await p.locator("#settings").evaluate(x=>x.open));await p.locator("#none").click();assert.equal(await p.locator("#panels article").count(),0);await p.locator("#open-settings").click();await p.locator("#all").click();assert.equal(await p.locator("#panels article").count(),2);
  assert.deepEqual(errors,[]);const requested=new Date(Date.parse(a)+600000).toISOString();await p.goto(base+"/titan/?embedded=1&theme=dark#"+new URLSearchParams({product:"rain",domain:"kolaka",time:requested,window:"[]",requested}));await p.waitForFunction(()=>document.getElementById("map-valid-status").textContent.includes("offset -10 min"));assert.match(await p.locator("#map-valid-status").textContent(),/Spatial accumulation 1 h/);await p.close();
 }
}finally{await browser.close()}console.log("TITAN_MAP_FIT_FIXTURE_PASS")})().catch(e=>{console.error(e);process.exit(1)});

