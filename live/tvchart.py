"""
TradingView-style interactive chart (TradingView Lightweight Charts, open source) for any stock and timeframe.

Toolbar inside the chart:
    chart type   Candles, Hollow candles, Heikin Ashi, Bars, Line, Area
    indicators   SMA 20 / 50 / 200, EMA 9 / 21, Bollinger Bands (20, 2), VWAP (intraday), Supertrend (10, 3),
                 Volume, RSI (14) with 60 / 70 / 30 lines, MACD (12, 26, 9), signal markers
                 (MACD line crossing 0, RSI crossing above 60, signal line crossing 0)
    drawing      trend line, horizontal line, clear (saved in this browser per stock and timeframe)
    legend       open, high, low, close, change, volume and indicator values under the crosshair
Scroll to zoom, drag to pan, double-click the price axis to reset it. Indicator choices are remembered.
"""
import json

import pandas as pd
import streamlit.components.v1 as components

from live.ohlc import TIMEFRAMES

IST = 19800  # seconds; the chart shows UTC, so intraday times are shifted to read as IST


def _payload(df: pd.DataFrame, intraday: bool) -> list:
    out = []
    for t, r in zip(df.index, df.itertuples(index=False)):
        tt = int(pd.Timestamp(t).timestamp()) + IST if intraday else pd.Timestamp(t).strftime("%Y-%m-%d")
        out.append([tt, round(float(r.open), 2), round(float(r.high), 2), round(float(r.low), 2),
                    round(float(r.close), 2), float(r.volume or 0)])
    return out


def render(df: pd.DataFrame, sym: str, tf: str, height: int = 620, fit: bool = False):
    """fit=True: shrink the chart (never below 320px) so that it and its RSI/MACD panes end inside the browser
    window, e.g. in the chart pop-up. The height is the largest it gets."""
    intraday = TIMEFRAMES[tf][2]
    data = _payload(df, intraday)
    html = (_HTML.replace("__DATA__", json.dumps(data)).replace("__SYM__", json.dumps(sym))
            .replace("__TF__", json.dumps(tf)).replace("__INTRA__", "true" if intraday else "false")
            .replace("__H__", str(height)).replace("__FIT__", "true" if fit else "false"))
    components.html(html, height=height + 96)  # room for the toolbar when it wraps to two lines


_HTML = r"""
<!doctype html><html><head><meta charset="utf-8">
<script src="https://cdn.jsdelivr.net/npm/lightweight-charts@5.0.9/dist/lightweight-charts.standalone.production.js"></script>
<style>
:root{--bg:#0b1120;--fg:#e2e8f0;--mut:#94a3b8;--bd:rgba(148,163,184,.25);--btn:rgba(148,163,184,.12);--acc:#818cf8;--menu:#141b2e}
body.light{--bg:#ffffff;--fg:#0f172a;--mut:#64748b;--bd:rgba(100,116,139,.25);--btn:rgba(100,116,139,.10);--acc:#4f46e5;--menu:#ffffff}
html,body{margin:0;padding:0;background:transparent;color:var(--fg);font:13px -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
#bar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding:4px 2px 6px}
#bar .sym{font-weight:700;font-size:15px;margin-right:4px}
#bar .tf{color:var(--mut);margin-right:8px}
button,select{background:var(--btn);color:var(--fg);border:1px solid var(--bd);border-radius:7px;padding:4px 9px;font:inherit;cursor:pointer}
button.on{border-color:var(--acc);color:var(--acc);background:rgba(99,102,241,.14)}
.sep{width:1px;height:20px;background:var(--bd);margin:0 2px}
.dd{position:relative}
.menu{display:none;position:absolute;z-index:20;top:30px;left:0;background:var(--menu);border:1px solid var(--bd);border-radius:10px;
      padding:6px 4px;min-width:210px;box-shadow:0 10px 30px rgba(0,0,0,.25)}
.menu.open{display:block}
.menu label{display:flex;gap:8px;align-items:center;padding:4px 10px;cursor:pointer;border-radius:6px;white-space:nowrap}
.menu label:hover{background:var(--btn)}
.menu .h{color:var(--mut);font-size:11px;padding:6px 10px 2px;text-transform:uppercase;letter-spacing:.04em}
#box{position:relative;border:1px solid var(--bd);border-radius:12px;overflow:hidden}
#legend{position:absolute;left:10px;top:6px;z-index:5;pointer-events:none;font-size:12px;line-height:1.5}
#legend .row b{font-weight:600}
#legend .k{color:var(--mut)}
#hint{position:absolute;right:10px;top:6px;z-index:5;font-size:12px;color:var(--acc);display:none}
.up{color:#22c55e}.dn{color:#ef4444}
</style></head><body>
<div id="bar">
  <span class="sym" id="sym"></span><span class="tf" id="tf"></span>
  <select id="ctype" title="Chart type">
    <option value="candle">Candles</option><option value="hollow">Hollow candles</option>
    <option value="ha">Heikin Ashi</option><option value="bar">Bars</option>
    <option value="line">Line</option><option value="area">Area</option>
  </select>
  <div class="dd"><button id="indBtn" title="Indicators">ƒx Indicators ▾</button><div class="menu" id="indMenu"></div></div>
  <span class="sep"></span>
  <button data-tool="trend" title="Trend line: click two points">╱ Trend</button>
  <button data-tool="hline" title="Horizontal line: click a price">― H-line</button>
  <button id="clear" title="Remove all drawings on this chart">✕ Clear</button>
  <span class="sep"></span>
  <button id="fit" title="Show all candles">⤢ Fit</button>
  <button id="recent" title="Zoom to recent candles">◷ Recent</button>
</div>
<div id="box"><div id="legend"></div><div id="hint"></div><div id="chart"></div></div>
<script>
const DATA=__DATA__, SYM=__SYM__, TF=__TF__, INTRA=__INTRA__, H=__H__, FIT=__FIT__;
document.getElementById('sym').textContent=SYM; document.getElementById('tf').textContent=TF;

// ---- theme: follow the Streamlit page behind this frame
let dark=true;
try{const el=window.parent.document.querySelector('.stApp')||window.parent.document.body;
    const m=getComputedStyle(el).backgroundColor.match(/\d+/g);
    if(m){dark=(0.299*m[0]+0.587*m[1]+0.114*m[2])<128;}}
catch(e){dark=window.matchMedia('(prefers-color-scheme: dark)').matches;}
if(!dark)document.body.classList.add('light');
const C=dark?{text:'#cbd5e1',grid:'rgba(148,163,184,.08)',border:'rgba(148,163,184,.25)'}
            :{text:'#334155',grid:'rgba(100,116,139,.10)',border:'rgba(100,116,139,.3)'};
const UP='#22c55e', DN='#ef4444';

// ---- storage (may be blocked: everything still works without it)
const store={get(k,d){try{const v=localStorage.getItem(k);return v?JSON.parse(v):d}catch(e){return d}},
             set(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}}};

// ---- data
const T=DATA.map(r=>r[0]),O=DATA.map(r=>r[1]),Hh=DATA.map(r=>r[2]),L=DATA.map(r=>r[3]),Cl=DATA.map(r=>r[4]),V=DATA.map(r=>r[5]);
const N=DATA.length;
if(!N){document.getElementById('chart').innerHTML='<div style="padding:40px;color:#94a3b8">No candles for this timeframe yet.</div>';}

// ---- indicator maths
function sma(a,n){const o=Array(a.length).fill(null);let s=0;for(let i=0;i<a.length;i++){s+=a[i];if(i>=n)s-=a[i-n];if(i>=n-1)o[i]=s/n;}return o}
function ema(a,n){const o=Array(a.length).fill(null);const k=2/(n+1);let e=null;for(let i=0;i<a.length;i++){if(a[i]==null)continue;e=e==null?a[i]:a[i]*k+e*(1-k);o[i]=e;}return o}
function std(a,n,m){const o=Array(a.length).fill(null);for(let i=n-1;i<a.length;i++){let s=0;for(let j=i-n+1;j<=i;j++)s+=(a[j]-m[i])**2;o[i]=Math.sqrt(s/n);}return o}
function rsi(a,n=14){const o=Array(a.length).fill(null);let g=0,l=0;for(let i=1;i<a.length;i++){const d=a[i]-a[i-1];const up=Math.max(d,0),dn=Math.max(-d,0);
  if(i<=n){g+=up/n;l+=dn/n;if(i===n)o[i]=100-100/(1+g/(l||1e-12));}else{g=(g*(n-1)+up)/n;l=(l*(n-1)+dn)/n;o[i]=100-100/(1+g/(l||1e-12));}}return o}
function dayKey(t){return INTRA?Math.floor(t/86400):t}
function vwap(){const o=Array(N).fill(null);let pv=0,vv=0,d=null;for(let i=0;i<N;i++){const k=dayKey(T[i]);if(k!==d){pv=0;vv=0;d=k;}
  const tp=(Hh[i]+L[i]+Cl[i])/3;pv+=tp*V[i];vv+=V[i];o[i]=vv?pv/vv:tp;}return o}
function supertrend(n=10,m=3){const tr=Array(N).fill(0);for(let i=0;i<N;i++){tr[i]=i?Math.max(Hh[i]-L[i],Math.abs(Hh[i]-Cl[i-1]),Math.abs(L[i]-Cl[i-1])):Hh[i]-L[i];}
  const atr=Array(N).fill(null);let a=null;for(let i=0;i<N;i++){a=i<n?(a==null?tr[i]:a+(tr[i]-a)/(i+1)):(a*(n-1)+tr[i])/n;atr[i]=a;}
  const st=Array(N).fill(null),dir=Array(N).fill(1);let ub=null,lb=null;
  for(let i=0;i<N;i++){const mid=(Hh[i]+L[i])/2;let bu=mid+m*atr[i],bl=mid-m*atr[i];
    if(i){ub=(bu<ub||Cl[i-1]>ub)?bu:ub;lb=(bl>lb||Cl[i-1]<lb)?bl:lb;
      dir[i]=dir[i-1]===1?(Cl[i]<lb?-1:1):(Cl[i]>ub?1:-1);}else{ub=bu;lb=bl;}
    st[i]=dir[i]===1?lb:ub;}return {st,dir}}
const macdL=(()=>{const f=ema(Cl,12),s=ema(Cl,26);return Cl.map((_,i)=>f[i]!=null&&s[i]!=null?f[i]-s[i]:null)})();
const macdS=ema(macdL,9), macdH=macdL.map((v,i)=>v!=null&&macdS[i]!=null?v-macdS[i]:null);
const RSI=rsi(Cl), S20=sma(Cl,20), S50=sma(Cl,50);

// ---- indicator settings
const IND=[
  ['h','Moving averages'],['sma20','SMA 20','#38bdf8',1],['sma50','SMA 50','#f59e0b',1],['sma200','SMA 200','#a78bfa',0],
  ['ema9','EMA 9','#f472b6',0],['ema21','EMA 21','#2dd4bf',0],
  ['h','Overlays'],['bb','Bollinger Bands (20, 2)','#94a3b8',0],['vwap','VWAP','#eab308',INTRA?1:0],['st','Supertrend (10, 3)','#22c55e',0],
  ['h','Panels'],['vol','Volume','',1],['rsi','RSI (14)','#a78bfa',1],['macd','MACD (12, 26, 9)','#38bdf8',1],
  ['h','Markers'],['sig','Signals (MACD 0, RSI 60, signal 0)','',1],
];
const saved=store.get('sm_ind',{});
const on={};IND.forEach(x=>{if(x[0]!=='h')on[x[0]]=(x[0] in saved)?saved[x[0]]:!!x[3]});
const menu=document.getElementById('indMenu');
IND.forEach(x=>{if(x[0]==='h'){const d=document.createElement('div');d.className='h';d.textContent=x[1];menu.appendChild(d);return}
  const l=document.createElement('label');l.innerHTML=`<input type="checkbox" ${on[x[0]]?'checked':''}> <span style="color:${x[2]||'inherit'}">●</span> ${x[1]}`;
  l.querySelector('input').onchange=e=>{on[x[0]]=e.target.checked;store.set('sm_ind',on);build()};menu.appendChild(l)});
document.getElementById('indBtn').onclick=e=>{e.stopPropagation();menu.classList.toggle('open')};
document.addEventListener('click',e=>{if(!menu.contains(e.target))menu.classList.remove('open')});

// ---- chart (rebuilt from scratch when the type or indicators change; panes: price+volume, RSI, MACD)
const LC=LightweightCharts, box=document.getElementById('chart');
box.style.height=H+'px';
// fit to the window: the iframe is same-origin, so it can measure the page and resize itself
function fit(){if(!FIT)return;try{const fe=window.frameElement;if(!fe)return;
  const top=fe.getBoundingClientRect().top, inner=box.getBoundingClientRect().top;
  const h=Math.max(320,Math.min(H,Math.floor(window.parent.innerHeight-top-inner-20)));
  box.style.height=h+'px';fe.style.height=(inner+h+10)+'px';}catch(e){}}
fit();setTimeout(fit,400);setTimeout(fit,1500);
try{window.parent.addEventListener('resize',fit)}catch(e){}
let chart=null, main=null, markers=null, byTime={};
T.forEach((t,i)=>byTime[t]=i);
const ctypeSel=document.getElementById('ctype');ctypeSel.value=store.get('sm_ctype','candle');
ctypeSel.onchange=()=>{store.set('sm_ctype',ctypeSel.value);build()};
const NOLBL={priceLineVisible:false,lastValueVisible:false,crosshairMarkerVisible:false};

function line(vals,color,pane=0,opt={}){const s=chart.addSeries(LC.LineSeries,Object.assign({color,lineWidth:1.5},NOLBL,opt),pane);
  s.setData(vals.map((v,i)=>v==null?null:{time:T[i],value:+v.toFixed(4)}).filter(Boolean));return s}

function build(){
  let range=null;
  if(chart){try{range=chart.timeScale().getVisibleLogicalRange()}catch(e){} chart.remove();}
  chart=LC.createChart(box,{autoSize:true,
    layout:{background:{type:'solid',color:'transparent'},textColor:C.text,fontSize:11,panes:{separatorColor:C.border,separatorHoverColor:C.border,enableResize:true}},
    grid:{vertLines:{color:C.grid},horzLines:{color:C.grid}},
    rightPriceScale:{borderColor:C.border},
    timeScale:{borderColor:C.border,timeVisible:INTRA,secondsVisible:false,rightOffset:6},
    crosshair:{mode:LC.CrosshairMode.Normal}});
  if(!N)return;
  const ct=ctypeSel.value;
  let o=O,h=Hh,l=L,c=Cl;
  if(ct==='ha'){const ho=[],hc=[],hh=[],hl=[];for(let i=0;i<N;i++){hc[i]=(O[i]+Hh[i]+L[i]+Cl[i])/4;ho[i]=i?(ho[i-1]+hc[i-1])/2:(O[i]+Cl[i])/2;
    hh[i]=Math.max(Hh[i],ho[i],hc[i]);hl[i]=Math.min(L[i],ho[i],hc[i]);}o=ho;h=hh;l=hl;c=hc;}
  const bars=T.map((t,i)=>({time:t,open:o[i],high:h[i],low:l[i],close:c[i]}));
  if(ct==='line'){main=chart.addSeries(LC.LineSeries,{color:'#6366f1',lineWidth:2});main.setData(T.map((t,i)=>({time:t,value:Cl[i]})));}
  else if(ct==='area'){main=chart.addSeries(LC.AreaSeries,{lineColor:'#6366f1',topColor:'rgba(99,102,241,.35)',bottomColor:'rgba(99,102,241,.02)',lineWidth:2});
    main.setData(T.map((t,i)=>({time:t,value:Cl[i]})));}
  else if(ct==='bar'){main=chart.addSeries(LC.BarSeries,{upColor:UP,downColor:DN});main.setData(bars);}
  else{const hollow=ct==='hollow';main=chart.addSeries(LC.CandlestickSeries,{upColor:hollow?'rgba(0,0,0,0)':UP,downColor:DN,borderUpColor:UP,
      borderDownColor:DN,wickUpColor:UP,wickDownColor:DN,borderVisible:true});main.setData(bars);}
  main.priceScale().applyOptions({scaleMargins:{top:0.06,bottom:on.vol?0.2:0.05}});

  if(on.sma20)line(S20,'#38bdf8');
  if(on.sma50)line(S50,'#f59e0b');
  if(on.sma200)line(sma(Cl,200),'#a78bfa');
  if(on.ema9)line(ema(Cl,9),'#f472b6');
  if(on.ema21)line(ema(Cl,21),'#2dd4bf');
  if(on.bb){const m=sma(Cl,20),sd=std(Cl,20,m);line(m,'#94a3b8',0,{lineStyle:2});
    line(m.map((v,i)=>v==null?null:v+2*sd[i]),'#94a3b8');line(m.map((v,i)=>v==null?null:v-2*sd[i]),'#94a3b8');}
  if(on.vwap&&INTRA)line(vwap(),'#eab308',0,{lineWidth:2});
  if(on.st){const {st,dir}=supertrend();const s=chart.addSeries(LC.LineSeries,Object.assign({lineWidth:2},NOLBL),0);
    s.setData(st.map((v,i)=>v==null?null:{time:T[i],value:v,color:dir[i]===1?UP:DN}).filter(Boolean));}
  if(on.vol){const s=chart.addSeries(LC.HistogramSeries,{priceScaleId:'vol',priceFormat:{type:'volume'},lastValueVisible:false,priceLineVisible:false},0);
    s.setData(T.map((t,i)=>({time:t,value:V[i],color:Cl[i]>=O[i]?'rgba(34,197,94,.45)':'rgba(239,68,68,.45)'})));
    s.priceScale().applyOptions({scaleMargins:{top:0.82,bottom:0}});}
  let pane=0;
  if(on.rsi){pane++;const s=line(RSI,'#a78bfa',pane,{lastValueVisible:true});
    [[70,'rgba(239,68,68,.6)'],[60,'rgba(167,139,250,.9)'],[30,'rgba(34,197,94,.6)']].forEach(([p,c])=>s.createPriceLine({price:p,color:c,lineWidth:1,lineStyle:2,axisLabelVisible:true,title:''}));}
  if(on.macd){pane++;const hs=chart.addSeries(LC.HistogramSeries,{lastValueVisible:false,priceLineVisible:false},pane);
    hs.setData(macdH.map((v,i)=>v==null?null:{time:T[i],value:v,color:v>=0?'rgba(34,197,94,.5)':'rgba(239,68,68,.5)'}).filter(Boolean));
    const ml=line(macdL,'#38bdf8',pane,{lastValueVisible:true});line(macdS,'#f59e0b',pane);
    ml.createPriceLine({price:0,color:C.border,lineWidth:1,lineStyle:2,axisLabelVisible:false});}
  const sizePanes=()=>{try{const ps=chart.panes();if(ps.length<2)return;
      if(ps[0].setStretchFactor){ps[0].setStretchFactor(ps.length===2?3:2.4);for(let i=1;i<ps.length;i++)ps[i].setStretchFactor(0.8);}
      else{const sub=Math.round(H*0.18);for(let i=1;i<ps.length;i++)ps[i].setHeight(sub);}}catch(e){}};
  sizePanes();requestAnimationFrame(sizePanes);
  if(on.sig){const mk=[];for(let i=1;i<N;i++){
      if(macdL[i-1]!=null&&macdL[i-1]<=0&&macdL[i]>0)mk.push({time:T[i],position:'belowBar',color:UP,shape:'arrowUp',text:'M0'});
      if(macdL[i-1]!=null&&macdL[i-1]>=0&&macdL[i]<0)mk.push({time:T[i],position:'aboveBar',color:DN,shape:'arrowDown',text:'M0'});
      if(RSI[i-1]!=null&&RSI[i-1]<=60&&RSI[i]>60)mk.push({time:T[i],position:'belowBar',color:'#a78bfa',shape:'circle',text:'R60'});
      if(macdS[i-1]!=null&&macdS[i-1]<=0&&macdS[i]>0)mk.push({time:T[i],position:'belowBar',color:'#f59e0b',shape:'arrowUp',text:'S0'});
      if(macdS[i-1]!=null&&macdS[i-1]>=0&&macdS[i]<0)mk.push({time:T[i],position:'aboveBar',color:'#f472b6',shape:'arrowDown',text:'S0'});}
    LC.createSeriesMarkers(main,mk);}
  chart.subscribeCrosshairMove(p=>{legend(p&&p.time!=null&&byTime[p.time]!=null?byTime[p.time]:null)});
  chart.subscribeClick(onClick);
  drawn=[];drawSaved();legend(null);
  if(range)chart.timeScale().setVisibleLogicalRange(range);else recent();
}

// ---- legend
const lg=document.getElementById('legend');
function f(v,d=2){return v==null?'—':(+v).toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d})}
function vol(v){return v>=1e7?(v/1e7).toFixed(2)+' Cr':v>=1e5?(v/1e5).toFixed(2)+' L':Math.round(v).toLocaleString('en-IN')}
function legend(i){if(i==null)i=N-1;if(i<0)return;const pc=i?Cl[i-1]:O[i],ch=Cl[i]-pc,cp=pc?ch/pc*100:0,cls=ch>=0?'up':'dn';
  let t='';if(INTRA){const d=new Date(T[i]*1000);t=d.toISOString().slice(0,16).replace('T',' ');}else t=T[i];
  const extra=[];const val=(id,lab,arr,dd=2)=>{if(on[id]&&arr[i]!=null)extra.push(`<span class="k">${lab}</span> ${f(arr[i],dd)}`)};
  if(on.sma20)val('sma20','SMA20',S20);if(on.sma50)val('sma50','SMA50',S50);
  if(on.rsi)val('rsi','RSI',RSI,1);if(on.macd&&macdL[i]!=null)extra.push(`<span class="k">MACD</span> ${f(macdL[i])} <span class="k">Sig</span> ${f(macdS[i])}`);
  lg.innerHTML=`<div class="row"><span class="k">${t}</span> &nbsp;<span class="k">O</span> <b>${f(O[i])}</b> <span class="k">H</span> <b>${f(Hh[i])}</b> `+
    `<span class="k">L</span> <b>${f(L[i])}</b> <span class="k">C</span> <b class="${cls}">${f(Cl[i])}</b> <span class="${cls}">${ch>=0?'+':''}${f(ch)} (${ch>=0?'+':''}${cp.toFixed(2)}%)</span> `+
    `&nbsp;<span class="k">Vol</span> ${vol(V[i])}</div><div class="row">${extra.join(' &nbsp; ')}</div>`;}
// ---- drawings
const DKEY='sm_draw_'+SYM+'_'+TF;let drawings=store.get(DKEY,{h:[],t:[]});let tool=null,pending=null;var drawn=[];
const hint=document.getElementById('hint');
document.querySelectorAll('[data-tool]').forEach(b=>b.onclick=()=>{tool=tool===b.dataset.tool?null:b.dataset.tool;pending=null;
  document.querySelectorAll('[data-tool]').forEach(x=>x.classList.toggle('on',x.dataset.tool===tool));
  hint.style.display=tool?'block':'none';hint.textContent=tool==='trend'?'Click the first point…':tool==='hline'?'Click a price…':'';});
function drawSaved(){drawn.forEach(d=>{try{d.kind==='h'?main.removePriceLine(d.obj):chart.removeSeries(d.obj)}catch(e){}});drawn=[];
  drawings.h.forEach(p=>drawn.push({kind:'h',obj:main.createPriceLine({price:p,color:'#6366f1',lineWidth:1,lineStyle:0,axisLabelVisible:true,title:''})}));
  drawings.t.forEach(([a,b])=>{const s=chart.addSeries(LC.LineSeries,Object.assign({color:'#6366f1',lineWidth:2},NOLBL),0);
    const pts=[a,b].sort((x,y)=>(x.time>y.time?1:-1));if(pts[0].time===pts[1].time)return;s.setData(pts.map(p=>({time:p.time,value:p.price})));drawn.push({kind:'t',obj:s});});}
function onClick(p){if(!tool||!p||!p.point||!main||(p.paneIndex||0)>0)return;const price=main.coordinateToPrice(p.point.y);
  const time=p.time!=null?p.time:chart.timeScale().coordinateToTime(p.point.x);if(price==null||time==null)return;
  if(tool==='hline'){drawings.h.push(+price.toFixed(2));finish();}
  else if(!pending){pending={time,price:+price.toFixed(2)};hint.textContent='Click the second point…';}
  else{drawings.t.push([pending,{time,price:+price.toFixed(2)}]);pending=null;finish();}}
function finish(){tool=null;document.querySelectorAll('[data-tool]').forEach(x=>x.classList.remove('on'));hint.style.display='none';store.set(DKEY,drawings);drawSaved();}
document.getElementById('clear').onclick=()=>{drawings={h:[],t:[]};store.set(DKEY,drawings);drawSaved();};
document.getElementById('fit').onclick=()=>chart.timeScale().fitContent();
function recent(){const n=INTRA?(TF==='1m'?240:TF==='5m'?225:TF==='15m'?150:TF==='30m'?130:120):(TF==='1D'?130:TF==='1W'?104:60);
  chart.timeScale().setVisibleLogicalRange({from:Math.max(0,N-n),to:N+5});}
document.getElementById('recent').onclick=recent;

build();
</script></body></html>
"""
