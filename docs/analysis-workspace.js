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
    "title": "External circulation viewer (Windy)",
    "source": "Windy",
    "type": "External model viewer",
    "url": "https://www.windy.com/menu",
    "image": null,
    "prompt": "Select the surface or desired pressure level and compare model circulation, humidity and valid times. Wind convergence alone is not moisture-flux convergence; use the separate TITAN transport diagnostics. Provider guidance is not a local observation."
  }
];
const aviationSources=[
  {id:'sigwx-medium',title:'Medium Level SIGWX',source:'BMKG Aviation',type:'Official chart',url:'https://web-aviation.bmkg.go.id/web/sigwx_medium_level.php',kind:'sigwx-medium',prompt:'Select the requested UTC date and hour. Inspect the printed flight levels, issue time and validity.'},
  {id:'sigwx-high',title:'High Level SIGWX',source:'BMKG Aviation / WAFC EGRR',type:'Official chart',url:'https://web-aviation.bmkg.go.id/web/sigwx_high_level.php',kind:'sigwx-high',prompt:'En-route significant weather. Inspect the chart coverage, flight levels and validity.'},
  {id:'wafc-windtemp',title:'WAFC Wind / Temperature',source:'BMKG Aviation / WAFC',type:'Official chart',url:'https://web-aviation.bmkg.go.id/web/windtemp_full.php',kind:'wafc-windtemp',prompt:'Choose pressure level and UTC hour. Read the actual forecast date and validity printed on the chart.'},
  {id:'upper-air',title:'Upper-air sounding and analysis',source:'BMKG Aviation',type:'Interactive observations',url:'https://web-aviation.bmkg.go.id/maps',secondary:{label:'Check upper-air products',url:'https://web-aviation.bmkg.go.id/web/upper_air.php'},prompt:'Use sounding observations where available. Check the provider for gridded upper-air products.'}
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
const scales=[{id:'global',title:'Global / intraseasonal',question:'Is the large-scale background favorable for convection?'},{id:'synoptic',title:'Synoptic',question:'What circulation and moisture patterns could influence Kolaka?'},{id:'meso',title:'Mesoscale',question:'Is the regional atmosphere supporting organized convection? Compare model guidance with the official upper-air observations and Nowcast workspace.'}];
const forScale=id=>sources.filter(x=>x.scale===id);
const api={sources,scales,forScale,aviationSources,chartUrl,hours,levels};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.TitanAnalysis=api;
})(typeof globalThis!=='undefined'?globalThis:this);
function setupAnalysisWorkspace(){
    const root=document.getElementById('analysis-workspace');if(!root)return;
    const filters=document.getElementById('analysis-scales'),cards=document.getElementById('analysis-cards'),question=document.getElementById('analysis-question');
    const scaleSelect=document.getElementById('analysis-scale-select'),productSelect=document.getElementById('analysis-product-select'),clear=document.getElementById('analysis-clear'),openStatus=document.getElementById('analysis-open-status');
    const aviationSection=document.getElementById('aviation-product-sources'),aviation=document.getElementById('aviation-chart-cards');
    const groups=[...TitanAnalysis.scales,{id:'aviation',title:'Official aviation',question:'Check official BMKG aviation charts; verify printed issue time, validity, coverage and flight levels.'}];
    let activeGrid=cards,catalog=[],selectedKey='',activeScale='';
    const stationToggle=document.getElementById('analysis-station-toggle');
    stationToggle.addEventListener('click',()=>{const open=stationToggle.getAttribute('aria-expanded')!=='true';stationToggle.setAttribute('aria-expanded',String(open));stationToggle.textContent='WAWP station status '+(open?'▾':'▸');stationToggle.closest('.aerodrome-strip').classList.toggle('analysis-station-open',open);});
    const imageViewer=document.getElementById('analysis-image-viewer'),viewerMedia=document.getElementById('analysis-viewer-media');
    let mountedImage=null,mountedParent=null,opener=null;
    function expandImage(img,card,status,trigger){
        if(!img||img.hidden||imageViewer.open)return;
        mountedImage=img;mountedParent=img.parentElement;opener=trigger;
        document.getElementById('analysis-viewer-title').textContent=card.querySelector('h4').textContent;
        document.getElementById('analysis-viewer-status').textContent=status.textContent;
        document.getElementById('analysis-viewer-original').href=img.src;
        viewerMedia.append(img);imageViewer.showModal();
    }
    document.getElementById('analysis-viewer-close').addEventListener('click',()=>imageViewer.close());
    imageViewer.addEventListener('close',()=>{if(mountedImage&&mountedParent?.isConnected)mountedParent.append(mountedImage);else viewerMedia.replaceChildren();mountedImage=null;mountedParent=null;opener?.focus({preventScroll:true});opener=null;});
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
        openStatus.textContent=message||(opened.length?`${opened.length}/2 open · check times.`:'On demand · check times.');
    }
    function choose(key){
        if(!catalog.some(card=>card.dataset.analysisKey===key))return;
        selectedKey=key;updateVisible();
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
                    comparison.append(create('div',null,'analysis-comparison-grid'));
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
        });
        toggle.className='analysis-toggle';toggle.setAttribute('aria-expanded','false');toggle.setAttribute('aria-controls',panel.id);
        actions.prepend(toggle);card.append(actions,panel);
    }
    function sourceCard(item){
        const card=create('article',null,'analysis-card');card.dataset.analysisSource=item.id;
        const heading=create('div',null,'analysis-card-heading');heading.append(create('h4',item.title),create('div',item.source+' · '+item.type,'analysis-meta'));card.append(heading);
        const actions=create('div',null,'analysis-actions');
        if(item.url)actions.append(link('Source ↗',item.url));
        if(item.secondary)actions.append(link(item.secondary.label,item.secondary.url));
        if(!item.image&&!item.kind){card.append(actions);guidance(card,item,false);return card;}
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
        const full=button('Expand',()=>expandImage(media.querySelector('img'),card,status,full));full.hidden=true;full.setAttribute('aria-label','Expand diagnostic image');
        const refresh=button('Refresh',()=>load(true));refresh.hidden=true;
        if(mode)controls.append(mode);
        controls.append(dateLabel,hourLabel,levelLabel);controls.hidden=true;actions.append(refresh,full,controls);panel.append(status,media);
        function controlVisibility(){
            const chart=mode?.value==='alternate'?item.alternate:item;
            dateLabel.hidden=!['sigwx-medium','sigwx-high','mjo-outlook'].includes(chart.kind);
            hourLabel.hidden=!['sigwx-medium','sigwx-high','wafc-windtemp'].includes(chart.kind);
            levelLabel.hidden=chart.kind!=='wafc-windtemp';
            controls.hidden=panel.hidden||(!mode&&dateLabel.hidden&&hourLabel.hidden&&levelLabel.hidden);
        }
        function load(reload=false){
            if(panel.hidden)return;
            const attempt=++request;media.replaceChildren();full.hidden=true;controlVisibility();
            const original=TitanAnalysis.chartUrl(item,{date:date.value,hour:hour.value,level:level.value,alternate:mode?.value==='alternate'});
            if(!original){status.textContent='Choose a valid chart date, hour or level.';return;}
            const url=new URL(original);if(reload)url.searchParams.set('_t',Date.now());
            const img=create('img');img.alt=item.title+' — '+item.source;img.hidden=true;img.decoding='async';img.referrerPolicy='no-referrer';
            status.textContent='Requesting original chart…';media.append(img);
            img.onload=()=>{
                if(attempt!==request||panel.hidden||!card.isConnected)return;
                img.hidden=false;full.hidden=false;
                status.textContent='Retrieved '+new Date().toISOString().slice(0,19)+' UTC (not chart validity). Check original printed times and legend.';
            };
            img.onerror=()=>{
                if(attempt!==request||panel.hidden||!card.isConnected)return;
                media.replaceChildren();status.textContent='Chart unavailable for this request. Select another date or open the official source.';
            };
            img.src=url.href;
        }
        for(const input of [mode,date,hour,level])if(input)input.addEventListener('change',()=>load());
        controlVisibility();
        expandable(card,actions,panel,item.id,()=>{refresh.hidden=false;load();},()=>{++request;controls.hidden=true;refresh.hidden=true;media.replaceChildren();full.hidden=true;status.textContent='Chart hidden.';});
        guidance(card,item,true);
        return card;
    }
    function diagnosticCard(item,index){
        const card=create('article',null,'analysis-card diagnostic-card');card.dataset.analysisDiagnostic=item.scale+'-'+index;
        const heading=create('div',null,'analysis-card-heading');heading.append(create('h4',item.title),create('div','TITAN · model forecast diagnostic','analysis-meta'));card.append(heading);
        const actions=create('div',null,'analysis-actions');
        const direct=create('div',null,'analysis-actions analysis-direct-links');
        for(const product of item.products){const b=button(product.label,()=>openSpatialDiagnostic(product.id,item.domain));b.dataset.diagnostic=product.id;direct.append(b);}
        actions.append(direct);
        const panel=create('div',null,'analysis-viewer');const controls=create('div',null,'analysis-actions analysis-chart-controls');
        const product=select(item.products.map(p=>[p.id,p.label]),'Inline diagnostic product');
        const frame=create('iframe',null,'analysis-native-frame');frame.title=item.title+' — TITAN model diagnostics';
        controls.append(product,button('Spatial viewer ↗',()=>openSpatialDiagnostic(product.value,item.domain)));controls.hidden=true;actions.append(controls);panel.append(frame);
        function load(){
            if(panel.hidden)return;
            const src=new URL('./titan/',location.href);src.searchParams.set('embedded','1');
            src.searchParams.set('theme',document.documentElement.classList.contains('light-mode')?'light':'dark');
            src.hash=new URLSearchParams({product:product.value,domain:item.domain}).toString();frame.src=src.href;
        }
        product.addEventListener('change',load);
        expandable(card,actions,panel,item.scale+'-'+index,()=>{direct.hidden=true;controls.hidden=false;load();},()=>{direct.hidden=false;controls.hidden=true;frame.removeAttribute('src');});
        guidance(card,item,true);
        return card;
    }
    function profileCard(){
        const card=create('article',null,'analysis-card');card.dataset.analysisSource='wawp-skewt';
        const heading=create('div',null,'analysis-card-heading');
        heading.append(create('h4','WAWP model Skew-T'),create('div','GFS 0.25° · IFS 0.25° / 0.10° · native pressure levels','analysis-meta'));card.append(heading);
        const actions=create('div',null,'analysis-actions');
        const panel=create('div',null,'analysis-viewer'),controls=create('div',null,'analysis-actions analysis-chart-controls');
        const status=create('p','Chart hidden.','section-note analysis-chart-status');status.setAttribute('role','status');
        const media=create('div',null,'analysis-chart-media');
        const model=select([],'Skew-T model'),valid=select([],'Skew-T valid time');
        const labels={'gfs':'GFS 0.25°','ifs-025':'IFS 0.25°','ifs-010':'IFS 0.10°'};
        const wita=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Makassar',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'});
        let request=0,manifest=null,timer=null;
        const full=button('Expand',()=>expandImage(media.querySelector('img'),card,status,full));full.hidden=true;
        const refresh=button('Reload cache',()=>load());refresh.hidden=true;
        controls.append(valid,model);controls.hidden=true;actions.append(refresh,full,controls);panel.append(status,media);
        function eligible(){
            const now=Date.now(),generated=Date.parse(manifest?.generated_at_utc),expires=Date.parse(manifest?.expires_at_utc);
            if(manifest?.schema!=='titan-wawp-skewt-v1'||manifest.station!=='WAWP'||!Number.isFinite(generated)||!Number.isFinite(expires)||generated>now||expires<=now||expires-generated>12*3600000||!Array.isArray(manifest.profiles))return [];
            return manifest.profiles.filter(p=>labels[p.model]&&/^(gfs|ifs-025|ifs-010)-\d{10}\.png$/.test(p.path)&&p.path.startsWith(p.model+'-')&&Number.isFinite(Date.parse(p.init_utc))&&Date.parse(p.init_utc)<=generated&&generated-Date.parse(p.init_utc)<=24*3600000&&Date.parse(p.valid_utc)>=now-3*3600000&&Date.parse(p.valid_utc)>=Date.parse(p.init_utc)&&Array.isArray(p.levels)&&p.levels.length>=8);
        }
        function show(){
            const available=eligible();
            media.replaceChildren();full.hidden=true;
            const times=[...new Set(available.map(p=>p.valid_utc))].sort();
            if(!times.length){controls.hidden=true;status.textContent='No current validated model profile. Review source availability; no observed sounding is implied.';return;}
            controls.hidden=false;
            const previous=valid.value;valid.replaceChildren();
            times.forEach(t=>{const o=create('option',wita.format(new Date(t))+' WITA');o.value=t;valid.append(o);});
            if(times.includes(previous))valid.value=previous;
            const choices=available.filter(p=>p.valid_utc===valid.value),prior=model.value;model.replaceChildren();
            choices.forEach(p=>{const o=create('option',labels[p.model]);o.value=p.model;model.append(o);});
            if(choices.some(p=>p.model===prior))model.value=prior;
            const p=choices.find(p=>p.model===model.value);
            if(!p)return;
            status.textContent='Init '+new Date(p.init_utc).toISOString().slice(0,16).replace('T',' ')+' UTC · Valid '+wita.format(new Date(p.valid_utc))+' WITA · grid '+p.grid_lat+'°, '+p.grid_lon+'° · model, not observation';
            const img=create('img');img.alt='WAWP model Skew-T · '+labels[p.model];img.decoding='async';media.append(img);
            img.onload=()=>{if(img.isConnected&&!panel.hidden)full.hidden=false;};
            img.onerror=()=>{if(img.isConnected){media.replaceChildren();status.textContent='Profile chart unavailable.';}};
            img.src=new URL('data/wawp-skewt/'+p.path,location.href).href;
        }
        async function load(){
            const attempt=++request;manifest=null;media.replaceChildren();controls.hidden=true;full.hidden=true;
            status.textContent='Loading latest validated profile cache…';
            try{
                const response=await fetch('data/wawp-skewt/manifest.json',{cache:'no-store',signal:AbortSignal.timeout(8000)});
                if(!response.ok)throw new Error('No cache');
                const data=await response.json();
                if(attempt!==request||panel.hidden)return;
                manifest=data;show();
            }catch(_){if(attempt===request&&!panel.hidden)status.textContent='Latest profile cache unavailable. No stale chart shown.';}
        }
        valid.addEventListener('change',show);model.addEventListener('change',show);
        expandable(card,actions,panel,'wawp-skewt',()=>{refresh.hidden=false;load();timer=setInterval(()=>{if(manifest&&!eligible().some(p=>p.valid_utc===valid.value&&p.model===model.value)){if(imageViewer.open&&mountedParent===media)imageViewer.close();show();}},30000);},()=>{++request;clearInterval(timer);timer=null;manifest=null;controls.hidden=true;refresh.hidden=true;full.hidden=true;media.replaceChildren();status.textContent='Chart hidden.';});
        guidance(card,{prompt:'Forecast temperature and dewpoint from the nearest native pressure-level grid point. Below-model-surface levels are excluded. The 2 m point is placed at model surface pressure; not a radiosonde, no hodograph, no derived CAPE/CIN or operational TAF adjustment.'},true);
        return card;
    }
    function upperAirCard(){
        const card=create('article',null,'analysis-card');card.dataset.analysisSource='bmkg-upper-air';
        const heading=create('div',null,'analysis-card-heading');
        heading.append(create('h4','BMKG Upper Air'),create('div','Official provider charts · RASON spatial products','analysis-meta'));card.append(heading);
        const actions=create('div',null,'analysis-actions'),panel=create('div',null,'analysis-viewer'),controls=create('div',null,'analysis-actions analysis-chart-controls');
        const status=create('p','Chart hidden.','section-note analysis-chart-status');status.setAttribute('role','status');
        const media=create('div',null,'analysis-chart-media');
        const groups={'rason':'Peta RASON per Level','parameter':'Parameter Atmosfer','stability':'Stabilitas Atmosfer','turbulence':'Turbulensi','icing':'Icing','wind':'Angin Signifikan'};
        const group=select(Object.entries(groups),'Upper-air category'),product=select([],'Upper-air product');
        group.value='stability';
        const original=link('Official source ↗','https://web-aviation.bmkg.go.id/web/upper_air.php');
        const full=button('Expand',()=>expandImage(media.querySelector('img'),card,status,full));full.hidden=true;
        const refresh=button('Reload catalog',()=>load());refresh.hidden=true;
        controls.append(group,product);controls.hidden=true;actions.append(refresh,full,original,controls);panel.append(status,media);
        let catalog=null,request=0,imageRequest=0,timer=null;
        function fresh(){
            const t=Date.parse(catalog?.retrieved_utc);
            return catalog?.schema==='titan-bmkg-upper-air-v1'&&catalog.source==='https://web-aviation.bmkg.go.id/web/upper_air.php'&&Number.isFinite(t)&&t<=Date.now()&&Date.now()-t<=24*3600000;
        }
        function selected(){
            if(!fresh())return null;
            const g=catalog.groups?.[group.value];
            if(!g||!/^\d{8}$/.test(g.date)||!Array.isArray(g.products))return null;
            const day=Date.UTC(+g.date.slice(4),+g.date.slice(2,4)-1,+g.date.slice(0,2));
            const d=new Date(day);
            if(d.getUTCDate()!==+g.date.slice(0,2)||d.getUTCMonth()+1!==+g.date.slice(2,4)||d.getUTCFullYear()!==+g.date.slice(4))return null;
            const now=new Date(),today=Date.UTC(now.getUTCFullYear(),now.getUTCMonth(),now.getUTCDate());
            if(day>today||today-day>2*86400000)return null;
            return {...g,products:[...new Set(g.products.filter(n=>typeof n==='string'&&/^[A-Za-z0-9][A-Za-z0-9_.-]{0,150}\.png$/.test(n)&&!n.includes('..')))].slice(0,600)};
        }
        function clearImage(){
            ++imageRequest;
            if(imageViewer.open&&mountedParent===media)imageViewer.close();
            media.replaceChildren();full.hidden=true;
        }
        function display(){
            clearImage();
            const g=selected(),name=product.value;
            original.href='https://web-aviation.bmkg.go.id/web/upper_air.php?group='+encodeURIComponent(group.value);
            if(!g||!g.products.includes(name)){status.textContent='No current catalog entry for this category. Open official source or reload.';return;}
            const attempt=imageRequest,img=create('img');
            img.alt='BMKG Upper Air · '+name;img.decoding='async';img.referrerPolicy='no-referrer';img.hidden=true;
            const date=g.date.slice(0,2)+'/'+g.date.slice(2,4)+'/'+g.date.slice(4);
            status.textContent='Loading original BMKG chart · directory date '+date+'…';
            media.append(img);
            img.onload=()=>{if(attempt!==imageRequest||panel.hidden||!selected())return;img.hidden=false;full.hidden=false;status.textContent='BMKG · directory date '+date+' · verify printed observation time, legend and coverage; not a WAWP observation.';};
            img.onerror=()=>{if(attempt!==imageRequest||panel.hidden)return;clearImage();status.textContent='Official chart unavailable. No older image substituted.';};
            img.src='https://web-aviation.bmkg.go.id/rason2/'+g.date+'/'+encodeURIComponent(name);
        }
        function chooseGroup(){
            const previous=product.value;product.replaceChildren();
            const g=selected();
            if(g)for(const n of g.products){const o=create('option',n.replace(/\.png$/,'').replace(/_/g,' '));o.value=n;product.append(o);}
            if(g?.products.includes(previous))product.value=previous;
            else if(g?.products.includes('SWEAT_Surface_cubic.png'))product.value='SWEAT_Surface_cubic.png';
            product.disabled=!product.options.length;display();
        }
        async function load(){
            const attempt=++request;catalog=null;clearImage();controls.hidden=true;status.textContent='Loading latest BMKG upper-air catalog…';
            try{
                const response=await fetch('data/bmkg-upper-air.json',{cache:'no-store',signal:AbortSignal.timeout(8000)});
                if(!response.ok)throw Error('Catalog unavailable');
                const result=await response.json();
                if(attempt!==request||panel.hidden)return;
                catalog=result;controls.hidden=false;chooseGroup();
            }catch(_){if(attempt===request&&!panel.hidden)status.textContent='BMKG upper-air catalog unavailable. Open official source.';}
        }
        group.addEventListener('change',chooseGroup);product.addEventListener('change',display);
        expandable(card,actions,panel,'bmkg-upper-air',()=>{refresh.hidden=false;load();timer=setInterval(()=>{if(catalog&&!selected()){clearImage();status.textContent='Catalog expired or unavailable. Reload or open official source.';}},30000);},()=>{++request;clearInterval(timer);timer=null;catalog=null;clearImage();controls.hidden=true;refresh.hidden=true;status.textContent='Chart hidden.';});
        guidance(card,{prompt:'Original BMKG spatial upper-air product; directory date is not observation time. Verify the printed cycle, interpolation coverage and legend. Not a direct WAWP radiosonde, not a substitute for SIGMET or official icing/turbulence forecasts.'},true);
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
            if(scale==='meso')cards.append(profileCard(),upperAirCard());
        }
        filters.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.scale===scale?'true':'false'));
        scaleSelect.value=scale;catalog=[...activeGrid.querySelectorAll(':scope > article')];productSelect.replaceChildren();
        for(const card of catalog){card.dataset.analysisKey=card.dataset.analysisSource||card.dataset.analysisDiagnostic;const option=create('option',card.querySelector('h4').textContent);option.value=card.dataset.analysisKey;productSelect.append(option);}
        selectedKey=catalog[0]?.dataset.analysisKey||'';updateVisible();
    }
    const short={global:'Global',synoptic:'Synoptic',meso:'Mesoscale',aviation:'Aviation'};
    groups.forEach(s=>{const b=create('button',short[s.id]);b.type='button';b.dataset.scale=s.id;b.title=s.title;b.setAttribute('aria-label',s.title);b.addEventListener('click',()=>render(s.id));filters.append(b);const option=create('option',short[s.id]);option.value=s.id;scaleSelect.append(option);});
    scaleSelect.addEventListener('change',()=>render(scaleSelect.value));productSelect.addEventListener('change',()=>choose(productSelect.value));clear.addEventListener('click',()=>{closeAll();productSelect.focus({preventScroll:true});});
    TitanAnalysis.aviationSources.forEach(item=>aviation.append(sourceCard(item)));
    render('global');
}

