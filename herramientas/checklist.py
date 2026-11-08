# uso: python3 checklist.py <toolresult> TEAM1,TEAM2 "Ausente1;Ausente2" [minOdd maxOdd]
import json,re,sys,unicodedata
from collections import defaultdict
raw=json.load(open(sys.argv[1]))[0]['text'].replace('\\"','"')
M=json.loads(re.search(r'NBA(\[.*?\])NBA',raw).group(1))
TEAMS=sys.argv[2].split(',');AUS=[x for x in (sys.argv[3].split(';') if len(sys.argv)>3 else []) if x]
LO,HI=(float(sys.argv[4]),float(sys.argv[5])) if len(sys.argv)>5 else (1.25,1.75)
import os
R=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','data')+'/'
s=open(R+'datos.js').read();d=json.loads(s[s.index('=')+1:].strip().rstrip(';'))
t=open(R+'trk.js').read();T=json.loads(t[t.index('=')+1:].strip().rstrip(';'))
J=d['jugadores'];C={c:i for i,c in enumerate(d['cols'])};LES=d['lesiones']
BLACK={'Wendell Carter Jr.'}
OPP={TEAMS[0]:TEAMS[1],TEAMS[1]:TEAMS[0]}
A=defaultdict(lambda:defaultdict(float));GG=defaultdict(set)
for r in d['logs']:
  if r[7]!='2026-27' or r[8]!='REG': continue
  for k in('pts','reb','ast','fg3m'):A[r[C['opp']]][k]+=r[C[k]]
  GG[r[C['opp']]].add(r[C['gid']])
rank={k:{x:i+1 for i,x in enumerate(sorted(A,key=lambda t:-A[t][k]/len(GG[t])))} for k in('pts','reb','ast','fg3m')}
norm=lambda x:unicodedata.normalize('NFKD',x).encode('ascii','ignore').decode().lower().replace('.','').replace(' jr','').strip()
byn={norm(v['n']):k for k,v in J.items()}
ausg=set()
for a in AUS:
  p=byn.get(norm(a))
  if p: ausg|={r[C['gid']] for r in d['logs'] if str(r[0])==p and r[7]=='2026-27' and r[C['min']]}
for tm in TEAMS: print(tm,'bajas datos:',[J[k]['n']+'('+v['s'][:3]+')' for k,v in LES.items() if k in J and J[k]['t']==tm],'| rival permite rk pts/reb/ast/3:',[rank[k][OPP[tm]] for k in('pts','reb','ast','fg3m')])
F={'points':['pts'],'rebounds':['reb'],'assists':['ast'],'threesmade':['fg3m'],'points+rebounds':['pts','reb'],'points+assists':['pts','ast'],'assists+rebounds':['ast','reb'],'points+assists+rebounds':['pts','reb','ast']}
res={}
for name,st,lines in M:
  if st not in F or name in BLACK or name in AUS: continue
  pid=byn.get(norm(name))
  if not pid or J[pid]['t'] not in OPP or LES.get(pid,{}).get('s')=='Out': continue
  tm=J[pid]['t'];o=OPP[tm]
  cur=sorted([r for r in d['logs'] if str(r[0])==pid and r[7]=='2026-27' and r[8]=='REG' and r[C['min']]],key=lambda r:r[3])
  prev=[r for r in d['logs'] if str(r[0])==pid and r[7]=='2025-26' and r[8]=='REG' and r[C['min']]]
  if len(cur)<4: continue
  mins=[round(r[C['min']]) for r in cur]
  if min(mins[-3:])<22: continue
  v=lambda r:sum(r[C[k]] for k in F[st]);vals=[v(r) for r in cur];pv=[v(r) for r in prev]
  sin=[v(r) for r in cur if r[C['gid']] not in ausg] if AUS else []
  vsop=[v(r) for r in d['logs'] if str(r[0])==pid and r[C['opp']]==o and r[7] in('2026-27','2025-26') and r[C['min']]][-2:]
  rk=round(sum(rank[k][o] for k in F[st])/len(F[st]))
  pot=''
  if st in('assists','rebounds'):
    i=0 if st=='assists' else 1;pp=[T[r[3]][pid][i] for r in cur if r[3] in T and pid in T[r[3]] and T[r[3]][pid] and T[r[3]][pid][i] is not None]
    pot=round(sum(pp)/len(pp),1) if pp else ''
  for ln,od,ud in lines:
    for side,odd in (('O',od),('U',ud)):
      if not(LO<=odd<=HI): continue
      if side=='U' and st=='rebounds': continue
      h=sum((x>ln) if side=='O' else (x<ln) for x in vals);ph=sum((x>ln) if side=='O' else (x<ln) for x in pv)/len(pv) if len(pv)>=20 else None
      hs=sum((x>ln) if side=='O' else (x<ln) for x in sin) if sin else None
      if h<len(vals)-1 or (ph is not None and ph<0.6): continue
      ok_rk=(side=='O' and rk<=18) or (side=='U' and rk>=13)
      k=(name,st,side)
      if k not in res or odd>res[k][0]:
        res[k]=(odd,tm,name,st,side,ln,f"{h}/{len(vals)}",'añoPas',round(ph*100) if ph is not None else '-','rk',rk,'OK' if ok_rk else 'malCruce','sinAus',(f"{hs}/{len(sin)}" if sin else '-'),'pot',pot,'vsRival',vsop,vals[-8:],mins[-3:],LES.get(pid,{}).get('s',''))
for r in sorted(res.values(),key=lambda x:(x[11]!='OK',x[1],x[2])): print(r)
