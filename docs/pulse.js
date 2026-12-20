'use strict';
const $=selector=>document.querySelector(selector);
const fmtPct=(v,d=1)=>Number.isFinite(v)?(v*100).toFixed(d)+'%':'—';
const fixed=(v,d=2)=>Number.isFinite(v)?v.toFixed(d):'—';
const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const PALETTE=['#7593ac','#b9a6fa','#82e3e8'];
const BTC_KEYS=['market','market_and_social_count','market_count_and_sentiment'];
const USD_LABELS=['Market','+ Discussion count','+ Net stance'];
let data, mode='btc', view='rank';

function text(selector,value){$(selector).textContent=value;}
function cells(items){
  $('#stats').innerHTML=items.map(([name,value,cls])=>'<li><span>'+esc(name)+'</span><b class="'+(cls==='loss'?'loss':'')+'">'+esc(value)+'</b></li>').join('');
}
function detail(items){
  $('#readout').innerHTML=items.map(([name,value])=>'<div><dt>'+esc(name)+'</dt><dd>'+esc(value)+'</dd></div>').join('');
}
function table(headers,rows){
  $('#result-table').innerHTML='<table><thead><tr>'+headers.map(h=>'<th scope="col">'+esc(h)+'</th>').join('')+
    '</tr></thead><tbody>'+rows.map(([head,...rest])=>'<tr><th scope="row">'+esc(head)+'</th>'+rest.map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
}
function controls(options){
  $('#chart-controls').innerHTML=options.map(([id,label])=>'<button type="button" data-view="'+id+'" aria-pressed="'+(view===id)+'">'+esc(label)+'</button>').join('');
}
function applyView(v){
  if(!(mode==='btc'?['rank','10','25']:['equity','market']).includes(v))return;
  view=v;render();
  const target=document.querySelector('[data-view="'+v+'"]');
  if(target)target.focus({preventScroll:true});
}
function svgWrap(body, title, h=230){
  return '<svg viewBox="0 0 660 '+h+'" role="img" aria-label="'+esc(title)+'">'+body+'</svg>';
}
function barChart(values, label, pct){
  const abs=Math.max(...values.map(Math.abs),pct ? .03 : .035);
  const strength=abs*1.25, left=165, right=623, origin=right;
  const x=v=>origin+(v/strength)*(right-left);
  let s='<line x1="'+origin+'" x2="'+origin+'" y1="21" y2="177" class="zeroline"/>';
  for(let k=0;k<=3;k++){
    const v=-strength*k/3, cx=x(v);
    s+='<line x1="'+cx+'" x2="'+cx+'" y1="20" y2="175" class="gridline"/>'+
       '<text x="'+cx+'" y="196" text-anchor="middle" class="axis">'+esc(pct?fmtPct(v,0):fixed(v,2))+'</text>';
  }
  values.forEach((v,i)=>{
    const end=x(v), y=33+i*47;
    s+='<text x="12" y="'+(y+14)+'" class="axis">'+esc(USD_LABELS[i])+'</text>'+
       '<rect x="'+end+'" y="'+y+'" width="'+(origin-end)+'" height="19" fill="'+PALETTE[i]+'" />'+
       '<text x="'+(end-6)+'" y="'+(y+14)+'" text-anchor="end" class="chart-value">'+esc(pct?fmtPct(v,2):fixed(v,3))+'</text>';
  });
  return svgWrap(s,label,210);
}
function lineChart(rows, series, format, includeZero){
  const coords={x0:54,x1:640,y0:15,y1:191};
  const values=rows.flatMap(r=>series.map(([k])=>r[k])).filter(Number.isFinite);
  if(includeZero)values.push(0);
  const vmin=Math.min(...values), vmax=Math.max(...values);
  const pad=Math.max((vmax-vmin)*.10,.005), ymin=vmin-pad, ymax=vmax+pad;
  const x=i=>coords.x0+(i/Math.max(1,rows.length-1))*(coords.x1-coords.x0);
  const y=v=>coords.y1-((v-ymin)/(ymax-ymin))*(coords.y1-coords.y0);
  let inner='';
  for(let k=0;k<=4;k++){
    const v=ymin+k*(ymax-ymin)/4, cy=y(v);
    inner+='<line x1="54" x2="640" y1="'+cy+'" y2="'+cy+'" class="gridline"/>'+
           '<text x="47" y="'+(cy+4)+'" text-anchor="end" class="axis">'+esc(format(v))+'</text>';
  }
  Array.from(new Set([0, Math.floor((rows.length-1)/2), rows.length-1])).forEach(i=>{
    const xx=x(i);
    inner+='<line x1="'+xx+'" x2="'+xx+'" y1="15" y2="191" class="gridline"/><text x="'+xx+'" y="215" text-anchor="'+(i===0?'start':i===rows.length-1?'end':'middle')+'" class="axis">'+esc(rows[i].date)+'</text>';
  });
  series.forEach(([k,_,color])=>{
    let path='', drawing=false;
    rows.forEach((r,i)=>{
      if(!Number.isFinite(r[k])){drawing=false;return;}
      path+=(drawing?'L':'M')+x(i).toFixed(2)+' '+y(r[k]).toFixed(2)+' ';
      drawing=true;
    });
    inner+='<path d="'+path+'" class="series" stroke="'+color+'"/>';
  });
  inner+='<line id="crosshair" x1="0" x2="0" y1="15" y2="191" class="zeroline" visibility="hidden"/>';
  const legend=series.map(([,name,color])=>'<span><i style="background:'+color+'"></i>'+esc(name)+'</span>').join('');
  $('#graph').innerHTML=svgWrap(inner,$('#plot-title').textContent)+'<div class="graph-key">'+legend+
   '</div><div class="graph-readout" aria-live="off" id="graph-readout"></div>';
  const svg=$('#graph svg'), cursor=$('#crosshair');
  function select(i){
    const r=rows[i],xx=x(i);
    cursor.setAttribute('x1',xx);cursor.setAttribute('x2',xx);cursor.setAttribute('visibility','visible');
    text('#graph-readout',r.date+' UTC · '+series.map(([key,label])=>label+' '+format(r[key])).join(' · '));
  }
  svg.addEventListener('pointermove',ev=>{
    const bounds=svg.getBoundingClientRect(), fraction=((ev.clientX-bounds.left)/bounds.width*660-coords.x0)/(coords.x1-coords.x0);
    select(Math.max(0,Math.min(rows.length-1,Math.round(fraction*(rows.length-1)))));
  });
  svg.addEventListener('pointerleave',()=>select(rows.length-1));
  select(rows.length-1);
}
function renderBtc(){
 const btc=data.btc, models=BTC_KEYS.map(key=>btc.models[key]);
 const b=models[0],f=models[2],cost=view==='25'?'25':'10';
 $('#asset-symbol').innerHTML='BTC<span>/USD</span>';
 $('#evidence-badge').className='badge';text('#evidence-badge','HISTORICAL ARCHIVE');
 text('#sample-date','2019 holdout · '+btc.test_first_execution.slice(0,10)+' → '+btc.test_last_exit.slice(0,10)+' UTC');
 cells([['Holdout decisions',btc.test_rows],['With sentiment · rank IC',fixed(f.rank_ic,3),'loss'],['Net · '+cost+' bps',fmtPct(f.costs[cost].net,2),'loss'],['Position changes vs. base',0]]);
 controls([['rank','Rank IC'],['10','10 bps'],['25','25 bps']]);text('#plot-kicker','01 / MODEL COMPARISON');
 text('#plot-title',view==='rank'?'Holdout forecast ranking':'Net return after '+view+' bps per trade side');
 $('#graph').innerHTML=barChart(view==='rank'?models.map(m=>m.rank_ic):models.map(m=>m.costs[cost].net),$('#plot-title').textContent,view!=='rank');
 text('#chart-caption',view==='rank'?'Rank IC measures whether higher forecasts rank ahead of higher subsequent returns. Zero means no rank association.':
   'Every model stayed long in this archived period. Same positions and fees produced the same result; no end liquidation is assumed.');
 table(['Research arm','Rank IC','Net return','Exposure'],models.map((m,i)=>[USD_LABELS[i],fixed(m.rank_ic,3),fmtPct(m.costs[cost].net,2),fmtPct(m.costs[cost].exposure,0)]));
 text('#verdict-title','The forecasts changed. The trades did not.');
 text('#verdict-text','Reddit counts and polarity changed how the models ranked days. All three still predicted positive returns on every holdout decision, so none reduced exposure during the decline.');
 detail([['Comparison','Price + market volume → + count → + stance'],['Training context',btc.train_rows+' earlier eligible observations'],['Data boundary','One archived market period; no live feed or claim of general edge']]);
 $('#case-link').href='https://github.com/arthurlaw0722/social-media-sentiment-trading/blob/main/BTC_CASE.md';text('#case-link','Read the BTC case →');
}
function renderEquity(){
 const e=data.equity,a=e.summary['Price trend'],b=e.summary['Price trend + sentiment'];
 $('#asset-symbol').innerHTML='US<span>/EQ</span>';
 $('#evidence-badge').className='badge demo';text('#evidence-badge','SYNTHETIC DEMO');
 text('#sample-date',e.holdout[0].date+' → '+e.holdout.at(-1).date+' · simulated');
 cells([['Holdout sessions',e.holdout.length],['Price only · exposure',fmtPct(a.Exposure)],['With sentiment · exposure',fmtPct(b.Exposure)],['Net return difference',((b['Net return']-a['Net return'])*100).toFixed(2)+' pp']]);
 controls([['equity','Net equity'],['market','Demo close']]);text('#plot-kicker','01 / SIMULATED WORKFLOW');
 if(view==='equity'){
   text('#plot-title','Identical costs, different exposure');
   lineChart(e.holdout,[['baseline','Price only',PALETTE[0]],['sentiment','With sentiment',PALETTE[2]]],v=>fixed(v,3),false);
   text('#chart-caption','After-cost account value starts at one unit before the first fee. These are generated prices and posts, not a real US equity.');
 }else{
   text('#plot-title','Synthetic price history');
   lineChart(e.history,[['close','Synthetic close',PALETTE[2]]],v=>fixed(v,1),false);
   text('#chart-caption','Full synthetic price input, including context before the chronological holdout. Prices and posts were generated together.');
 }
 table(['Research arm','Net return','Max drawdown','Exposure'],[['Price only',a],['With sentiment',b]].map(([name,m])=>[name,fmtPct(m['Net return'],2),fmtPct(m['Max drawdown'],2),fmtPct(m.Exposure)]));
 text('#verdict-title','Lower exposure can look like a better signal.');
 text('#verdict-text','In the demo, adding a sentiment filter reduced how often the rule was invested. That is a useful software check, not evidence of a forecasting advantage.');
 detail([['Covered price-long opportunities',e.kept+' kept / '+e.vetoed+' vetoed'],['Fees',e.cost_bps+' bps per execution side'],['Real US equity validation','Not run. Needs an authorised history of posts and market closes.']]);
 $('#case-link').href='https://github.com/arthurlaw0722/social-media-sentiment-trading#signal-test';text('#case-link','See the fixed test protocol →');
}
function render(){
  document.querySelectorAll('[data-mode]').forEach(btn=>btn.setAttribute('aria-pressed',String(btn.dataset.mode===mode)));
  if(mode==='btc')renderBtc();else renderEquity();
}
function validSnapshot(x){
 return x&&x.schema_version===1&&x.btc&&x.equity&&BTC_KEYS.every(k=>Number.isFinite(x.btc.models?.[k]?.rank_ic))&&
 x.equity.holdout.length>1&&x.equity.history.length>1;
}
function init(){
 document.querySelectorAll('[data-mode]').forEach(b=>b.addEventListener('click',()=>{
    if(!data || b.dataset.mode===mode)return;
    mode=b.dataset.mode;view=mode==='btc'?'rank':'equity';render();
 }));
 $('#chart-controls').addEventListener('click',e=>{const b=e.target.closest('button[data-view]');if(b&&data)applyView(b.dataset.view);});
 fetch('data/research.json').then(r=>{if(!r.ok)throw new Error('Snapshot unavailable');return r.json();}).then(s=>{
   if(!validSnapshot(s))throw new Error('Unsupported snapshot');
   data=s;render();
 }).catch(()=>{
   text('#graph','No study snapshot loaded.');const error=$('#load-error');
   error.textContent='The research snapshot could not be read. Reload the hosted page, or serve the docs directory over HTTP when working locally.';error.hidden=false;
 });
}
document.addEventListener('DOMContentLoaded',init);
