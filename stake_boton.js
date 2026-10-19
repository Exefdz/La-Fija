(async()=>{
const LF='https://la-fija.fijeza.workers.dev';
const box=document.createElement('div');
box.style.cssText='position:fixed;z-index:2147483647;top:16px;right:16px;max-width:320px;background:#0b1f1d;color:#2ff0d0;padding:14px 18px;border-radius:14px;font:600 14px/1.4 sans-serif;box-shadow:0 8px 30px rgba(0,0,0,.5)';
const msg=t=>{box.textContent='La Fija: '+t;};
document.body.appendChild(box);
if(!/stake/i.test(location.hostname)){msg('abri Stake primero y toca el boton ahi.');setTimeout(()=>box.remove(),6000);return;}
const w=window.open(LF+'/?stake=1','lafija');
msg('leyendo cuotas de Stake...');
const q=async(query,variables)=>{const r=await fetch('/_api/v1/graphql',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({query,variables})});return (await r.json()).data;};
const mk=n=>{n=(n||'').toLowerCase();if(/quarter|half|first|1st|double|triple/.test(n))return null;if(/three|3pt|3-p|3 p/.test(n))return 'fg3m';const p=/point/.test(n),r=/rebound/.test(n),a=/assist/.test(n);if(p&&r&&a)return 'pra';if(p&&r)return 'pr';if(p&&a)return 'pa';if(r&&a)return 'ra';if(/steal/.test(n)&&/block/.test(n))return 'sb';if(p)return 'pts';if(r)return 'reb';if(a)return 'ast';if(/steal/.test(n))return 'stl';if(/block/.test(n))return 'blk';if(/turnover/.test(n))return 'tov';return null;};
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
((d&&d.slugFixture&&d.slugFixture.swishGameCompetitorTeams)||[]).forEach(tm=>(tm.players||[]).forEach(p=>(p.markets||[]).forEach(m=>{const k=mk(m.stat&&m.stat.name);if(!k)return;(m.lines||[]).forEach(l=>{if(l.suspended)return;props.push([p.name,i,k,l.line,rd(l.over),rd(l.under),l.balanced?1:0]);});})));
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
