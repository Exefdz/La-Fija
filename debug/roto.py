import requests
H={"user-agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36","accept-language":"en-US,en;q=0.9"}
for n,u in [("news","https://www.rotoballer.com/player-news?sport=nba"),("lineups","https://www.rotoballer.com/todays-nba-starting-lineups-daily-basketball-starters")]:
    open(f"debug/{n}.html","w").write(requests.get(u,headers=H,timeout=30).text)
