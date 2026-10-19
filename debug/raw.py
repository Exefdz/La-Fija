import json, os, requests, collections
K = os.environ["ODDSPAPI_KEY"]; B = "https://api.oddspapi.io/v4/"
def g(p, **q):
    q["apiKey"] = K
    r = requests.get(B + p, params=q, timeout=60); print(p, r.status_code); return r.json()
ms = g("markets", sportId=11)
ms = ms if isinstance(ms, list) else ms.get("data", [])
names = {}
for m in ms:
    for o in m.get("outcomes", []):
        names[str(o.get("outcomeId"))] = (m.get("marketId"), m.get("marketName"), m.get("handicap"), o.get("outcomeName"), m.get("playerProp"))
out = []
for fid in ["id1100013273682354", "id1100013273682356"]:
    od = g("odds", fixtureId=fid, bookmakers="stake,bet365.bet.ar")
    out.append(f"\n===== {fid} keys={list(od.keys())}")
    for casa, bk in (od.get("bookmakerOdds") or {}).items():
        cnt = collections.Counter(); ejemplos = {}
        for mid, m in (bk.get("markets") or {}).items():
            for oid, o in (m.get("outcomes") or {}).items():
                for pid, e in (o.get("players") or {}).items():
                    n = names.get(str(oid), (mid, "?", None, "?", None))
                    cnt[(n[1], n[4])] += 1
                    ejemplos.setdefault((n[1], n[4]), (mid, oid, n, pid, e))
                    if str(pid) in ("1512651", "1478984", "608194") or "Robinson" in json.dumps(e):
                        out.append(f"ROB {casa} mid={mid} oid={oid} {n} pid={pid} {json.dumps(e)[:300]}")
        out.append(f"\n--- {casa}: {sum(cnt.values())} entradas")
        for k, v in cnt.most_common():
            out.append(f"  {v:4d} {k}  ej={json.dumps(ejemplos[k], default=str)[:400]}")
os.makedirs("debug", exist_ok=True)
open("debug/out.txt", "w").write("\n".join(out))
