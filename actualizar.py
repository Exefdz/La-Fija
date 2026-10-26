# -*- coding: utf-8 -*-
"""
NBA Props Local - actualizador de datos
Baja los game logs de todos los jugadores desde stats.nba.com (librería nba_api)
y genera data/datos.js, que lee el dashboard (index.html).

Uso:  python actualizar.py            -> actualiza la temporada actual
      python actualizar.py --todo     -> vuelve a bajar también las temporadas anteriores
"""
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

# ---------------- CONFIGURACIÓN ----------------
TEMPORADAS_ANTERIORES = 1      # cuántas temporadas pasadas guardar (1 = la anterior)
PAUSA_ENTRE_CONSULTAS = 1.5    # segundos, para que la NBA no nos bloquee
DIAS_CALENDARIO = 21           # cuántos días hacia adelante del calendario guardar
# -----------------------------------------------

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
CACHE = os.path.join(DATA, "cache")
os.makedirs(CACHE, exist_ok=True)

EN_LA_NUBE = bool(os.environ.get("CI"))   # True cuando corre solo en GitHub
AR = timezone(timedelta(hours=-3))


def pausa(msg="Enter para salir..."):
    if not EN_LA_NUBE:
        try:
            input(msg)
        except EOFError:
            pass


def ahora():
    return datetime.now(AR).replace(tzinfo=None)


def cargar_previos():
    """Lee el datos.js anterior para no perder nada si la NBA no responde."""
    ruta = os.path.join(DATA, "datos.js")
    if not os.path.exists(ruta):
        return None
    try:
        with open(ruta, encoding="utf-8") as fh:
            txt = fh.read().strip()
        return json.loads(txt[txt.index("=") + 1:].rstrip(";"))
    except Exception:  # noqa
        return None


PREVIOS = None

try:
    from nba_api.stats.endpoints import leaguegamelog, playerindex, leaguedashptstats
except ImportError:
    print("\n  Falta la librería nba_api. Corré primero 'instalar.bat' (o: pip install nba_api)\n")
    pausa()
    sys.exit(1)

import requests

TIPOS = {  # nombre en la API -> código corto
    "Pre Season": "PRE",
    "Regular Season": "REG",
    "PlayIn": "PI",
    "Playoffs": "PO",
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nba.com/",
    "Origin": "https://www.nba.com",
}


def temporada_de(fecha):
    """La temporada NBA arranca en octubre: 2026-27 va de oct 2026 a jun 2027."""
    y = fecha.year if fecha.month >= 8 else fecha.year - 1
    return f"{y}-{str(y + 1)[-2:]}"


def temporada_menos(temp, n):
    y = int(temp[:4]) - n
    return f"{y}-{str(y + 1)[-2:]}"


def con_reintentos(func, desc, intentos=None):
    intentos = intentos or (1 if EN_LA_NUBE else 4)
    for i in range(1, intentos + 1):
        try:
            return func()
        except Exception as e:  # noqa
            espera = 5 * i
            print(f"    ! {desc}: falló el intento {i} ({type(e).__name__}). Reintento en {espera}s...")
            time.sleep(espera)
    print(f"    x {desc}: no se pudo bajar, sigo con lo demás.")
    return None


def bajar_logs(temporada, tipo_api):
    def _f():
        r = leaguegamelog.LeagueGameLog(
            season=temporada,
            season_type_all_star=tipo_api,
            player_or_team_abbreviation="P",
            timeout=20 if EN_LA_NUBE else 60,
        )
        return r.get_normalized_dict()["LeagueGameLog"]
    filas = con_reintentos(_f, f"{temporada} {tipo_api}")
    time.sleep(PAUSA_ENTRE_CONSULTAS)
    return filas  # None = no se pudo bajar


def num(v):
    try:
        if v is None or v == "":
            return 0
        f = float(v)
        return int(f) if f.is_integer() else round(f, 1)
    except (TypeError, ValueError):
        if isinstance(v, str) and ":" in v:  # "32:15" -> 32.3
            m, s = v.split(":")[:2]
            return round(int(m) + int(s) / 60, 1)
        return 0


def convertir(filas, temporada, codigo):
    """Pasa cada fila de la API a una lista compacta."""
    out = []
    for f in filas:
        matchup = f.get("MATCHUP", "") or ""
        if " vs. " in matchup:
            local, rival = 1, matchup.split(" vs. ")[1].strip()
        elif " @ " in matchup:
            local, rival = 0, matchup.split(" @ ")[1].strip()
        else:
            local, rival = 0, ""
        out.append([
            f["PLAYER_ID"], f.get("TEAM_ABBREVIATION", ""), str(f.get("GAME_ID", "")),
            str(f.get("GAME_DATE", ""))[:10], rival, local, f.get("WL") or "",
            temporada, codigo,
            num(f.get("MIN")), num(f.get("PTS")), num(f.get("REB")), num(f.get("AST")),
            num(f.get("FG3M")), num(f.get("FG3A")), num(f.get("FGM")), num(f.get("FGA")),
            num(f.get("FTM")), num(f.get("FTA")), num(f.get("OREB")), num(f.get("DREB")),
            num(f.get("STL")), num(f.get("BLK")), num(f.get("TOV")), num(f.get("PF")),
            num(f.get("PLUS_MINUS")),
        ])
    return out


COLUMNAS = ["pid", "team", "gid", "date", "opp", "home", "wl", "season", "type",
            "min", "pts", "reb", "ast", "fg3m", "fg3a", "fgm", "fga", "ftm", "fta",
            "oreb", "dreb", "stl", "blk", "tov", "pf", "pm"]


def previos_de(temporada, codigo=None):
    if not PREVIOS:
        return []
    c = PREVIOS["cols"]
    return [r for r in PREVIOS.get("logs", [])
            if r[c.index("season")] == temporada and (codigo is None or r[c.index("type")] == codigo)]


def temporada_completa(temporada, tipos, usar_cache, nombres, equipos):
    archivo = os.path.join(CACHE, f"{temporada}.json")
    if usar_cache and not os.path.exists(archivo) and previos_de(temporada):
        filas = previos_de(temporada)
        print(f"  {temporada}: desde los datos anteriores ({len(filas)} filas)")
        return filas
    if usar_cache and os.path.exists(archivo):
        with open(archivo, encoding="utf-8") as fh:
            c = json.load(fh)
        nombres.update({int(k): v for k, v in c["nombres"].items()})
        equipos.update(c.get("equipos", {}))
        print(f"  {temporada}: desde la cache ({len(c['logs'])} filas)")
        return c["logs"]
    logs = []
    nom, eq = {}, {}
    for tipo_api in tipos:
        print(f"  Bajando {temporada} - {tipo_api}...")
        filas = bajar_logs(temporada, tipo_api)
        if filas is None:
            viejas = previos_de(temporada, TIPOS[tipo_api])
            logs += viejas
            print(f"    la NBA no respondió: mantengo los {len(viejas)} registros anteriores")
            continue
        for f in filas:
            nom[int(f["PLAYER_ID"])] = f.get("PLAYER_NAME", "")
            if f.get("TEAM_ABBREVIATION"):
                eq[f["TEAM_ABBREVIATION"]] = {"id": f.get("TEAM_ID"), "name": f.get("TEAM_NAME", "")}
        logs += convertir(filas, temporada, TIPOS[tipo_api])
        print(f"    {len(filas)} filas")
    nombres.update(nom)
    equipos.update(eq)
    return logs, nom, eq, archivo


def bajar_indice_jugadores(temporada):
    def _f():
        r = playerindex.PlayerIndex(season=temporada, timeout=20 if EN_LA_NUBE else 60)
        return r.get_normalized_dict()["PlayerIndex"]
    filas = con_reintentos(_f, f"índice de jugadores {temporada}")
    time.sleep(PAUSA_ENTRE_CONSULTAS)
    return filas or []


ESPN_A_NBA = {"GS": "GSW", "NY": "NYK", "SA": "SAS", "NO": "NOP", "UTAH": "UTA", "WSH": "WAS"}


def calendario_nba():
    """Fuente 1: archivo oficial de la NBA (a veces lo bloquean)."""
    for url in ("https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json",
                "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json"):
        try:
            r = requests.get(url, headers={"User-Agent": HEADERS["User-Agent"]}, timeout=30)
            if r.status_code != 200:
                continue
            js = r.json()
        except Exception:  # noqa
            continue
        hoy = datetime.now(timezone.utc) - timedelta(hours=12)
        hasta = hoy + timedelta(days=DIAS_CALENDARIO)
        partidos = []
        for d in js.get("leagueSchedule", {}).get("gameDates", []):
            for g in d.get("games", []):
                utc = g.get("gameDateTimeUTC") or g.get("gameDateUTC")
                try:
                    t = datetime.fromisoformat(utc.replace("Z", "+00:00"))
                except (ValueError, AttributeError):
                    continue
                if not (hoy <= t <= hasta):
                    continue
                h, a = g.get("homeTeam", {}), g.get("awayTeam", {})
                if not h.get("teamTricode") or not a.get("teamTricode"):
                    continue
                partidos.append({
                    "utc": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "home": h["teamTricode"], "away": a["teamTricode"],
                    "label": g.get("gameLabel") or "", "status": g.get("gameStatus", 1),
                })
        if partidos:
            return partidos
    return []


def calendario_espn(validos):
    """Fuente 2: marcador público de ESPN, día por día."""
    partidos = []
    hoy = datetime.now()
    for i in range(DIAS_CALENDARIO):
        dia = (hoy + timedelta(days=i)).strftime("%Y%m%d")
        url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={dia}"
        try:
            r = requests.get(url, headers={"User-Agent": HEADERS["User-Agent"]}, timeout=30)
            r.raise_for_status()
            eventos = r.json().get("events", [])
        except Exception as e:  # noqa
            print(f"    ! ESPN {dia}: {type(e).__name__}")
            continue
        for ev in eventos:
            try:
                comp = ev["competitions"][0]
                equipos = {c["homeAway"]: c["team"]["abbreviation"] for c in comp["competitors"]}
                home = ESPN_A_NBA.get(equipos["home"], equipos["home"])
                away = ESPN_A_NBA.get(equipos["away"], equipos["away"])
                t = datetime.fromisoformat(ev["date"].replace("Z", "+00:00"))
            except (KeyError, IndexError, ValueError):
                continue
            if validos and (home not in validos or away not in validos):
                continue  # rivales que no son de la NBA (equipos internacionales)
            if t < datetime.now(timezone.utc) - timedelta(hours=12):
                continue
            estado = ev.get("status", {}).get("type", {}).get("state", "pre")
            partidos.append({
                "utc": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "home": home, "away": away,
                "label": "Preseason" if ev.get("season", {}).get("type") == 1 else "",
                "status": 3 if estado == "post" else 2 if estado == "in" else 1,
            })
        time.sleep(0.3)
    return partidos


def bajar_calendario(validos):
    partidos = calendario_nba()
    if partidos:
        print("    calendario desde NBA.com")
    else:
        print("    NBA.com no lo dio, uso ESPN...")
        partidos = calendario_espn(validos)
    vistos, unicos = set(), []
    for p in sorted(partidos, key=lambda p: p["utc"]):
        k = (p["utc"][:10], p["home"], p["away"])
        if k not in vistos:
            vistos.add(k)
            unicos.append(p)
    return unicos


import re
import unicodedata


def clave_nombre(n):
    n = unicodedata.normalize("NFD", n or "").encode("ascii", "ignore").decode().lower()
    n = re.sub(r"[.'\-]", " ", n)
    n = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", " ", n)
    return " ".join(n.split())


def bajar_lesiones(jugadores):
    """Reporte de lesionados de ESPN, cruzado por nombre con nuestros jugadores."""
    url = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
    try:
        r = requests.get(url, headers={"User-Agent": HEADERS["User-Agent"]}, timeout=30)
        r.raise_for_status()
        js = r.json()
    except Exception as e:  # noqa
        print(f"    ! lesionados: no se pudo bajar ({type(e).__name__}), sigo sin ellos")
        return {}
    por_nombre = {}
    for pid, j in jugadores.items():
        por_nombre.setdefault(clave_nombre(j["n"]), []).append(pid)
    encontrados = []

    def recorrer(x):
        if isinstance(x, dict):
            if "athlete" in x and "status" in x and isinstance(x["athlete"], dict):
                encontrados.append(x)
            for v in x.values():
                recorrer(v)
        elif isinstance(x, list):
            for v in x:
                recorrer(v)
    recorrer(js)

    salida, sin_match = {}, 0
    for it in encontrados:
        a = it["athlete"]
        nombre = a.get("displayName") or a.get("fullName") or ""
        pids = por_nombre.get(clave_nombre(nombre), [])
        if len(pids) > 1:
            eq = ((a.get("team") or {}).get("abbreviation") or "")
            pids = [p for p in pids if jugadores[p]["t"] == eq] or pids[:1]
        if not pids:
            sin_match += 1
            continue
        estado = it.get("status")
        if isinstance(estado, dict):
            estado = estado.get("name") or estado.get("description") or ""
        det = it.get("details") or {}
        salida[pids[0]] = {
            "s": str(estado or ""),
            "c": it.get("shortComment") or it.get("longComment") or "",
            "d": str(it.get("date") or "")[:10],
            "r": str(det.get("returnDate") or "")[:10],
            "tipo": (det.get("type") or (it.get("type") or {}).get("description") or "") if isinstance(it.get("type") or {}, dict) else "",
        }
    print(f"    {len(salida)} jugadores en el reporte" + (f" ({sin_match} sin identificar)" if sin_match else ""))
    return salida


def nkey(n):
    n = unicodedata.normalize("NFD", n or "").encode("ascii", "ignore").decode().lower()
    n = re.sub(r"[.'\-]", " ", n)
    n = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", " ", n)
    return " ".join(n.split())


def completar_con_espn(logs, actual, nombres):
    """Agrega los partidos que todavía no están, sacados de los box scores de ESPN."""
    c_season, c_date, c_team = COLUMNAS.index("season"), COLUMNAS.index("date"), COLUMNAS.index("team")
    # Se compara partido por partido (fecha + equipo), no por fecha: la NBA a veces
    # publica solo algunos partidos de un día y el resto se perdía.
    ya_estan = {(r[c_date], r[c_team]) for r in logs if r[c_season] == actual}
    hoy = ahora()
    d0 = max(hoy - timedelta(days=14), datetime.strptime(f"{actual[:4]}-10-01", "%Y-%m-%d"))
    por_nombre = {}
    for pid, n in nombres.items():
        por_nombre.setdefault(nkey(n), pid)
    for pid, j in ((PREVIOS or {}).get("jugadores") or {}).items():
        por_nombre.setdefault(nkey(j.get("n")), int(pid))
    tipo_map = {1: "PRE", 2: "REG", 3: "PO", 5: "PI"}
    ua = {"User-Agent": HEADERS["User-Agent"]}
    extra, nuevos = [], {}
    dia = d0
    while dia.date() <= hoy.date():
        fecha = dia.strftime("%Y-%m-%d")
        try:
            sb = requests.get("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard",
                              params={"dates": dia.strftime("%Y%m%d")}, headers=ua, timeout=30).json()
        except Exception:  # noqa
            dia += timedelta(days=1)
            continue
        for ev in sb.get("events", []):
            try:
                if not ev["status"]["type"].get("completed"):
                    continue
                comp = ev["competitions"][0]
                cs = {c["homeAway"]: c for c in comp["competitors"]}
                ab = {k: ESPN_A_NBA.get(v["team"]["abbreviation"], v["team"]["abbreviation"]) for k, v in cs.items()}
                if all((fecha, e) in ya_estan for e in ab.values()):
                    continue
                codigo = tipo_map.get((ev.get("season") or {}).get("type"), "REG")
                summ = requests.get("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary",
                                    params={"event": ev["id"]}, headers=ua, timeout=30).json()
            except Exception:  # noqa
                continue
            for tp in (summ.get("boxscore") or {}).get("players", []):
                eq = ESPN_A_NBA.get(tp["team"]["abbreviation"], tp["team"]["abbreviation"])
                if eq not in ab.values():
                    continue
                local = 1 if eq == ab.get("home") else 0
                rival = ab.get("away") if local else ab.get("home")
                ganador = cs["home" if local else "away"].get("winner")
                for st in tp.get("statistics", [])[:1]:
                    labels = [str(x).upper() for x in (st.get("labels") or st.get("names") or [])]
                    for a in st.get("athletes", []):
                        if a.get("didNotPlay") or not a.get("stats"):
                            continue
                        v = dict(zip(labels, a["stats"]))

                        def n1(k):
                            try:
                                return int(float(str(v.get(k, "0")).replace("+", "") or 0))
                            except ValueError:
                                return 0

                        def par(k):
                            x = str(v.get(k, "0-0")).split("-")
                            try:
                                return int(x[0]), int(x[1])
                            except (ValueError, IndexError):
                                return 0, 0
                        mins = n1("MIN")
                        if mins <= 0:
                            continue
                        fgm, fga = par("FG")
                        f3m, f3a = par("3PT")
                        ftm, fta = par("FT")
                        nombre = (a.get("athlete") or {}).get("displayName", "")
                        pid = por_nombre.get(nkey(nombre))
                        if not pid:
                            pid = 900000000 + int((a.get("athlete") or {}).get("id", 0) or 0)
                            nuevos[pid] = nombre
                        extra.append([pid, eq, "E" + str(ev["id"]), fecha, rival, local,
                                      "W" if ganador else "L", actual, codigo, mins, n1("PTS"), n1("REB"),
                                      n1("AST"), f3m, f3a, fgm, fga, ftm, fta, n1("OREB"), n1("DREB"),
                                      n1("STL"), n1("BLK"), n1("TO"), n1("PF"), n1("+/-")])
            time.sleep(0.3)
        dia += timedelta(days=1)
    nombres.update(nuevos)
    return extra


def bajar_tracking(actual, logs):
    """Asistencias potenciales y chances de rebote por partido (solo temporada actual).
    Se guarda por fecha: {"YYYY-MM-DD": {pid: [ast_potenciales, chances_rebote]}}.
    Solo baja las fechas que faltan y vuelve a bajar las 2 últimas."""
    trk = dict((PREVIOS or {}).get("trk", {}))
    fechas = sorted({r[3] for r in logs if r[7] == actual and r[8] == "REG"})
    faltan = [f for f in fechas if f not in trk] + fechas[-2:]
    faltan = sorted(set(faltan))[-(15 if EN_LA_NUBE else 40):]

    def una(fecha, medida):
        mdy = f"{fecha[5:7]}/{fecha[8:10]}/{fecha[:4]}"
        def _f():
            r = leaguedashptstats.LeagueDashPtStats(
                pt_measure_type=medida, player_or_team="Player", per_mode_simple="Totals",
                season=actual, season_type_all_star="Regular Season",
                date_from_nullable=mdy, date_to_nullable=mdy,
                timeout=20 if EN_LA_NUBE else 60)
            d = r.get_normalized_dict()
            return d[list(d)[0]]
        filas = con_reintentos(_f, f"tracking {medida} {fecha}")
        time.sleep(PAUSA_ENTRE_CONSULTAS)
        return filas

    def campo(fila, nombre, parecido):
        if nombre in fila:
            return fila[nombre]
        for k, v in fila.items():
            if parecido in k:
                return v
        return None

    for fecha in faltan:
        pas = una(fecha, "Passing")
        reb = una(fecha, "Rebounding")
        if pas is None and reb is None:
            print("    la NBA no respondió el tracking, sigo la próxima vez")
            break
        dia = {}
        for f in pas or []:
            v = campo(f, "POTENTIAL_AST", "POTENTIAL")
            if f.get("PLAYER_ID") and v is not None:
                dia.setdefault(str(f["PLAYER_ID"]), [None, None])[0] = int(round(num(v) or 0))
        for f in reb or []:
            v = campo(f, "REB_CHANCES", "REB_CHANCE")
            if f.get("PLAYER_ID") and v is not None:
                dia.setdefault(str(f["PLAYER_ID"]), [None, None])[1] = int(round(num(v) or 0))
        if dia:
            trk[fecha] = dia
            print(f"    tracking {fecha}: {len(dia)} jugadores")
    return {f: v for f, v in trk.items() if f in set(fechas)}


def main():
    global PREVIOS
    PREVIOS = cargar_previos()
    todo = "--todo" in sys.argv
    t0 = time.time()
    actual = temporada_de(ahora())
    anteriores = [temporada_menos(actual, i) for i in range(1, TEMPORADAS_ANTERIORES + 1)]
    print(f"\n=== NBA Props Local | temporada actual {actual} ===\n")

    nombres, equipos, logs = {}, {}, []

    # Temporadas anteriores (se guardan en cache, se bajan una sola vez)
    for temp in anteriores:
        res = temporada_completa(temp, ["Regular Season", "PlayIn", "Playoffs"],
                                 not todo, nombres, equipos)
        if isinstance(res, tuple):
            l, nom, eq, archivo = res
            if l:
                with open(archivo, "w", encoding="utf-8") as fh:
                    json.dump({"logs": l, "nombres": nom, "equipos": eq}, fh)
            logs += l
        else:
            logs += res

    # Temporada actual (siempre se vuelve a bajar: así queda partido a partido)
    mes = ahora().month
    tipos = []
    if mes in (9, 10):
        tipos.append("Pre Season")
    if mes >= 10 or mes <= 6:
        tipos.append("Regular Season")
    if mes in (4, 5, 6):
        tipos += ["PlayIn", "Playoffs"]
    l, *_ = temporada_completa(actual, tipos, False, nombres, equipos)
    logs += l
    print("  Completando con box scores de ESPN...")
    extra = completar_con_espn(logs, actual, nombres)
    if extra:
        print(f"    {len(extra)} registros nuevos desde ESPN")
    logs += extra

    if not logs:
        print("\n  No se pudo bajar nada. Revisá tu conexión a internet y probá de nuevo en unos minutos.")
        pausa()
        sys.exit(1)

    if PREVIOS:
        for k, v in PREVIOS.get("equipos", {}).items():
            equipos.setdefault(k, v)

    # Posición y equipo actual de cada jugador
    print("  Bajando posiciones y planteles...")
    indice = bajar_indice_jugadores(actual) or bajar_indice_jugadores(anteriores[0] if anteriores else actual)
    info = {}
    for f in indice:
        pid = int(f.get("PERSON_ID") or 0)
        if not pid:
            continue
        info[pid] = {
            "pos": f.get("POSITION") or "",
            "team": f.get("TEAM_ABBREVIATION") or "",
            "num": f.get("JERSEY_NUMBER") or "",
            "h": f.get("HEIGHT") or "",
            "nombre": f"{f.get('PLAYER_FIRST_NAME', '')} {f.get('PLAYER_LAST_NAME', '')}".strip(),
        }
        if f.get("TEAM_ABBREVIATION") and f.get("TEAM_ID"):
            equipos.setdefault(f["TEAM_ABBREVIATION"],
                               {"id": f["TEAM_ID"], "name": f.get("TEAM_NAME", "")})

    # Equipo actual = el del último partido jugado; si no, el del índice
    ultimo = {}
    for r in logs:
        pid, fecha = r[0], r[3]
        if pid not in ultimo or fecha > ultimo[pid][0]:
            ultimo[pid] = (fecha, r[1])
    viejos = {int(k): v for k, v in (PREVIOS or {}).get("jugadores", {}).items()}
    jugadores = {}
    for pid in set(r[0] for r in logs):
        i = info.get(pid) or ({"pos": viejos[pid].get("p", ""), "num": viejos[pid].get("j", ""),
                               "h": viejos[pid].get("h", ""), "nombre": viejos[pid].get("n", "")}
                              if pid in viejos else {})
        equipo = ultimo[pid][1]
        if i.get("team") and ultimo[pid][0] < f"{actual[:4]}-09-01":
            equipo = i["team"]  # cambió de equipo en el receso y todavía no jugó
        jugadores[pid] = {
            "n": nombres.get(pid) or i.get("nombre") or str(pid),
            "t": equipo, "p": i.get("pos", ""), "j": i.get("num", ""), "h": i.get("h", ""),
        }

    print("  Bajando calendario...")
    calendario = bajar_calendario(set(k for k in equipos if len(k) == 3))

    if not calendario and PREVIOS:
        limite = (datetime.now(timezone.utc) - timedelta(hours=12)).strftime("%Y-%m-%dT%H:%M:%SZ")
        calendario = [g for g in PREVIOS.get("calendario", []) if g.get("utc", "") >= limite]
        print(f"    mantengo el calendario anterior ({len(calendario)} partidos)")

    print("  Bajando lesionados...")
    lesiones = bajar_lesiones(jugadores)
    if not lesiones and PREVIOS and PREVIOS.get("lesiones"):
        lesiones = PREVIOS["lesiones"]
        print("    mantengo el reporte de lesionados anterior")

    print("  Bajando asistencias potenciales y chances de rebote...")
    try:
        trk = bajar_tracking(actual, logs)
    except Exception as e:  # noqa
        print(f"    x tracking: {e}")
        trk = (PREVIOS or {}).get("trk", {})

    datos = {
        "trk": trk,
        "lesiones": lesiones,
        "generado": ahora().strftime("%Y-%m-%d %H:%M"),
        "temporada": actual,
        "anteriores": anteriores,
        "cols": COLUMNAS,
        "equipos": equipos,
        "jugadores": jugadores,
        "logs": logs,
        "calendario": calendario,
    }
    destino = os.path.join(DATA, "datos.js")
    with open(destino, "w", encoding="utf-8") as fh:
        fh.write("window.NBA = ")
        json.dump(datos, fh, separators=(",", ":"), ensure_ascii=False)
        fh.write(";\n")

    pre = sum(1 for r in logs if r[7] == actual and r[8] == "PRE")
    reg = sum(1 for r in logs if r[7] == actual and r[8] == "REG")
    print(f"\n  Listo en {time.time() - t0:.0f}s: {len(jugadores)} jugadores, {len(logs)} partidos-jugador")
    print(f"  Temporada {actual}: {pre} de pretemporada, {reg} de temporada regular")
    print(f"  Próximos partidos en calendario: {len(calendario)}\n")


if __name__ == "__main__":
    main()
