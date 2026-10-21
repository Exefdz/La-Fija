import requests
H={"user-agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36","referer":"https://www.rotoballer.com/todays-nba-starting-lineups-daily-basketball-starters"}
open("debug/lineups.js","w").write(requests.get("https://www.rotoballer.com/api/rbapps/nba/nba_lineups.js?v=766d5dfbfc",headers=H,timeout=30).text)
