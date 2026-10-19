import json, requests
Q1 = 'query T($sport:String!,$category:String!,$tournament:String!){ slugTournament(sport:$sport,category:$category,tournament:$tournament){ name fixtureList(type:upcoming, limit:20){ slug name } } }'
Q2 = 'query P($fixture:String!){ slugFixture(fixture:$fixture){ name swishGameCompetitorTeams{ name players{ name markets(inPlay:false, statTypes:[player]){ stat{name} lines{line over under suspended balanced} } } } } }'
out = []
H = {"content-type": "application/json", "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"}
for dom in ["stake1017.com", "stake.com", "stake.bet", "stake.games"]:
    for q, v in [(Q1, {"sport": "basketball", "category": "usa", "tournament": "nba"}),
                 (Q2, {"fixture": "46805509-detroit-pistons-boston-celtics"})]:
        try:
            r = requests.post(f"https://{dom}/_api/v1/graphql", json={"query": q, "variables": v}, headers=H, timeout=30)
            out.append(f"{dom} {r.status_code} {r.headers.get('server')} {r.text[:300]!r}")
        except Exception as e:
            out.append(f"{dom} ERR {e}")
open("debug/stake.txt", "w").write("\n".join(out))
print("\n".join(out))
