# Baja los datos de partidas profesionales de LoL (Oracle's Elixir) y arma data/lol.js
# Fuente: https://oracleselixir.com/tools/downloads (se actualiza una vez por dia)
import csv, json, os, sys, datetime, collections

ANIO = os.environ.get("LOL_ANIO", "2026")
ID_ARCHIVO = {"2026": "1hnpbrUpBMS1TZI7IovfpKeZfWJH1Aptm", "2025": "1v6LRphp2kYciU4SXp0PCjEMuev1bDejc"}
CARPETA = "https://drive.google.com/drive/folders/1gLSw0RLjBbtaNy0dgnGQDAZOHIgCe-HH"
LIGAS = {"LCK", "LPL", "LEC", "LCS", "LTA", "LTA N", "LTA S", "CBLOL", "LCP", "PCS", "VCS", "LJL",
         "WLDs", "MSI", "FST", "EWC"}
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


def num(x):
    try:
        return int(float(x))
    except Exception:
        return None


def main():
    archivo = "oe.csv"
    bajar(archivo)
    juegos = collections.defaultdict(dict)   # gameid -> {'equipos': {side: fila}, 'jug': [filas]}
    with open(archivo, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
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
                          num(r.get("game")) or 1, r.get("patch", "")])
    filas.sort(key=lambda x: (x[2], x[13]))
    for x in filas:   # el ultimo equipo y rol en el que jugo cada uno
        jug[x[0]] = {"t": x[1], "l": x[3]}
    for gid, g in juegos.items():
        for r in g.get("jug", []):
            if r["playername"] in jug:
                jug[r["playername"]]["p"] = ROL[r["position"]]

    cols = ["jug", "equipo", "fecha", "liga", "rival", "campeon", "gano", "k", "d", "a",
            "kills_equipo", "kills_mapa", "min", "gid", "mapa", "parche"]
    out = {"generado": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-3))).strftime("%Y-%m-%d %H:%M"),
           "anio": ANIO, "fuente": "Oracle's Elixir", "cols": cols, "jugadores": jug, "g": filas}
    os.makedirs("data", exist_ok=True)
    with open("data/lol.js", "w", encoding="utf-8") as f:
        f.write("window.LOL = " + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n")
    os.remove(archivo)
    print(f"{len(filas)} filas, {len(jug)} jugadores, ligas: {sorted({x[3] for x in filas})}")


if __name__ == "__main__":
    main()
