# -*- coding: utf-8 -*-
"""
NBA Props Local - cuotas de props desde OddsPapi (oddspapi.io)
Genera data/cuotas.js, que usa la pestaña Comparador del dashboard.

Uso: python actualizar_cuotas.py
La clave y las casas se configuran en config_cuotas.txt
"""
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

EN_LA_NUBE = bool(os.environ.get("CI"))   # True cuando corre solo en GitHub


def pausa(msg="Enter para salir..."):
    if not EN_LA_NUBE:
        try:
            input(msg)
        except EOFError:
            pass


try:
    import requests
except ImportError:
    print("\n  Falta 'requests'. Corré instalar.bat\n")
    pausa()
    sys.exit(1)

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
CACHE = os.path.join(DATA, "nube" if EN_LA_NUBE else "cache")
DEBUG = "/tmp/cuotas_debug" if EN_LA_NUBE else os.path.join(DATA, "cuotas_debug")
for d in (DATA, CACHE, DEBUG):
    os.makedirs(d, exist_ok=True)

API = {"v4": "https://api.oddspapi.io/v4", "v5": "https://v5.oddspapi.io/en"}
RUTAS = {"v4": {"odds": "odds"}, "v5": {"odds": "fixtures/odds"}}
MODO = None                  # se detecta solo: v4 (claves gratis) o v5
HORAS_ADELANTE = max(30, int(os.environ.get("HORAS_AUTO", "16")) + 2)   # partidos que se buscan
LIMITE_MENSUAL = int(os.environ.get("LIMITE_MENSUAL", "250"))   # plan gratis (aprox.)
MAX_PARTIDOS = int(os.environ.get("MAX_PARTIDOS", "7"))          # por corrida automática
HORAS_AUTO = int(os.environ.get("HORAS_AUTO", "16"))             # partidos que empiezan en las próximas N horas
consultas = 0


def leer_config():
    ruta = os.path.join(BASE, "config_cuotas.txt")
    cfg = {"CLAVE": "", "CASAS": "stake.com,bet365.com,pinnacle", "PRINCIPALES": "stake.com,bet365.com",
           "PARTIDOS": "preguntar", "PRETEMPORADA": "no"}
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as fh:
            for linea in fh:
                if "=" in linea and not linea.strip().startswith("#"):
                    k, v = linea.split("=", 1)
                    cfg[k.strip().upper()] = v.strip()
    for k in ("CASAS", "PRINCIPALES", "PRETEMPORADA"):
        if os.environ.get(k):
            cfg[k] = os.environ[k]
    if os.environ.get("ODDSPAPI_KEY"):
        cfg["CLAVE"] = os.environ["ODDSPAPI_KEY"]
    if EN_LA_NUBE:
        cfg["PARTIDOS"] = "auto"
    if not cfg["CLAVE"] or "PEGAR" in cfg["CLAVE"].upper():
        print("\n  Falta tu clave de OddsPapi en config_cuotas.txt (línea CLAVE=...)\n")
        pausa()
        sys.exit(1)
    cfg["CASAS"] = [c.strip().lower() for c in re.split(r"[,\s]+", cfg["CASAS"]) if c.strip()]
    cfg["PRINCIPALES"] = [c.strip().lower() for c in re.split(r"[,\s]+", cfg["PRINCIPALES"]) if c.strip()]
    cfg["PARTIDOS"] = cfg["PARTIDOS"].strip().lower()
    return cfg


def contador(sumar=0):
    ruta = os.path.join(CACHE, "oddspapi_uso.json")
    mes = datetime.now().strftime("%Y-%m")
    uso = {}
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as fh:
            uso = json.load(fh)
    uso[mes] = uso.get(mes, 0) + sumar
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(uso, fh)
    return uso[mes]


def _pedir(modo, ruta, clave, params):
    p = dict(params or {})
    headers = {"Accept": "application/json"}
    if modo == "v4":
        p["apiKey"] = clave
    else:
        headers["X-API-Key"] = clave
    url = f"{API[modo]}/{RUTAS[modo].get(ruta, ruta)}"
    return requests.get(url, params=p, headers=headers, timeout=40)


def get(ruta, clave, params=None, guardar=None):
    global consultas, MODO
    for intento in range(3):
        modos = [MODO] if MODO else ["v4", "v5"]
        r = None
        for modo in modos:
            consultas += 1
            try:
                r = _pedir(modo, ruta, clave, params)
            except Exception as e:  # noqa
                print(f"    ! {ruta}: sin conexión ({type(e).__name__})")
                r = None
                continue
            if r.status_code in (401, 403, 404) and not MODO and modo == "v4":
                continue  # pruebo con la otra versión
            if r.status_code == 200 and not MODO:
                MODO = modo
                print(f"    (conectado a la API {modo})")
            break
        if r is None:
            time.sleep(3)
            continue
        if r.status_code == 429:
            espera = int(r.headers.get("Retry-After", "5") or 5)
            print(f"    ! límite de velocidad, espero {espera}s")
            time.sleep(min(espera, 60))
            continue
        if r.status_code != 200:
            print(f"    ! {ruta}: error {r.status_code}: {r.text[:200]}")
            with open(os.path.join(DEBUG, "errores.txt"), "a", encoding="utf-8") as fh:
                fh.write(f"{datetime.now():%Y-%m-%d %H:%M} {MODO or '?'} {ruta} {params} -> {r.status_code} {r.text[:500]}\n")
            if r.status_code in (401, 403):
                print("      (la clave no fue aceptada: revisá en tu cuenta de OddsPapi que sea la API key)")
            return None
        js = r.json()
        if guardar:
            with open(os.path.join(DEBUG, guardar), "w", encoding="utf-8") as fh:
                json.dump(js, fh, ensure_ascii=False)
        return js
    return None


def recorrer_cuotas(od):
    """Devuelve (casa, outcomeId, playerId, entrada) sirva la respuesta v4 (anidada) o v5 (plana)."""
    if isinstance(od.get("bookmakerOdds"), dict):
        for casa, bk in od["bookmakerOdds"].items():
            for mid, m in ((bk or {}).get("markets") or {}).items():
                for oid, o in ((m or {}).get("outcomes") or {}).items():
                    for pid, e in ((o or {}).get("players") or {}).items():
                        if isinstance(e, dict):
                            yield casa, str(oid), e.get("playerId") or pid, e
    for casa, entradas in (od.get("odds") or {}).items():
        if isinstance(entradas, dict):
            for oid_key, e in entradas.items():
                if isinstance(e, dict):
                    yield casa, str(e.get("outcomeId")), e.get("playerId") or 0, e


def a_epoch(v):
    if not v:
        return 0
    try:
        return int(float(v))
    except (TypeError, ValueError):
        try:
            return int(datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp())
        except ValueError:
            return 0


def lista(js):
    """Las respuestas pueden venir como lista o como {data: [...]}"""
    if isinstance(js, list):
        return js
    if isinstance(js, dict):
        for k in ("data", "items", "results", "fixtures", "markets", "players", "tournaments"):
            if isinstance(js.get(k), list):
                return js[k]
        return [js]
    return []


def mercado_nba(nombre):
    """Traduce el nombre del mercado de OddsPapi a nuestras estadísticas."""
    n = (nombre or "").lower()
    if re.search(r"quarter|half|1st|2nd|3rd|4th|first|double|triple|milestone|race|most|alternative|alt ", n):
        return None
    p, r, a = "point" in n, "rebound" in n, "assist" in n
    if p and r and a:
        return "pra"
    if p and r:
        return "pr"
    if p and a:
        return "pa"
    if r and a:
        return "ra"
    if "steal" in n and "block" in n:
        return "sb"
    if "three" in n or "3-point" in n or "3 point" in n or "threes" in n:
        return "fg3m"
    if p:
        return "pts"
    if r:
        return "reb"
    if a:
        return "ast"
    if "steal" in n:
        return "stl"
    if "block" in n:
        return "blk"
    if "turnover" in n:
        return "tov"
    return None


def resolver_casas(clave, pedidas, cache):
    """Convierte dominios o nombres (stake.com, betmgm.co.uk) en los códigos internos de OddsPapi."""
    if cache.get("casas_pedidas") == pedidas and cache.get("casas_slugs"):
        return cache["casas_slugs"], cache.get("casas_nombres", {})
    print("  Buscando los códigos de tus casas en OddsPapi...")
    items = lista(get("bookmakers", clave, {}, "casas.json"))
    slugs, nombres = [], {}

    def textos(it):
        return [str(v).lower().strip().replace("https://", "").replace("http://", "").replace("www.", "").rstrip("/")
                for v in it.values() if isinstance(v, (str, int))]
    for p in pedidas:
        q = p.lower().replace("https://", "").replace("http://", "").replace("www.", "").rstrip("/")
        exactos = [it for it in items if q in textos(it)]
        parecidos = [it for it in items if any(t.startswith(q) or t.endswith(q) for t in textos(it))]
        it = (exactos or parecidos or [None])[0]
        if it:
            slug = str(it.get("bookmaker") or it.get("slug") or it.get("bookmakerSlug") or q)
            nombres[slug] = it.get("bookmakerName") or it.get("name") or slug
            print(f"    {p:16s} -> {slug}")
        else:
            slug = q.split(".")[0] if "." in q else q
            print(f"    {p:16s} -> {slug} (no lo encontré en la lista, pruebo igual)")
        if slug not in slugs:
            slugs.append(slug)
    cache["casas_pedidas"], cache["casas_slugs"], cache["casas_nombres"] = pedidas, slugs, nombres
    return slugs, nombres


def main():
    cfg = leer_config()
    clave, casas = cfg["CLAVE"], cfg["CASAS"]
    print(f"\n=== Cuotas NBA (OddsPapi) | tus casas: {', '.join(cfg['PRINCIPALES'])} | referencia: {', '.join(casas)} ===\n")
    print(f"  Consultas usadas este mes antes de empezar: {contador()} de ~{LIMITE_MENSUAL}")

    cache_path = os.path.join(CACHE, "oddspapi.json")
    cache = {}
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as fh:
            cache = json.load(fh)

    global MODO
    MODO = cache.get("modo")

    # 1) ID del torneo NBA (una sola vez)
    if not cache.get("nba"):
        print("  Buscando la NBA en OddsPapi...")
        ts = lista(get("tournaments", clave, {"sportId": 11}, "torneos.json"))
        nba = [t for t in ts if str(t.get("tournamentName", "")).strip().upper() == "NBA"]
        nba = nba or [t for t in ts if "NBA" in str(t.get("tournamentName", "")).upper()
                      and "G" not in str(t.get("tournamentName", "")).upper().replace("NBA", "")]
        if not nba:
            print("  x No encontré la NBA en la lista de torneos (quedó guardada en data/cuotas_debug/torneos.json)")
            contador(consultas)
            pausa()
            return
        cache["nba"] = nba[0]["tournamentId"]
        pre = [t for t in ts if str(t.get("tournamentSlug", "")) == "nba-preseason"
               or str(t.get("tournamentName", "")).strip().upper() == "NBA PRESEASON"]
        cache["torneos"] = [cache["nba"]] + [t["tournamentId"] for t in pre[:1]]
        print(f"    NBA = torneo {cache['nba']} ({nba[0].get('categoryName', '')})")
    if not cache.get("torneos"):
        cache["torneos"] = [cache["nba"]] + ([2382] if str(cache["nba"]) == "132" else [])

    # 2) Mercados de básquet (se renuevan cada 7 días)
    if not cache.get("mercados") or cache.get("mercados_v") != 2 or time.time() - cache.get("mercados_ts", 0) > 7 * 86400:
        print("  Bajando la lista de mercados...")
        ms = lista(get("markets", clave, {"sportId": 11}, "mercados.json"))
        mercados = {}
        for m in ms:
            if not m.get("playerProp"):
                continue
            mk = mercado_nba(m.get("marketName"))
            if not mk:
                continue
            for o in m.get("outcomes", []):
                nom = str(o.get("outcomeName", "")).lower()
                lado = "o" if nom.startswith("over") else "u" if nom.startswith("under") else None
                hito = re.fullmatch(r"(\d+)\+", nom.strip())
                if lado:
                    mercados[str(o["outcomeId"])] = [mk, m.get("handicap"), lado, m.get("marketName", "")]
                elif hito and int(hito.group(1)) > 0:  # "20+" = over 19.5
                    mercados[str(o["outcomeId"])] = [mk, int(hito.group(1)) - 0.5, "o", m.get("marketName", "")]
        cache["mercados"], cache["mercados_ts"], cache["mercados_v"] = mercados, time.time(), 2
        print(f"    {len(mercados)} resultados de props reconocidos")
    cache["modo"] = MODO
    with open(cache_path, "w", encoding="utf-8") as fh:
        json.dump(cache, fh)
    mercados = cache["mercados"]
    principales_pedidas = cfg["PRINCIPALES"]
    todas = principales_pedidas + [c for c in casas if c not in principales_pedidas]
    casas, nombres_casas = resolver_casas(clave, todas, cache)
    principales = casas[:len(principales_pedidas)]
    with open(cache_path, "w", encoding="utf-8") as fh:
        json.dump(cache, fh)

    # 3) Partidos de las próximas horas
    ahora = int(time.time())
    torneos = [str(cache["nba"])]
    if cfg["PRETEMPORADA"].strip().lower() in ("si", "sí", "yes", "1"):
        torneos += [str(t) for t in cache["torneos"] if str(t) != str(cache["nba"])]
    d1 = datetime.fromtimestamp(ahora - 3 * 3600, timezone.utc).strftime("%Y-%m-%d")
    d2 = datetime.fromtimestamp(ahora + (HORAS_ADELANTE + 24) * 3600, timezone.utc).strftime("%Y-%m-%d")
    if MODO == "v4":
        variantes = [("deporte", {"sportId": 11, "from": d1, "to": d2}),
                     ("torneo", {"from": d1, "to": d2}),
                     ("torneo-solo", {})]
    else:
        variantes = [("deporte", {"sportId": 11, "startTimeFrom": ahora - 3 * 3600,
                                  "startTimeTo": ahora + HORAS_ADELANTE * 3600})]
    if cache.get("fx_variante"):
        variantes = [v for v in variantes if v[0] == cache["fx_variante"]] or variantes
    fx, ok = [], False
    for nombre, params in variantes:
        pedidos = [params] if nombre == "deporte" else [dict(params, tournamentId=t) for t in torneos]
        res = [get("fixtures", clave, p, "partidos.json") for p in pedidos]
        if any(r is not None for r in res):
            for r in res:
                fx += lista(r) if r is not None else []
            cache["fx_variante"], ok = nombre, True
            break
    if not ok:
        print("  x La API no aceptó el pedido de partidos. Mandale a Claude el archivo data/cuotas_debug/errores.txt")

    def torneo_de(f):
        return str(f.get("tournamentId") or (f.get("tournament") or {}).get("tournamentId") or "")
    fx = [f for f in fx if f.get("fixtureId")
          and (not torneo_de(f) or torneo_de(f) in torneos)
          and (not a_epoch(f.get("startTime")) or ahora - 3 * 3600 <= a_epoch(f.get("startTime")) <= ahora + HORAS_ADELANTE * 3600)]
    vistos = set()
    fx = [f for f in fx if not (f["fixtureId"] in vistos or vistos.add(f["fixtureId"]))]
    fx.sort(key=lambda f: a_epoch(f.get("startTime")))
    if not fx:
        print("  No hay partidos de NBA en las próximas horas.")

    apodos = {"hawks": "ATL", "celtics": "BOS", "nets": "BKN", "hornets": "CHA", "bulls": "CHI", "cavaliers": "CLE",
              "mavericks": "DAL", "nuggets": "DEN", "pistons": "DET", "warriors": "GSW", "rockets": "HOU", "pacers": "IND",
              "clippers": "LAC", "lakers": "LAL", "grizzlies": "MEM", "heat": "MIA", "bucks": "MIL", "timberwolves": "MIN",
              "pelicans": "NOP", "knicks": "NYK", "thunder": "OKC", "magic": "ORL", "76ers": "PHI", "suns": "PHX",
              "blazers": "POR", "kings": "SAC", "spurs": "SAS", "raptors": "TOR", "jazz": "UTA", "wizards": "WAS"}

    def sigla(nombre):
        n = str(nombre or "").lower().replace("trail blazers", "blazers").replace("sixers", "76ers")
        for k, v in apodos.items():
            if n.endswith(k) or f" {k} " in f" {n} ":
                return v
        return nombre

    def info_partido(f):
        pa = f.get("participants") or f
        p1 = pa.get("participant1Abbr") or pa.get("participant1ShortName") or pa.get("participant1Name") or "?"
        p2 = pa.get("participant2Abbr") or pa.get("participant2ShortName") or pa.get("participant2Name") or "?"
        st = a_epoch(f.get("startTime"))
        p1, p2 = sigla(p1) if len(str(p1)) > 3 else p1, sigla(p2) if len(str(p2)) > 3 else p2
        return {"id": f["fixtureId"], "p1": p1, "p2": p2,
                "n1": pa.get("participant1Name", p1), "n2": pa.get("participant2Name", p2),
                "utc": datetime.fromtimestamp(st, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if st else "", "ts": st}

    # Cuotas que ya tenías de corridas anteriores (se conservan si el partido no empezó)
    previas = {}
    ruta_cuotas = os.path.join(DATA, "cuotas.js")
    if os.path.exists(ruta_cuotas):
        try:
            with open(ruta_cuotas, encoding="utf-8") as fh:
                txt = fh.read().strip()
            viejo = json.loads(txt[txt.index("=") + 1:].rstrip(";"))
            for i, p in enumerate(viejo.get("partidos", [])):
                if p.get("ts", 0) > ahora - 3 * 3600:
                    previas[p["id"]] = {"p": p, "props": [r for r in viejo.get("props", []) if r[1] == i],
                                        "bajado": p.get("bajado", "")}
        except Exception:  # noqa
            previas = {}

    elegidos = list(range(len(fx)))
    if cfg["PARTIDOS"] == "auto":
        hasta = ahora + HORAS_AUTO * 3600
        elegidos = [i for i, f in enumerate(fx) if ahora - 600 <= a_epoch(f.get("startTime")) <= hasta]
        # Si un partido ya se bajó el día anterior con cuotas de tus casas, no se gasta otra consulta
        def ya_tiene(i):
            # cuenta en serio solo si cada una de tus casas ya trae al menos 4 jugadores en ese partido
            pv = previas.get(fx[i]["fixtureId"])
            if not pv:
                return False
            return all(len({r[0] for r in pv["props"] if r[4] == c}) >= 4 for c in principales if "bet365" in c)   # Stake se carga con el boton
        salteados = [i for i in elegidos if ya_tiene(i)]
        elegidos = [i for i in elegidos if i not in salteados]
        if salteados:
            print(f"  {len(salteados)} partido(s) ya tenían cuotas completas de tus casas, no los vuelvo a bajar")
        disponibles = max(0, LIMITE_MENSUAL - contador() - consultas - 2)
        elegidos = elegidos[:min(MAX_PARTIDOS, disponibles)]
        print(f"  Automático: {len(elegidos)} partido(s) de las próximas {HORAS_AUTO} horas "
              f"(quedan ~{disponibles} consultas este mes)")
    elif fx and cfg["PARTIDOS"] != "todos":
        print("\n  Partidos disponibles:")
        for i, f in enumerate(fx):
            p = info_partido(f)
            hora = (["lun", "mar", "mié", "jue", "vie", "sáb", "dom"][datetime.fromtimestamp(p["ts"]).weekday()] + " " +
                    datetime.fromtimestamp(p["ts"]).strftime("%d/%m %H:%M")) if p["ts"] else ""
            ya = f"  (ya bajado {previas[p['id']]['bajado']})" if p["id"] in previas else ""
            print(f"    {i + 1:2d}. {p['p1']} vs {p['p2']}  {hora}{ya}")
        resp = input("\n  ¿Cuáles bajo? Números separados por coma (ej: 1,3), Enter = todos, 0 = ninguno: ").strip()
        if resp == "0":
            elegidos = []
        elif resp:
            elegidos = sorted({int(x) - 1 for x in re.findall(r"\d+", resp) if 0 < int(x) <= len(fx)})
        print(f"  Voy a gastar {len(elegidos)} consulta(s) en cuotas.\n")

    nuevos, jugadores_ids, descartadas = {}, set(), 0
    por_casa = {c: 0 for c in casas}
    for n, i in enumerate(elegidos):
        f = fx[i]
        p = info_partido(f)
        p["bajado"] = datetime.now().strftime("%d/%m %H:%M")
        print(f"  Cuotas {p['p1']} vs {p['p2']}...")
        od = get("odds", clave, {"fixtureId": f["fixtureId"], "bookmakers": ",".join(casas)},
                 "cuotas_partido.json" if n == 0 else None)
        if not od:
            continue
        props, hitos = {}, {}
        for casa, oid, pid, e in recorrer_cuotas(od):
            pid = int(pid) if str(pid).isdigit() else pid
            if not pid or e.get("active") is False or e.get("marketActive") is False:
                continue
            info = mercados.get(oid)
            precio = e.get("price")
            if not info or not precio:
                continue
            if e.get("playerName"):
                cache.setdefault("jugadores", {})[str(pid)] = e["playerName"]
            mk, linea, lado, nombre_mk = info
            jugadores_ids.add(pid)
            if not nombre_mk.lower().startswith("over under"):   # escalera "7+, 10+, 15+": se revisa abajo
                hitos.setdefault((pid, mk, casa), {})[linea] = round(float(precio), 3)
                continue
            d = props.setdefault((pid, mk, linea, casa), {"o": None, "u": None, "main": bool(e.get("mainLine"))})
            d[lado] = round(float(precio), 3)
        # Escaleras: una línea más alta siempre tiene que pagar más. Si no, la cuota está mal cargada y se descarta.
        for (pid, mk, casa), esc in hitos.items():
            lineas = sorted(esc)
            for j, ln in enumerate(lineas):
                mas_altas = [esc[x] for x in lineas[j + 1:]]
                if mas_altas and esc[ln] > min(mas_altas) + 0.01:
                    descartadas += 1
                    continue
                d = props.get((pid, mk, ln, casa))
                if d and d["o"]:   # si la casa ya tiene el over/under de esa línea, manda ese
                    continue
                props.setdefault((pid, mk, ln, casa), {"o": None, "u": None, "main": False})["o"] = esc[ln]
        nuevos[p["id"]] = (p, props)
        time.sleep(0.15)

    # 4) Nombres de los jugadores (solo los que no conocemos)
    conocidos = cache.setdefault("jugadores", {})
    faltan = sorted(str(x) for x in jugadores_ids if str(x) not in conocidos)
    for j in range(0, len(faltan), 100):
        ps = lista(get("players", clave, {"playerIds": ",".join(faltan[j:j + 100])}, "jugadores.json" if j == 0 else None))
        for pl in ps:
            if pl.get("playerId"):
                conocidos[str(pl["playerId"])] = pl.get("playerName") or str(pl["playerId"])
    with open(cache_path, "w", encoding="utf-8") as fh:
        json.dump(cache, fh)

    # 5) Juntar lo nuevo con lo que ya tenías
    partidos, filas = [], []
    for fid, prev in previas.items():
        if fid in nuevos:
            continue
        idx = len(partidos)
        partidos.append(prev["p"])
        for r in prev["props"]:
            filas.append([r[0], idx] + r[2:])
    for fid, (p, props) in nuevos.items():
        idx = len(partidos)
        partidos.append(p)
        for (pid, mk, linea, casa), d in props.items():
            if d["o"] is None and d["u"] is None:
                continue
            filas.append([conocidos.get(str(pid), str(pid)), idx, mk, linea, casa, d["o"], d["u"], 1 if d["main"] else 0])
            por_casa[casa] = por_casa.get(casa, 0) + 1

    salida = {"generado": datetime.now().strftime("%Y-%m-%d %H:%M"), "casas": casas, "principales": principales,
              "nombres": nombres_casas, "partidos": partidos,
              "cols": ["jugador", "partido", "mk", "linea", "casa", "over", "under", "principal"], "props": filas}
    with open(ruta_cuotas, "w", encoding="utf-8") as fh:
        fh.write("window.CUOTAS = ")
        json.dump(salida, fh, separators=(",", ":"), ensure_ascii=False)
        fh.write(";\n")

    total = contador(consultas)
    print("\n  Props por casa:")
    for c, n in por_casa.items():
        print(f"    {c:12s} {n}")
    print(f"\n  Listo: {len(filas)} cuotas de props. Consultas usadas hoy: {consultas}. "
          f"Este mes: {total} de ~{LIMITE_MENSUAL}.")
    if descartadas:
        print(f"  Descarté {descartadas} cuotas mal cargadas (escaleras que no tenían sentido).")
    if not filas:
        print("  No llegó ninguna cuota de props. Mandale a Claude los archivos de data/cuotas_debug")
    print()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa
        import traceback
        traceback.print_exc()
        with open(os.path.join(DEBUG, "errores.txt"), "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now():%Y-%m-%d %H:%M} CRASH {traceback.format_exc()}\n")
    pausa("  Enter para cerrar...")
