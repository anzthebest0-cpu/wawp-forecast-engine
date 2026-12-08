/* Presentation only: exact existing time rows and original point model values.
 * One selected hour across charts, numerical detail and spatial link.
 */
const TERMINAL_MODEL_STYLE={
 ECMWF_HRES:['IFS 0.25°','#0072b2'],ECMWF_IFS_9KM:['IFS 9 km','#56b4e9'],GFS_GLOBAL:['GFS','#d55e00'],ICON_SEAMLESS:['ICON','#009e73'],GEM_GLOBAL:['GEM','#cc79a7'],CMA_GRAPES_GLOBAL:['CMA GRAPES','#e69f00'],JMA_GSM:['JMA GSM','#8c6bb1'],METEOFRANCE_ARPEGE_WORLD:['ARPEGE','#708090'],UKMO_GLOBAL_10KM:['UKMO 10 km','#a6761d']
};
let terminalState={rows:[],manifest:null,index:0}, terminalMounts=new Map(), traceChart=null, traceGeneration=0;
const terminalEl=id=>document.getElementById(id);
let terminalRenderGeneration=0;
const pointCharts=new Set(),cursorCleanup=new Map(),pointWidths=new WeakMap();
function resizeVisiblePointCharts(){
 for(const chart of pointCharts){const mount=chart.el,w=mount?.clientWidth;if(!mount?.isConnected||!mount.getClientRects().length||!Number.isFinite(w)||w<20||pointWidths.get(chart)===w)continue;pointWidths.set(chart,w);chart.updateOptions({chart:{width:w}},false,false,false).catch(e=>{if(pointCharts.has(chart))console.error('Visible chart resize failed',e);});}
}
window.addEventListener('resize',()=>requestAnimationFrame(resizeVisiblePointCharts));
function resetPointCharts(){
 terminalRenderGeneration++;traceGeneration++;
 for(const cleanup of cursorCleanup.values())cleanup();cursorCleanup.clear();terminalMounts.clear();
 for(const chart of pointCharts){try{chart.destroy();}catch(_){}}pointCharts.clear();traceChart=null;
 const advanced=terminalEl('advanced-meteogram');if(advanced)advanced.ontoggle=null;
 terminalEl('trace-readout').hidden=true;
 const trace=terminalEl('trace-chart');
 trace.ontracehour=null;
 trace.tabIndex=-1;
 for(const id of ['chart-wind','chart-wind-dir','chart-rain','chart-temp','chart-clouds','chart-pressure','chart-ttd','chart-rain-cumulative','spread-temp','spread-t-td','spread-wind','spread-rain','trace-chart','trace-models']){
  const m=terminalEl(id);if(m){delete m.dataset.rendered;m.replaceChildren();}
 }
}

function terminalCurrent(){return terminalState.rows.length>0&&previewIsCurrent(terminalState.manifest);}
function setupTerminalCursor(rows,manifest,priorEpoch=null){
 terminalState={rows,manifest,index:0};const sel=terminalEl('terminal-time'),slider=terminalEl('terminal-slider');if(!sel||!slider)return;
 sel.replaceChildren();for(const [i,r] of rows.entries()){const o=document.createElement('option');o.value=i;o.textContent=titanPreviewLabel(previewValidEpoch(r.Datetime));sel.append(o);}
 slider.max=String(Math.max(0,rows.length-1));slider.disabled=!rows.length;sel.disabled=!rows.length;
 sel.onchange=()=>selectTerminalHour(+sel.value);slider.oninput=()=>selectTerminalHour(+slider.value);
 terminalEl('terminal-prev').onclick=()=>selectTerminalHour(terminalState.index-1);
 terminalEl('terminal-next').onclick=()=>selectTerminalHour(terminalState.index+1);
 terminalEl('terminal-map').onclick=()=>{if(terminalCurrent())openSpatialDiagnostic('rain','kolaka',new Date(previewValidEpoch(terminalState.rows[terminalState.index].Datetime)).toISOString());};
 if(rows.length){const prior=rows.findIndex(r=>previewValidEpoch(r.Datetime)===priorEpoch);selectTerminalHour(Math.max(0,prior));}else terminalEl('terminal-readout').textContent='No eligible forecast hours.';
}
function selectTerminalHour(i){
 if(!terminalCurrent()||!Number.isInteger(i)||i<0||i>=terminalState.rows.length)return;
 terminalState.index=i;const row=terminalState.rows[i],t=previewValidEpoch(row.Datetime);
 terminalEl('terminal-time').value=String(i);terminalEl('terminal-slider').value=String(i);
 terminalEl('terminal-slider').setAttribute('aria-valuetext',titanPreviewLabel(t));terminalEl('terminal-prev').disabled=i===0;terminalEl('terminal-next').disabled=i===terminalState.rows.length-1;
 const root=terminalEl('terminal-readout');root.replaceChildren();
 for(const [label,key,unit] of [['Wind','Wind','kt'],['Direction','Wind Dir.','°'],['Gust','Gust','kt'],['Rain','Rain','mm/output h'],['Temp','Temperature','°C'],['Td','Dewpoint','°C']]){
  const b=document.createElement('span'),v=TitanPreview.numeric(row[key]);b.textContent=label+' '+(v===null?'—':v.toFixed(key==='Wind Dir.'?0:1)+' '+unit);root.append(b);}
 terminalEl('terminal-timeline')?.onterminalselect?.(i);
 terminalEl('trace-chart')?.ontracehour?.(t);
 if(typeof syncUnifiedForecastTime==='function')syncUnifiedForecastTime(t);
 updateTerminalCrosshairs();
}
function terminalBounds(rows){const t=rows.map(r=>previewValidEpoch(r.Datetime));return {min:t[0],max:t[t.length-1]===t[0]?t[0]+3600000:t[t.length-1]};}
// ApexCharts can replace its SVG and grid groups on resize/redraw. Derive the
// plot rectangle from the actual SVG coordinate system, not gridline ink bounds.
function gridRect(mount){
 const chart=terminalMounts.get(mount),g=chart?.w?.globals;
 const inner=mount.querySelector('.apexcharts-inner'),svg=mount.querySelector('.apexcharts-svg');
 const w=g?.gridWidth,h=g?.gridHeight;
 if(Number.isFinite(w)&&w>0&&Number.isFinite(h)&&h>0&&svg){
  const matrix=inner?.getScreenCTM?.()||svg.getScreenCTM?.();
  if(matrix){
   const p=svg.createSVGPoint();p.x=inner?0:g.translateX;p.y=inner?0:g.translateY;
   const a=p.matrixTransform(matrix);p.x+=w;p.y+=h;const b=p.matrixTransform(matrix);
   if(b.x>a.x&&b.y>a.y)return {left:a.x,top:a.y,right:b.x,bottom:b.y,width:b.x-a.x,height:b.y-a.y};
  }
 }
 const r=mount.querySelector('.apexcharts-grid')?.getBoundingClientRect();
 return r&&r.width>0&&r.height>0?r:null;
}
function terminalLine(mount){
 let line=mount.querySelector(':scope > .terminal-crosshair');
 if(!line){line=document.createElement('div');line.className='terminal-crosshair';line.hidden=true;line.setAttribute('aria-hidden','true');mount.append(line);}
 return line;
}
function updateTerminalCrosshairs(){
 if(!terminalCurrent())return;const rows=terminalState.rows,t=previewValidEpoch(rows[terminalState.index].Datetime),b=terminalBounds(rows);
 for(const m of terminalMounts.keys()){if(!m.isConnected)continue;const g=gridRect(m),r=m.getBoundingClientRect(),line=terminalLine(m);if(!g||!r.width||!r.height){line.hidden=true;continue;}
  line.style.left=(g.left-r.left+(t-b.min)/(b.max-b.min)*g.width)+'px';line.style.top=(g.top-r.top)+'px';line.style.height=g.height+'px';line.dataset.epoch=String(t);line.hidden=false;
 }
 document.querySelectorAll('[data-cursor-hour]').forEach(x=>{const active=Number(x.dataset.cursorHour)===terminalState.index;x.classList.toggle('chosen',active);x.setAttribute('aria-pressed',String(active));});
}
window.addEventListener('resize',()=>requestAnimationFrame(updateTerminalCrosshairs));
function attachTerminalCursor(mount,rows,chart){
 const existed=terminalMounts.has(mount);terminalMounts.set(mount,chart);
 if(existed){requestAnimationFrame(updateTerminalCrosshairs);return;}
 terminalLine(mount);
 const pointer=e=>{if(!terminalCurrent())return;const r=gridRect(mount);if(!r||!r.width||e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)return;
  const current=terminalState.rows,b=terminalBounds(current),t=b.min+(e.clientX-r.left)/r.width*(b.max-b.min);let best=0;for(let i=1;i<current.length;i++)if(Math.abs(previewValidEpoch(current[i].Datetime)-t)<Math.abs(previewValidEpoch(current[best].Datetime)-t))best=i;
  if(best!==terminalState.index)selectTerminalHour(best);};
 const hover=e=>{if(e.pointerType==='mouse')pointer(e);};mount.addEventListener('pointermove',hover);mount.addEventListener('click',pointer);
 let ro=null,mo=null;
 if(typeof ResizeObserver==='function'){ro=new ResizeObserver(()=>requestAnimationFrame(updateTerminalCrosshairs));ro.observe(mount);}
 // Watch direct canvas replacement, not cursor attributes or SVG internals.
 if(typeof MutationObserver==='function'){mo=new MutationObserver(()=>requestAnimationFrame(updateTerminalCrosshairs));mo.observe(mount,{childList:true});}
 cursorCleanup.set(mount,()=>{mount.removeEventListener('pointermove',hover);mount.removeEventListener('click',pointer);ro?.disconnect();mo?.disconnect();});
 updateTerminalCrosshairs();requestAnimationFrame(updateTerminalCrosshairs);
}
function initAlignedTerminalCharts(data,rows,manifest){
 const bounds=terminalBounds(rows),generation=terminalRenderGeneration;
 function draw(id,title,series,colors,type,unit,extra={}){
  const m=terminalEl(id);if(!m||m.dataset.rendered||!previewIsCurrent(manifest))return;m.dataset.rendered='1';
  if(!series.some(s=>s.data?.some(p=>TitanPreview.numeric(p[1])!==null))){m.textContent=title+': no model values.';return;}
  const chart=new ApexCharts(m,{...TITAN_BASE,chart:{...TITAN_BASE.chart,id:'aligned-'+id,type,height:176,animations:{enabled:false},toolbar:{show:false},zoom:{enabled:false},redrawOnParentResize:false,redrawOnWindowResize:false,events:{mounted:ctx=>{if(generation===terminalRenderGeneration)attachTerminalCursor(m,rows,ctx);},updated:ctx=>{if(generation===terminalRenderGeneration)attachTerminalCursor(m,rows,ctx);}}},title:{text:title,style:{fontSize:'12px',fontWeight:600}},series,colors,
   dataLabels:{enabled:false},stroke:{curve:'straight',width:type==='bar'?0:2,dashArray:series.length===2?[0,4]:0},fill:{type:'solid',opacity:1},dropShadow:{enabled:false},
   grid:{...TITAN_BASE.grid,padding:{left:2,right:12,top:0,bottom:0}},
   xaxis:{...previewXAxis(),min:bounds.min,max:bounds.max,tooltip:{enabled:false}},
   yaxis:{tickAmount:4,labels:{minWidth:60,maxWidth:60,formatter:v=>Number.isFinite(v)?v.toFixed(1):'—'},...(type==='bar'||id==='chart-wind'||id==='chart-clouds'?{min:0}:{}),...(id==='chart-clouds'?{max:100}:{})},
   legend:{...TITAN_BASE.legend,show:series.length>1,position:'top'},tooltip:{...TITAN_BASE.tooltip,shared:true,y:{formatter:v=>Number.isFinite(v)?v.toFixed(1)+' '+unit:'—'}},...extra});
  pointCharts.add(chart);chart.render().then(()=>{if(generation===terminalRenderGeneration&&previewIsCurrent(manifest)&&m.isConnected)attachTerminalCursor(m,rows,chart);}).catch(e=>{if(generation===terminalRenderGeneration){m.textContent=title+': chart rendering failed. Use numerical detail.';console.error('Terminal plot failure',id,e);}});
 }
 const S=(name,key)=>({name,data:data[key]||[]});
 draw('chart-wind','Wind and gust (kt)',[S('Wind','windData'),S('Gust','gustData')],['#009e73','#e69f00'],'line','kt');
 draw('chart-rain','Hourly model precipitation (mm)',[S('Rain','rainData')],['#0072b2'],'bar','mm',{plotOptions:{bar:{columnWidth:'58%'}}});
 draw('chart-temp','Temperature and dewpoint (°C)',[S('Temperature','tempData'),S('Dewpoint','dewData')],['#d55e00','#0072b2'],'line','°C');
 draw('chart-clouds','Model cloud cover (%) · not ceiling',[S('Low','lowCloudData'),S('Mid','midCloudData'),S('High','highCloudData')],['#0072b2','#8c6bb1','#708090'],'line','%');
 const advanced=terminalEl('advanced-meteogram');
 const extra=()=>{if(!advanced.open||!previewIsCurrent(manifest))return;
 draw('chart-pressure','Model pressure (hPa)',[S('Pressure','pressureData')],['#8c6bb1'],'line','hPa');
 draw('chart-ttd','Temperature − dewpoint (°C)',[S('T − Td','ttdData')],['#009e73'],'line','°C');
 draw('chart-rain-cumulative','Displayed hourly precipitation sum (mm)',[S('Accumulated','cumulativeRain')],['#0072b2'],'line','mm',{stroke:{curve:'stepline',width:2}});
 };
 advanced.ontoggle=extra;extra();
}
function setupModelTraces(models,times){
 const root=terminalEl('trace-models'),param=terminalEl('trace-param'),mount=terminalEl('trace-chart'),note=terminalEl('trace-note');if(!root||!param||!mount)return;
 const readout=terminalEl('trace-readout'),timeLabel=terminalEl('trace-time'),values=terminalEl('trace-values');
 const units={'Wind Speed':'kt','Wind Gust':'kt',Rainfall:'mm',Temperature:'°C',Dewpoint:'°C',Pressure:'hPa'};
 mount.onkeydown=event=>{
  if(readout.hidden||!terminalCurrent()||event.altKey||event.ctrlKey||event.metaKey)return;
  const last=terminalState.rows.length-1,index=terminalState.index;
  const hours={ArrowLeft:Math.max(0,index-1),ArrowRight:Math.min(last,index+1),Home:0,End:last};
  if(!Object.hasOwn(hours,event.key))return;
  event.preventDefault();
  selectTerminalHour(hours[event.key]);
 };
 const keys=[...new Set(['Wind Speed','Wind Gust','Rainfall','Temperature','Dewpoint','Pressure'].flatMap(k=>Object.keys(models[k]||{})))];
 const ordered=[...Object.keys(TERMINAL_MODEL_STYLE).filter(k=>keys.includes(k)),...keys.filter(k=>!TERMINAL_MODEL_STYLE[k])];
 // Keep model identity across display settings reloads; preferences do not
 // change model eligibility, consensus, or source payloads.
 const preferenceKey='titan:wawp:hidden-trace-models:v1';
 let hidden=new Set();
 try{const saved=JSON.parse(sessionStorage.getItem(preferenceKey)||'[]');if(Array.isArray(saved))hidden=new Set(saved.filter(k=>typeof k==='string'&&k.length<=100));}catch(_){}
 const selected=new Set(ordered.filter(k=>!hidden.has(k)));root.replaceChildren();
 const save=()=>{try{sessionStorage.setItem(preferenceKey,JSON.stringify([...hidden]));}catch(_){}};
 const dash=k=>Math.max(0,Object.keys(TERMINAL_MODEL_STYLE).indexOf(k))%3===1?4:Math.max(0,Object.keys(TERMINAL_MODEL_STYLE).indexOf(k))%3===2?7:0;
 const style=k=>TERMINAL_MODEL_STYLE[k]||[k,'#64748b'];
 for(const k of ordered){const l=document.createElement('label'),c=document.createElement('input'),sw=document.createElement('span');c.type='checkbox';c.checked=selected.has(k);c.dataset.traceModel=k;sw.className='model-swatch';sw.style.backgroundColor=style(k)[1];l.append(c,sw,document.createTextNode(style(k)[0]));root.append(l);c.onchange=()=>{if(c.checked){selected.add(k);hidden.delete(k);}else{selected.delete(k);hidden.add(k);}save();draw();};}
 function draw(){
  const gen=++traceGeneration;
  if(traceChart){pointCharts.delete(traceChart);traceChart.destroy();traceChart=null;}
  mount.replaceChildren();
  mount.ontracehour=null;
  mount.tabIndex=-1;
  readout.hidden=true;
  if(!terminalCurrent())return;
  const k=param.value,series=[],colors=[],dashes=[];
  for(const m of ordered.filter(x=>selected.has(x))){const data=times.map(t=>[previewValidEpoch(t),TitanPreview.numeric(models[k]?.[m]?.[t])]);if(!data.some(x=>x[1]!==null))continue;series.push({name:style(m)[0],data});colors.push(style(m)[1]);dashes.push(dash(m));}
  note.textContent=series.length+' displayed model traces. Missing values remain gaps. Colors identify models, not relative skill.';
  if(!series.length){mount.textContent='No matching values in the selected models.';return;}
  mount.ontracehour=epoch=>{
   timeLabel.dateTime=new Date(epoch).toISOString();
   timeLabel.textContent=titanPreviewLabel(epoch);
   values.replaceChildren(...series.map(({name,data},i)=>{
    const item=document.createElement('li');
    const swatch=document.createElement('span');
    swatch.className='model-swatch';
    swatch.style.backgroundColor=colors[i];
    swatch.setAttribute('aria-hidden','true');
    const reading=document.createElement('strong');
    const number=data.find(([valid])=>valid===epoch)?.[1];
    reading.textContent=number==null?'—':(k==='Rainfall'&&number>0&&number<.1?'<0.1':number.toFixed(1))+' '+units[k];
    item.append(swatch,document.createTextNode(name),reading);
    return item;
   }));
  };
  mount.ontracehour(previewValidEpoch(terminalState.rows[terminalState.index].Datetime));
  mount.tabIndex=0;
  readout.hidden=false;
  const b=terminalBounds(terminalState.rows);
  const chart=new ApexCharts(mount,{
   ...TITAN_BASE,
   chart:{...TITAN_BASE.chart,id:'titan-model-trace',type:'line',height:250,redrawOnParentResize:false,redrawOnWindowResize:false,animations:{enabled:false},
    events:{mounted:ctx=>{if(gen===traceGeneration)attachTerminalCursor(mount,terminalState.rows,ctx);},
     updated:ctx=>{if(gen===traceGeneration)attachTerminalCursor(mount,terminalState.rows,ctx);}}},
   series,colors,dataLabels:{enabled:false},stroke:{curve:'straight',width:2,dashArray:dashes},
   xaxis:{...previewXAxis(),min:b.min,max:b.max,crosshairs:{show:false},tooltip:{enabled:false}},
   yaxis:{labels:{formatter:v=>Number.isFinite(v)?v.toFixed(1):'—'},...(k==='Rainfall'||k.startsWith('Wind')?{min:0}:{})},
   legend:{show:false},tooltip:{enabled:false}
  });
  traceChart=chart;pointCharts.add(chart);chart.render().then(()=>{if(gen===traceGeneration&&terminalCurrent())attachTerminalCursor(mount,terminalState.rows,chart);}).catch(e=>{if(gen===traceGeneration){mount.textContent='Model trace unavailable; use individual model table.';console.error(e);}});
 }
 param.onchange=draw;draw();
}

