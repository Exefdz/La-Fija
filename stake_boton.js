(async()=>{
const LF='https://la-fija.fijeza.workers.dev';
const box=document.createElement('div');
box.style.cssText='position:fixed;z-index:2147483647;top:16px;right:16px;max-width:320px;background:#0b1f1d;color:#2ff0d0;padding:14px 18px;border-radius:14px;font:600 14px/1.4 sans-serif;box-shadow:0 8px 30px rgba(0,0,0,.5)';
const msg=t=>{box.textContent='La Fija: '+t;};
document.body.appendChild(box);
if(!/stake/i.test(location.hostname)){msg('abri Stake primero y toca el boton ahi.');setTimeout(()=>box.remove(),6000);return;}
if(/league-of-legends/.test(location.pathname)){
const w2=window.open(LF+'/?stake=1','lafija');
msg('leyendo cuotas de LoL en Stake...');
const q2=async(query,variables)=>{const r=await fetch('/_api/v1/graphql',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({query,variables})});return (await r.json()).data;};
try{
const sp=await q2('query{slugSport(sport:"league-of-legends"){categoryList{slug tournamentList(type:upcoming,limit:20){slug}}}}',{});
const partidos=[],mk=[];
for(const c of sp.slugSport.categoryList)for(const tr of c.tournamentList){
const t=await q2('query($c:String!,$t:String!){slugTournament(sport:"league-of-legends",category:$c,tournament:$t){fixtureList(type:upcoming,limit:30){slug data{...on SportFixtureDataMatch{startTime competitors{name}}}}}}',{c:c.slug,t:tr.slug});
for(const f of t.slugTournament.fixtureList){if(!f.data||!f.data.competitors||f.data.competitors.length!==2)continue;
const s0=new Date(f.data.startTime).getTime();if(s0<Date.now()-6e5||s0>Date.now()+40*36e5)continue;
msg('leyendo '+f.data.competitors.map(x=>x.name).join(' vs ')+'...');
const g=await q2('query($f:String!){slugFixture(fixture:$f){groups(groups:["players","maps","main"],status:[active]){templates{markets{name status outcomes{name odds active}}}}}}',{f:f.slug});
const i=partidos.length;partidos.push({n1:f.data.competitors[0].name,n2:f.data.competitors[1].name,utc:new Date(f.data.startTime).toISOString()});
((g&&g.slugFixture&&g.slugFixture.groups)||[]).forEach(gr=>gr.templates.forEach(tt=>tt.markets.forEach(m=>{if(m.status!=='active')return;mk.push([i,m.name,m.outcomes.filter(o=>o.active!==false).map(o=>[o.name,Math.round(o.odds*100)/100])]);})));}}
if(!mk.length){msg('Stake todavia no tiene cuotas de LoL para los proximos partidos.');setTimeout(()=>box.remove(),8000);return;}
if(!w2){msg('el navegador bloqueo la ventana de La Fija. Permiti ventanas emergentes para Stake y volve a tocar el boton.');return;}
const data={v:1,generado:new Date().toISOString(),partidos,mk};let ok=false;
window.addEventListener('message',e=>{if(e.origin===LF&&e.data==='ok-stake')ok=true;});
msg('enviando '+mk.length+' mercados de LoL a La Fija...');
for(let n=0;n<90&&!ok;n++){try{w2.postMessage({tipo:'stakelol',data},LF);}catch(e){}await new Promise(r=>setTimeout(r,500));}
msg(ok?'listo, '+mk.length+' mercados de LoL de '+partidos.length+' partidos cargados.':'no pude pasar las cuotas. Fijate que La Fija haya abierto con tu sesion iniciada y volve a tocar el boton.');
}catch(e){msg('algo fallo leyendo LoL ('+e.message+').');}
setTimeout(()=>box.remove(),9000);return;}
const w=window.open(LF+'/?stake=1','lafija');
msg('leyendo cuotas de Stake...');
const q=async(query,variables)=>{const r=await fetch('/_api/v1/graphql',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({query,variables})});return (await r.json()).data;};
const rd=x=>x?Math.round(x*100)/100:null;
try{
const t=await q('query($s:String!,$c:String!,$t:String!){slugTournament(sport:$s,category:$c,tournament:$t){fixtureList(type:upcoming,limit:40){slug data{...on SportFixtureDataMatch{startTime competitors{name}}}}}}',{s:'basketball',c:'usa',t:'nba'});
const now=Date.now();
const fx=t.slugTournament.fixtureList.filter(f=>f.data&&f.data.startTime&&f.data.competitors&&f.data.competitors.length===2).filter(f=>{const s=new Date(f.data.startTime).getTime();return s>now-6e5&&s<now+40*36e5;});
const partidos=[],props=[];
for(const f of fx){
msg('leyendo '+f.data.competitors.map(c=>c.name).join(' vs ')+'...');
const d=await q('query($f:String!){slugFixture(fixture:$f){swishGameCompetitorTeams{players{name markets(inPlay:false,statTypes:[player]){stat{name} lines{line over under suspended balanced}}}}}}',{f:f.slug});
const i=partidos.length;
partidos.push({n1:f.data.competitors[0].name,n2:f.data.competitors[1].name,utc:new Date(f.data.startTime).toISOString()});
((d&&d.slugFixture&&d.slugFixture.swishGameCompetitorTeams)||[]).forEach(tm=>(tm.players||[]).forEach(p=>(p.markets||[]).forEach(m=>{const k=String((m.stat&&m.stat.name)||'').slice(0,40);if(!k||/quarter|half|first|1st|attempt|scorer|foul|double|triple/i.test(k))return;(m.lines||[]).forEach(l=>{if(l.suspended)return;props.push([p.name,i,k,l.line,rd(l.over),rd(l.under),l.balanced?1:0]);});})));
}
if(!props.length){msg('Stake todavia no tiene props para los proximos partidos.');setTimeout(()=>box.remove(),8000);return;}
if(!w){msg('el navegador bloqueo la ventana de La Fija. Permiti ventanas emergentes para Stake y volve a tocar el boton.');return;}
const data={v:1,generado:new Date().toISOString(),partidos,props};
let ok=false;
window.addEventListener('message',e=>{if(e.origin===LF&&e.data==='ok-stake')ok=true;});
msg('enviando '+props.length+' cuotas a La Fija...');
for(let n=0;n<90&&!ok;n++){try{w.postMessage({tipo:'stake',data},LF);}catch(e){}await new Promise(r=>setTimeout(r,500));}
msg(ok?'listo, '+props.length+' cuotas de Stake de '+partidos.length+' partidos cargadas.':'no pude pasar las cuotas. Fijate que La Fija haya abierto con tu sesion iniciada y volve a tocar el boton.');
}catch(e){msg('algo fallo leyendo Stake ('+e.message+').');}
setTimeout(()=>box.remove(),9000);
})();
