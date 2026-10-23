# Baja los datos de partidas profesionales de LoL (Oracle's Elixir) y arma data/lol.js
# Fuente: https://oracleselixir.com/tools/downloads (se actualiza una vez por dia)
import csv, json, os, sys, datetime, collections

ANIO = os.environ.get("LOL_ANIO", "2026")
ID_ARCHIVO = {"2026": "1hnpbrUpBMS1TZI7IovfpKeZfWJH1Aptm", "2025": "1v6LRphp2kYciU4SXp0PCjEMuev1bDejc"}
CARPETA = "https://drive.google.com/drive/folders/1gLSw0RLjBbtaNy0dgnGQDAZOHIgCe-HH"
LIGAS = {"LCK", "LPL", "LEC", "LCS", "LTA", "LTA N", "LTA S", "CBLOL", "LCP", "PCS", "VCS", "LJL",
         "WLDs", "MSI", "FST", "EWC"}
MUNDIAL = []
ROL = {"top": "TOP", "jng": "JG", "mid": "MID", "bot": "ADC", "sup": "SUP"}


def bajar_directo(fid, destino):
    import requests
    r = requests.get("https://drive.usercontent.google.com/download",
                     params={"id": fid, "export": "download", "confirm": "t"}, timeout=300)
    print("descarga directa:", r.status_code, len(r.content), r.content[:120])
    if r.ok and r.content[:20].lower().startswith(b"gameid"):
        open(destino, "wb").write(r.content)
        return True
    return False


def bajar(destino):
    import gdown
    fid = ID_ARCHIVO.get(ANIO)
    if fid and bajar_directo(fid, destino):
        return
    if fid:
        try:
            if gdown.download(id=fid, output=destino, quiet=True) and os.path.getsize(destino) > 1e6:
                return
        except Exception as e:
            print("Fallo el id fijo:", e)
    # plan B: buscar el archivo del año en la carpeta
    for f in gdown.download_folder(CARPETA, skip_download=True, quiet=True) or []:
        if f.path.startswith(ANIO + "_"):
            gdown.download(id=f.id, output=destino, quiet=True)
            return
    sys.exit("No pude bajar el archivo de Oracle's Elixir")


# ---------- Respaldo: Leaguepedia (cuando Drive esta trabado) ----------
LP_PATRONES = ["LCK/{a} Season%", "LPL/{a} Season%", "LEC/{a} Season%", "LTA%/{a} Season%", "LCS/{a} Season%",
               "LCP/{a} Season%", "CBLOL/{a} Season%", "{a} Season World Championship%",
               "{a} Mid-Season Invitational%", "{a} First Stand%", "Esports World Cup {a}%"]
LP_ROL = {"Top": "TOP", "Jungle": "JG", "Mid": "MID", "Bot": "ADC", "Support": "SUP"}


def liga_de(page):
    if "World Championship" in page: return "WLDs"
    if "Mid-Season" in page: return "MSI"
    if "First Stand" in page: return "FST"
    if "Esports World Cup" in page: return "EWC"
    return page.split("/")[0]


def leaguepedia():
    import requests, time, re
    where = "(" + " OR ".join(f'SG.OverviewPage LIKE "{p.format(a=ANIO)}"' for p in LP_PATRONES) + ")"
    params = {"action": "cargoquery", "format": "json", "limit": 500,
              "tables": "ScoreboardGames=SG,ScoreboardPlayers=SP", "join_on": "SG.GameId=SP.GameId",
              "fields": "SP.Link=jug,SP.Team=eq,SP.Role=rol,SP.Champion=champ,SP.Kills=k,SP.Deaths=d,SP.Assists=a,"
                        "SP.PlayerWin=win,SG.DateTime_UTC=fecha,SG.Team1=t1,SG.Team2=t2,SG.Team1Kills=k1,"
                        "SG.Team2Kills=k2,SG.Gamelength_Number=mins,SG.OverviewPage=pag,SG.GameId=gid,SG.N_GameInMatch=mapa,SG.Patch=parche,"
                        "SG.Team1Towers=to1,SG.Team2Towers=to2,SG.Team1Dragons=dr1,SG.Team2Dragons=dr2,SG.Team1Barons=ba1,SG.Team2Barons=ba2",
              "where": where, "order_by": "SG.DateTime_UTC,SG.GameId"}
    filas, off, ses = [], 0, requests.Session()
    ses.headers["User-Agent"] = "LaFija/1.0 (props personales)"
    API = "https://lol.fandom.com/api.php"
    usu = (os.environ.get("LP_USER") or "").strip().split(":")[-1].strip()
    cla = (os.environ.get("LP_PASS") or "").strip().split(":")[-1].strip()
    if usu and cla:
        tok = ses.get(API, params={"action": "query", "meta": "tokens", "type": "login", "format": "json"}, timeout=60).json()["query"]["tokens"]["logintoken"]
        res = ses.post(API, data={"action": "login", "lgname": usu, "lgpassword": cla, "lgtoken": tok, "format": "json"}, timeout=60).json()
        print("Login Leaguepedia:", res.get("login", {}).get("result"), res.get("login", {}).get("reason", ""))
    else:
        print("Leaguepedia sin usuario (LP_USER/LP_PASS vacios)")
    while True:
        for intento in range(12):
            d = ses.get(API, params={**params, "offset": off}, timeout=60).json()
            if "error" not in d: break
            print("Leaguepedia:", d["error"].get("code"), "espero..."); time.sleep(20 + intento * 10)
        else:
            sys.exit("Leaguepedia no responde")
        rs = [x["title"] for x in d.get("cargoquery", [])]
        for x in rs:
            k, de, a, k1, k2 = num(x["k"]), num(x["d"]), num(x["a"]), num(x["k1"]), num(x["k2"])
            if None in (k, de, a, k1, k2) or x["rol"] not in LP_ROL: continue
            propio = x["eq"] == x["t1"]
            filas.append([re.sub(r"\s*\(.*\)$", "", x["jug"]), x["eq"], x["fecha"][:10], liga_de(x["pag"]),
                          x["t2"] if propio else x["t1"], x["champ"], 1 if x["win"] == "Yes" else 0, k, de, a,
                          k1 if propio else k2, k1 + k2, round(float(x["mins"] or 0), 1), x["gid"],
                          num(x["mapa"]) or 1, x["parche"] or "", LP_ROL[x["rol"]]]
                         + ([num(x["to1"]), num(x["to2"]), num(x["dr1"]), num(x["dr2"]), num(x["ba1"]), num(x["ba2"])] if propio
                            else [num(x["to2"]), num(x["to1"]), num(x["dr2"]), num(x["dr1"]), num(x["ba2"]), num(x["ba1"])]))
        print("Leaguepedia: van", len(filas))
        if len(rs) < 500: break
        off += 500; time.sleep(1.5)
    global MUNDIAL
    try:
        for intento in range(6):
            d = ses.get(API, params={"action": "cargoquery", "format": "json", "limit": 100, "tables": "TournamentRosters",
                                     "fields": "Team", "where": f'OverviewPage LIKE "{ANIO} Season World Championship%"'}, timeout=60).json()
            if "error" not in d: break
            time.sleep(20)
        MUNDIAL = sorted({x["title"]["Team"] for x in d.get("cargoquery", [])})
        if not MUNDIAL and os.path.exists("data/lol.js"):   # si falla la consulta, mantener la lista anterior
            v = open("data/lol.js", encoding="utf-8").read()
            MUNDIAL = json.loads(v[v.index("{"):v.rstrip().rstrip(";").rindex("}") + 1]).get("mundial", [])
        print("Equipos del Mundial:", len(MUNDIAL))
    except Exception as e:
        print("No pude leer los equipos del Mundial:", e)
    return filas


def num(x):
    try:
        return int(float(x))
    except Exception:
        return None


def main():
    archivo = "oe.csv"
    try:
        bajar(archivo)
        fuente = "Oracle's Elixir"
    except BaseException as e:
        print("Oracle's Elixir no disponible:", str(e)[:200])
        fuente = "Leaguepedia"
    juegos = collections.defaultdict(dict)   # gameid -> {'equipos': {side: fila}, 'jug': [filas]}
    with (open(archivo, newline="", encoding="utf-8") if fuente != "Leaguepedia" else open(os.devnull)) as f:
        for r in (csv.DictReader(f) if fuente != "Leaguepedia" else []):
            if r.get("league") not in LIGAS:
                continue
            g = juegos[r["gameid"]]
            if r["position"] == "team":
                g.setdefault("eq", {})[r["side"]] = r
            elif r["position"] in ROL:
                g.setdefault("jug", []).append(r)

    filas, jug = [], {}
    for gid, g in juegos.items():
        eq = g.get("eq", {})
        if len(eq) != 2 or not g.get("jug"):
            continue
        tk = {s: num(e["kills"]) for s, e in eq.items()}
        if None in tk.values():
            continue
        total = sum(tk.values())
        nombre = {s: e["teamname"] for s, e in eq.items()}
        mins = round((num(eq["Blue"]["gamelength"]) or 0) / 60, 1) if "Blue" in eq else 0
        for r in g["jug"]:
            k, d, a = num(r["kills"]), num(r["deaths"]), num(r["assists"])
            if None in (k, d, a) or not r["playername"]:
                continue
            otro = "Red" if r["side"] == "Blue" else "Blue"
            filas.append([r["playername"], r["teamname"], r["date"][:10], r["league"], nombre.get(otro, ""),
                          r["champion"], num(r["result"]), k, d, a, tk.get(r["side"]), total, mins, gid,
                          num(r.get("game")) or 1, r.get("patch", ""), ROL[r["position"]],
                          num(eq[r["side"]].get("towers")), num(eq[otro].get("towers")), num(eq[r["side"]].get("dragons")),
                          num(eq[otro].get("dragons")), num(eq[r["side"]].get("barons")), num(eq[otro].get("barons"))])
    if fuente == "Leaguepedia":
        filas = leaguepedia()
    filas.sort(key=lambda x: (x[2], x[13]))
    for x in filas:   # el ultimo equipo y rol en el que jugo cada uno
        jug[x[0]] = {"t": x[1], "l": x[3]}
        jug[x[0]]["p"] = x[16]

    cols = ["jug", "equipo", "fecha", "liga", "rival", "campeon", "gano", "k", "d", "a",
            "kills_equipo", "kills_mapa", "min", "gid", "mapa", "parche", "rol",
            "torres_eq", "torres_riv", "dragones_eq", "dragones_riv", "barones_eq", "barones_riv"]
    out = {"generado": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-3))).strftime("%Y-%m-%d %H:%M"),
           "anio": ANIO, "fuente": fuente, "cols": cols, "mundial": MUNDIAL, "jugadores": jug, "g": filas}
    os.makedirs("data", exist_ok=True)
    with open("data/lol.js", "w", encoding="utf-8") as f:
        f.write("window.LOL = " + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n")
    if os.path.exists(archivo): os.remove(archivo)
    print(f"{len(filas)} filas, {len(jug)} jugadores, ligas: {sorted({x[3] for x in filas})}")


if __name__ == "__main__":
    main()
