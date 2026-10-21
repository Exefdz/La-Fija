import requests,re
H={"user-agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36","accept-language":"en-US,en;q=0.9"}
out=[]
for u in ["https://www.rotoballer.com/nba","https://www.rotoballer.com/todays-nba-starting-lineups-daily-basketball-starters","https://www.rotoballer.com/player-news?sport=nba","https://www.rotoballer.com/wp-json/wp/v2/posts?per_page=2"]:
    try:
        r=requests.get(u,headers=H,timeout=30); t=r.text
        out.append(f"== {u} {r.status_code} len={len(t)} xfo={r.headers.get('x-frame-options')} csp={str(r.headers.get('content-security-policy'))[:120]} server={r.headers.get('server')}")
        out.append("  title: "+(re.search(r'<title>(.*?)</title>',t,re.S) or [None,''])[1][:100])
        for k in ['Starters','Confirmed','Expected','PG','news-update','player-news','wp-json','ajax','api/']:
            out.append(f"  {k}: {t.count(k)}")
        out.append("  apis: "+", ".join(sorted(set(re.findall(r'https?://[^"\' ]*(?:api|json|ajax)[^"\' ]{0,80}',t)))[:15]))
    except Exception as e: out.append(f"{u} ERR {e}")
open("debug/roto.txt","w").write("\n".join(out))
