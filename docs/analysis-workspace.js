/* Original source charts and native diagnostics, loaded only on request. */
(function(root){
'use strict';
const sources=[
  {
    "scale": "global",
    "id": "bmkg-dynamics",
    "title": "BMKG atmospheric dynamics",
    "source": "BMKG",
    "type": "Dasarian assessment",
    "url": "https://www.bmkg.go.id/iklim/dinamika-atmosfer",
    "image": null,
    "prompt": "Review Indonesian ENSO, IOD, MJO, SST and 850 hPa circulation together; use the published assessment period."
  },
  {
    "scale": "global",
    "id": "enso",
    "title": "ENSO — relative Niño 3.4",
    "source": "Australian Bureau of Meteorology",
    "type": "Relative SST index",
    "url": "https://www.bom.gov.au/climate/enso/indices.shtml",
    "image": "https://www.bom.gov.au/clim_data/IDCK000072/rnino_3.4.png",
    "prompt": "Relative Niño 3.4 accounts for tropical mean SST anomalies. Read the plotted period; ENSO alone does not establish airport rainfall timing."
  },
  {
    "scale": "global",
    "id": "iod",
    "title": "Indian Ocean Dipole",
    "source": "Australian Bureau of Meteorology",
    "type": "Monitoring indices",
    "url": "https://www.bom.gov.au/climate/enso/indices.shtml",
    "image": "https://www.bom.gov.au/clim_data/IDCK000072/iod1.png",
    "prompt": "Check DMI and its evolution; assess alongside BMKG's regional interpretation."
  },
  {
    "scale": "global",
    "id": "mjo",
    "title": "MJO phase and outlook",
    "source": "Australian Bureau of Meteorology",
    "type": "Official RMM monitoring page",
    "url": "https://www.bom.gov.au/climate/mjo/",
    "image": "https://www.bom.gov.au/clim_data/IDCKGEM000/rmm.phase.Last40days.gif",
    "alternate": {"label":"Dated MJO outlook", "kind":"mjo-outlook"},
    "prompt": "Check amplitude, direction and regional cloud response on the provider's current charts."
  },
  {
    "scale": "global",
    "id": "waves",
    "title": "Equatorial waves — Hovmöller",
    "source": "NCICS",
    "type": "Experimental filtered OLR",
    "url": "https://ncics.org/portfolio/monitor/mjo/",
    "image": "https://ncics.org/pub/mjo/v1/hov/hirs.waves.NS.gif",
    "prompt": "Legacy southern narrow band (7.5°S–2.5°S), spanning WAWP latitude. Check timestamp and east/west propagation; use the current NCICS page for updated products."
  },
  {
    "scale": "global",
    "id": "kelvin",
    "title": "Kelvin wave — two-day panels",
    "source": "NCICS",
    "type": "Experimental OLR panels",
    "url": "https://ncics.org/portfolio/monitor/mjo/v1/",
    "image": "https://ncics.org/pub/mjo/v1/panel/hirs.kelvin.2.gif",
    "prompt": "Legacy two-day-interval panels; examine printed dates and forecast limitations before interpreting passage over Sulawesi."
  },
  {
    "scale": "global",
    "id": "sst",
    "title": "SST and anomalies",
    "source": "NOAA PSL",
    "type": "SST monitoring page",
    "url": "https://psl.noaa.gov/enso/current.html",
    "image": "https://psl.noaa.gov/map/images/sst/sst.daily.gif",
    "alternate": {"label":"SST anomalies", "image":"https://psl.noaa.gov/map/images/sst/sst.daily.anom.gif"},
    "prompt": "Examine broad ocean anomalies; for local waters consult NOAA OISST or BMKG and respect coastal grid limitations."
  },
  {
    "scale": "global",
    "id": "oisst",
    "title": "Daily OISST",
    "source": "NOAA NCEI",
    "type": "Daily gridded analysis",
    "url": "https://www.ncei.noaa.gov/products/optimum-interpolation-sst",
    "image": null,
    "prompt": "Use daily SST analyses with their observation dates; 0.25° product is not a bay-scale measurement."
  },
  {"scale":"global","id":"regional-olr","title":"Indonesia — two-day OLR and equatorial waves","source":"BMKG CEWS","type":"Observed and CFS forecast panels","url":"https://cews.bmkg.go.id/operational-early-warning-pdi/0_Latest/olr.cfs.all.indonesia.2_latest.png","image":"https://cews.bmkg.go.id/operational-early-warning-pdi/0_Latest/olr.cfs.all.indonesia.2_latest.png","prompt":"Read generation date, panel dates and contour legend."},
  {
    "scale": "synoptic",
    "id": "surface",
    "title": "Surface pressure and winds",
    "source": "Windy",
    "type": "External model viewer",
    "url": "https://www.windy.com/menu",
    "image": null,
    "prompt": "Select the surface wind and pressure isolines; check model, initialization if available and valid time. Look for convergence and pressure gradients."
  },
  {
    "scale": "synoptic",
    "id": "lowlevel",
    "title": "925 / 850 hPa circulation",
    "source": "Windy",
    "type": "External model viewer",
    "url": "https://www.windy.com/menu",
    "image": null,
    "prompt": "Select wind at 925/850 hPa and examine valid time. Legacy BMKG gridded RASON charts are currently unavailable; use sounding observations separately."
  },
  {
    "scale": "synoptic",
    "id": "forecastflow",
    "title": "Forecast circulation",
    "source": "Windy",
    "type": "External model viewer",
    "url": "https://www.windy.com/menu",
    "image": null,
    "prompt": "Select wind and the desired pressure level; compare future time steps. This is provider model guidance, not a local TITAN forecast."
  },
  {
    "scale": "synoptic",
    "id": "moisture",
    "title": "Moisture transport and convergence",
    "source": "BMKG Aviation / Windy",
    "type": "Diagnostic checklist",
    "url": "https://www.windy.com/menu",
    "image": null,
    "prompt": "Compare low-level flow with humidity and moisture fields where available. Wind convergence is not automatically moisture-flux convergence; Use the TITAN moisture-flux convergence and transport diagnostics below; convergence alone is not equivalent to moisture-flux convergence."
  },
  {
    "scale": "meso",
    "id": "instability",
    "title": "Instability and inhibition",
    "source": "BMKG Aviation",
    "type": "Sounding map / diagnostic checklist",
    "url": "https://web-aviation.bmkg.go.id/maps",
    "image": null,
    "prompt": "Review available sounding data, stability and inhibition. Use the TITAN model-specific CAPE, CIN, and stability products below; definitions differ between models."
  },
  {
    "scale": "meso",
    "id": "shear",
    "title": "Vertical wind shear and humidity",
    "source": "Windy / sounding observations",
    "type": "Diagnostic checklist",
    "url": "https://www.windy.com/menu",
    "image": null,
    "prompt": "Compare winds and RH at relevant levels using provider model guidance and sounding observations; Use TITAN model shear and RH products below; model diagnostics are not observations."
  },
  {
    "scale": "meso",
    "id": "ir",
    "title": "Himawari IR enhanced",
    "source": "BMKG",
    "type": "Satellite observation",
    "url": "https://www.bmkg.go.id/cuaca/satelit/himawari-ir-enhanced",
    "image": null,
    "prompt": "Open the canonical Observation & Nowcast viewer. Check cloud-top temperature and temporal evolution; cold tops alone do not prove surface rainfall or lightning."
  },
  {
    "scale": "meso",
    "id": "satellite",
    "title": "Satellite products and animations",
    "source": "BMKG",
    "type": "Official interactive page",
    "url": "https://inderaja.bmkg.go.id/BMKG/",
    "image": null,
    "prompt": "Compare consecutive IR frames, water vapor and other channels. Use the original source timestamp and logo."
  },
  {
    "scale": "local",
    "id": "radar",
    "title": "Radar and lightning layer",
    "source": "BMKG",
    "type": "Published interactive radar",
    "url": "https://www.bmkg.go.id/cuaca/radar",
    "image": null,
    "prompt": "Inspect echo movement and coverage around Kolaka; verify radar timestamp, beam limitations and possible blockage. No raw radar access is assumed."
  },
  {
    "scale": "local",
    "id": "obs",
    "title": "Airport observations",
    "source": "BMKG Aviation",
    "type": "Official source page",
    "url": "https://web-aviation.bmkg.go.id/web/observation.php",
    "image": null,
    "prompt": "Check METAR/SPECI and observation time in the Observation Monitor; read the WAWP AWOS sensor freshness status."
  },
  {
    "scale": "local",
    "id": "awos",
    "title": "WAWP AWOSnet",
    "source": "AWI / station",
    "type": "Unverified endpoint",
    "url": "http://wawp.awosnet.com/",
    "image": null,
    "prompt": "Open directly if authorized and reachable; do not treat this link as proof of a live station connection."
  },
  {
    "scale": "local",
    "id": "clim",
    "title": "Station climatology",
    "source": "TITAN",
    "type": "Historical archive",
    "url": null,
    "image": null,
    "prompt": "Review diurnal wind and rain patterns; climatology is context, not a current observation."
  }
];
const aviationSources=[
  {id:'sigwx-medium',title:'Medium Level SIGWX',source:'BMKG Aviation',type:'Official chart',url:'https://web-aviation.bmkg.go.id/web/sigwx_medium_level.php',kind:'sigwx-medium',prompt:'Select the requested UTC date and hour. Inspect the printed flight levels, issue time and validity.'},
  {id:'sigwx-high',title:'High Level SIGWX',source:'BMKG Aviation / WAFC EGRR',type:'Official chart',url:'https://web-aviation.bmkg.go.id/web/sigwx_high_level.php',kind:'sigwx-high',prompt:'En-route significant weather. Inspect the chart coverage, flight levels and validity.'},
  {id:'wafc-windtemp',title:'WAFC Wind / Temperature',source:'BMKG Aviation / WAFC',type:'Official chart',url:'https://web-aviation.bmkg.go.id/web/windtemp_full.php',kind:'wafc-windtemp',prompt:'Choose pressure level and UTC hour. Read the actual forecast date and validity printed on the chart.'},
  {id:'upper-air',title:'Upper-air sounding and analysis',source:'BMKG Aviation',type:'Interactive observations',url:'https://web-aviation.bmkg.go.id/maps',secondary:{label:'Check upper-air products',url:'https://web-aviation.bmkg.go.id/web/upper_air.php'},prompt:'Use sounding observations where available. Check the provider for gridded upper-air products.'},
  {id:'sigmet',title:'SIGMET',source:'BMKG Aviation',type:'Official warning information',url:'https://web-aviation.bmkg.go.id/web/sigmet.php',prompt:'Check active significant meteorological information and its validity separately from SIGWX.'}
];
const hours=['00','06','12','18'];
const levels=['850','700','600','500','400','300','250','200','150','100'];
function chartUrl(item,{date='',hour='',level='',alternate=false}={}){
  const chart=alternate?item.alternate:item;
  if(!chart)return null;
  if(chart.image)return chart.image;
  if(chart.kind==='wafc-windtemp')return levels.includes(level)&&hours.includes(hour)
    ?`https://web-aviation.bmkg.go.id/model/windtemp/${level}_${hour}.png`:null;
  if(!/^\d{4}-\d{2}-\d{2}$/.test(date))return null;
  const parsed=new Date(date+'T00:00:00Z');
  if(!Number.isFinite(parsed.getTime())||parsed.toISOString().slice(0,10)!==date)return null;
  const stamp=date.replaceAll('-','');
  if(chart.kind==='mjo-outlook')return `https://www.bom.gov.au/clim_data/IDCK000080/mjo_rmm.daily.${stamp}.png`;
  if(!hours.includes(hour))return null;
  if(chart.kind==='sigwx-medium')return `https://web-aviation.bmkg.go.id/storage/photos/2/sigwx_${stamp}${hour}00.png`;
  if(chart.kind==='sigwx-high')return `https://web-aviation.bmkg.go.id/model/highsigwx/${stamp}_${hour}00_PGGE05_EGRR.png`;
  return null;
}
const scales=[{id:'global',title:'Global / intraseasonal',question:'Is the large-scale background favorable for convection?'},{id:'synoptic',title:'Synoptic',question:'What circulation and moisture patterns could influence Kolaka?'},{id:'meso',title:'Mesoscale',question:'Is the regional atmosphere supporting organized convection?'},{id:'local',title:'Local / airport',question:'What is actually happening near WAWP?'}];
const forScale=id=>sources.filter(x=>x.scale===id);
const api={sources,scales,forScale,aviationSources,chartUrl,hours,levels};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.TitanAnalysis=api;
})(typeof globalThis!=='undefined'?globalThis:this);
function setupAnalysisWorkspace(){
    const root=document.getElementById('analysis-workspace');if(!root)return;
    const filters=document.getElementById('analysis-scales'),cards=document.getElementById('analysis-cards'),question=document.getElementById('analysis-question');
    const scaleSelect=document.getElementById('analysis-scale-select'),productSelect=document.getElementById('analysis-product-select'),clear=document.getElementById('analysis-clear'),openStatus=document.getElementById('analysis-open-status');
    const aviationSection=document.getElementById('aviation-product-sources'),aviation=document.getElementById('aviation-chart-cards');
    const groups=[...TitanAnalysis.scales,{id:'aviation',title:'Official aviation',question:'Check official BMKG aviation charts and warning validity.'}];
    let activeGrid=cards,catalog=[],selectedKey='',activeScale='';
    const create=(tag,content,cls)=>{const el=document.createElement(tag);if(content)el.textContent=content;if(cls)el.className=cls;return el;};
    const button=(label,handler)=>{const b=create('button',label);b.type='button';b.addEventListener('click',handler);return b;};
    const link=(label,url)=>{const a=create('a',label);a.href=url;a.target='_blank';a.rel='noopener noreferrer';return a;};
    const select=(values,label)=>{
        const s=create('select');s.setAttribute('aria-label',label);
        for(const [value,text] of values){const o=create('option',text);o.value=value;s.append(o);}
        return s;
    };
    function updateVisible(message=''){
        const selected=catalog.find(card=>card.dataset.analysisKey===selectedKey);
        const opened=catalog.filter(card=>card.classList.contains('is-expanded'));
        for(const card of catalog){
            const chosen=card===selected,expanded=card.classList.contains('is-expanded');
            card.hidden=!chosen&&!expanded;card.classList.toggle('analysis-selected',chosen);
        }
        const comparison=activeGrid.querySelector(':scope > .analysis-comparison');
        if(comparison)comparison.hidden=!selected?.classList.contains('is-expanded');
        for(const option of productSelect.options){const card=catalog.find(c=>c.dataset.analysisKey===option.value);option.textContent=card.querySelector('h4').textContent+(card.classList.contains('is-expanded')?' (open)':'');}
        productSelect.value=selectedKey;clear.hidden=!opened.length;
        openStatus.textContent=message||(opened.length?`${opened.length} of 2 charts open · select an open product to review or hide. Verify printed valid times and legends.`:'Charts load only on request. Verify printed valid times and legends.');
    }
    function choose(key){
        if(!catalog.some(card=>card.dataset.analysisKey===key))return;
        selectedKey=key;updateVisible();
        if(catalog.find(card=>card.dataset.analysisKey===key)?.classList.contains('is-expanded'))focusDesk();
    }
    function focusDesk(){
        // Bring the product controls and chart into the viewport together;
        // the global station/freshness header remains accessible above them.
        requestAnimationFrame(()=>{
            if(!document.getElementById('tab-regional').classList.contains('active'))return;
            const surface=document.querySelector('.content');
            const top=surface.scrollTop+root.getBoundingClientRect().top-surface.getBoundingClientRect().top-4;
            if(top>surface.scrollTop)surface.scrollTop=top;
            requestAnimationFrame(()=>{
                const selected=catalog.find(c=>c.dataset.analysisKey===selectedKey);
                const media=selected?.querySelector('.analysis-chart-media img:not([hidden]),.analysis-native-frame[src]');
                if(!media||!document.getElementById('tab-regional').classList.contains('active'))return;
                const box=media.getBoundingClientRect(),bottom=Math.min(innerHeight,surface.getBoundingClientRect().bottom);
                if(box.bottom>bottom-4)surface.scrollTop+=box.bottom-bottom+4;
                if(media.getBoundingClientRect().bottom>innerHeight)media.scrollIntoView({block:'nearest',inline:'nearest'});
            });
        });
    }
    function closeAll(){
        for(const card of catalog.filter(c=>c.classList.contains('is-expanded')))card.querySelector('.analysis-toggle').click();
    }
    function guidance(card,item,collapsible){
        const note=create('p',item.prompt);
        if(!collapsible){card.append(note);return;}
        const detail=create('details',null,'analysis-guidance');detail.append(create('summary','Interpretation & limitations'),note);card.append(detail);
    }
    function expandable(card,actions,panel,id,onShow,onHide){
        panel.id='analysis-content-'+id;panel.hidden=true;
        let placeholder=null,comparison=null;
        const toggle=button('Show chart',()=>{
            const open=panel.hidden;
            if(open&&catalog.filter(c=>c.classList.contains('is-expanded')).length>=2){updateVisible('Two charts are already open. Select an open product and hide it, or close all charts.');return;}
            panel.hidden=!open;card.classList.toggle('is-expanded',open);
            toggle.textContent=open?'Hide chart':'Show chart';toggle.setAttribute('aria-expanded',String(open));
            if(open){
                const grid=card.parentElement;
                comparison=grid.querySelector(':scope > .analysis-comparison');
                if(!comparison){
                    comparison=create('section',null,'analysis-comparison');comparison.setAttribute('aria-label','Open charts for comparison');
                    comparison.append(create('h3','Open charts · compare valid times'),create('div',null,'analysis-comparison-grid'));
                    grid.prepend(comparison);
                }
                placeholder=document.createComment('chart original position');card.before(placeholder);
                comparison.querySelector('.analysis-comparison-grid').append(card);
                onShow();
            }else{
                onHide();placeholder?.replaceWith(card);placeholder=null;
                if(!comparison?.querySelector('.analysis-comparison-grid > article'))comparison?.remove();
                comparison=null;
            }
            updateVisible();
            if(card.dataset.analysisKey===selectedKey)toggle.focus({preventScroll:true});
            if(open)focusDesk();
        });
        toggle.className='analysis-toggle';toggle.setAttribute('aria-expanded','false');toggle.setAttribute('aria-controls',panel.id);
        actions.prepend(toggle);card.append(actions,panel);
    }
    function sourceCard(item){
        const card=create('article',null,'analysis-card');card.dataset.analysisSource=item.id;
        card.append(create('h4',item.title),create('div',item.source+' · '+item.type,'analysis-meta'));guidance(card,item,Boolean(item.image||item.kind));
        const actions=create('div',null,'analysis-actions');
        if(item.url)actions.append(link('Source ↗',item.url));
        if(item.secondary)actions.append(link(item.secondary.label,item.secondary.url));
        if(['radar','ir','satellite'].includes(item.id))actions.append(button('Nowcast & remote sensing',()=>switchTab('tab-nowcast')));
        if(['obs','awos'].includes(item.id))actions.append(button('Station observations',()=>switchTab('tab-observations')));
        if(item.id==='clim')actions.append(button('Open climatology',()=>switchTab('tab-climatology')));
        if(['lowlevel','instability','shear'].includes(item.id))actions.append(button('Official aviation products',()=>render('aviation')));
        if(!item.image&&!item.kind){card.append(actions);return card;}
        const panel=create('div',null,'analysis-viewer');
        const controls=create('div',null,'analysis-actions analysis-chart-controls');
        const media=create('div',null,'analysis-chart-media');
        const status=create('p','Chart hidden.','section-note analysis-chart-status');status.setAttribute('role','status');
        let request=0;
        const mode=item.alternate?select([['first',item.id==='sst'?'Absolute SST':'RMM monitoring'],['alternate',item.alternate.label]],item.title+' product'):null;
        const date=create('input');date.type='date';date.setAttribute('aria-label','Requested chart date (UTC)');
        const now=new Date();date.value=new Date(now.getTime()-(item.alternate?.kind==='mjo-outlook'?2*86400000:0)).toISOString().slice(0,10);
        const hour=select(TitanAnalysis.hours.map(h=>[h,h+' UTC']),'Requested chart hour');hour.value=String(Math.floor(now.getUTCHours()/6)*6).padStart(2,'0');
        const level=select(TitanAnalysis.levels.map(h=>[h,h+' hPa']),'Pressure level');
        const dateLabel=create('label','Date (UTC)');dateLabel.append(date);
        const hourLabel=create('label','Hour');hourLabel.append(hour);
        const levelLabel=create('label','Level');levelLabel.append(level);
        const full=link('Full-size image ↗','#');full.hidden=true;
        const refresh=button('Refresh',()=>load(true));
        if(mode)controls.append(mode);
        controls.append(dateLabel,hourLabel,levelLabel,refresh,full);controls.hidden=true;actions.append(controls);panel.append(status,media);
        function controlVisibility(){
            const chart=mode?.value==='alternate'?item.alternate:item;
            dateLabel.hidden=!['sigwx-medium','sigwx-high','mjo-outlook'].includes(chart.kind);
            hourLabel.hidden=!['sigwx-medium','sigwx-high','wafc-windtemp'].includes(chart.kind);
            levelLabel.hidden=chart.kind!=='wafc-windtemp';
        }
        function load(reload=false){
            if(panel.hidden)return;
            const attempt=++request;media.replaceChildren();full.hidden=true;full.removeAttribute('href');controlVisibility();
            const original=TitanAnalysis.chartUrl(item,{date:date.value,hour:hour.value,level:level.value,alternate:mode?.value==='alternate'});
            if(!original){status.textContent='Choose a valid chart date, hour or level.';return;}
            const url=new URL(original);if(reload)url.searchParams.set('_t',Date.now());
            const img=create('img');img.alt=item.title+' — '+item.source;img.hidden=true;img.decoding='async';img.referrerPolicy='no-referrer';
            status.textContent='Requesting original chart…';media.append(img);
            img.onload=()=>{
                if(attempt!==request||panel.hidden||!card.isConnected)return;
                img.hidden=false;full.href=url.href;full.hidden=false;
                status.textContent='Retrieved '+new Date().toISOString().slice(0,19)+' UTC (not chart validity). Check original printed times and legend.';
                if(card.dataset.analysisKey===selectedKey)focusDesk();
            };
            img.onerror=()=>{
                if(attempt!==request||panel.hidden||!card.isConnected)return;
                media.replaceChildren();status.textContent='Chart unavailable for this request. Select another date or open the official source.';
            };
            img.src=url.href;
        }
        for(const input of [mode,date,hour,level])if(input)input.addEventListener('change',()=>load());
        controlVisibility();
        expandable(card,actions,panel,item.id,()=>{controls.hidden=false;load();},()=>{++request;controls.hidden=true;media.replaceChildren();full.hidden=true;status.textContent='Chart hidden.';});
        return card;
    }
    function diagnosticCard(item,index){
        const card=create('article',null,'analysis-card diagnostic-card');card.dataset.analysisDiagnostic=item.scale+'-'+index;
        card.append(create('h4',item.title),create('div','TITAN · model forecast diagnostic','analysis-meta'));guidance(card,item,true);
        const actions=create('div',null,'analysis-actions');
        for(const product of item.products){const b=button(product.label,()=>openSpatialDiagnostic(product.id,item.domain));b.dataset.diagnostic=product.id;actions.append(b);}
        const panel=create('div',null,'analysis-viewer');const controls=create('div',null,'analysis-actions analysis-chart-controls');
        const product=select(item.products.map(p=>[p.id,p.label]),'Inline diagnostic product');
        const frame=create('iframe',null,'analysis-native-frame');frame.title=item.title+' — TITAN model diagnostics';
        controls.append(product,button('Open spatial workspace ↗',()=>openSpatialDiagnostic(product.value,item.domain)));panel.append(controls,frame);
        function load(){
            if(panel.hidden)return;
            const src=new URL('./titan/',location.href);src.searchParams.set('embedded','1');
            src.searchParams.set('theme',document.documentElement.classList.contains('light-mode')?'light':'dark');
            src.hash=new URLSearchParams({product:product.value,domain:item.domain}).toString();frame.src=src.href;
        }
        product.addEventListener('change',load);
        expandable(card,actions,panel,item.scale+'-'+index,load,()=>frame.removeAttribute('src'));
        return card;
    }
    function render(scale){
        const s=groups.find(x=>x.id===scale);if(!s||activeScale===scale)return;
        closeAll();activeScale=scale;question.textContent=s.question;
        const isAviation=scale==='aviation';cards.hidden=isAviation;aviationSection.hidden=!isAviation;
        activeGrid=isAviation?aviation:cards;
        if(!isAviation){
            cards.replaceChildren();
            TitanWorkflow.diagnostics.filter(x=>x.scale===scale).forEach((item,i)=>cards.append(diagnosticCard(item,i)));
            TitanAnalysis.forScale(scale).forEach(item=>cards.append(sourceCard(item)));
        }
        filters.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.scale===scale?'true':'false'));
        scaleSelect.value=scale;catalog=[...activeGrid.querySelectorAll(':scope > article')];productSelect.replaceChildren();
        for(const card of catalog){card.dataset.analysisKey=card.dataset.analysisSource||card.dataset.analysisDiagnostic;const option=create('option',card.querySelector('h4').textContent);option.value=card.dataset.analysisKey;productSelect.append(option);}
        selectedKey=catalog[0]?.dataset.analysisKey||'';updateVisible();
    }
    groups.forEach(s=>{const b=create('button',s.title);b.type='button';b.dataset.scale=s.id;b.addEventListener('click',()=>render(s.id));filters.append(b);const option=create('option',s.title);option.value=s.id;scaleSelect.append(option);});
    scaleSelect.addEventListener('change',()=>render(scaleSelect.value));productSelect.addEventListener('change',()=>choose(productSelect.value));clear.addEventListener('click',()=>{closeAll();productSelect.focus({preventScroll:true});});
    TitanAnalysis.aviationSources.forEach(item=>aviation.append(sourceCard(item)));
    render('global');
}

