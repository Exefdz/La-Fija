# -*- coding: utf-8 -*-
"""
La Fija - Simulador de partidos.

Juega cada partido del día N veces (por defecto 12.000) con:
  - ritmo, ofensiva y defensa de cada equipo (ponderado a lo reciente),
  - las bajas del día (los puntos del que no juega se reparten, no se pierden todos),
  - minutos de cada jugador que bajan si el partido termina en paliza,
  - estadísticas de cada jugador atadas al marcador simulado.

Genera data/sim.js con:
  marcador medio, quién gana, cómo termina (paliza, por 7 a 15, cerrado, prórroga),
  el reparto del margen, y para cada jugador la chance de pasar cada número
  en puntos, rebotes, asistencias y combinados.

Uso: python herramientas/simular.py [YYYY-MM-DD]
"""
import json, os, sys, math, datetime as dt
import numpy as np

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = int(os.environ.get('SIM_N', '12000'))
SEMILLA = 7
DIAS_GUARDADOS = 7
AR = dt.timezone(dt.timedelta(hours=-3))
STATS = ['pts', 'reb', 'ast']
COMBOS = {'pra': ('pts', 'reb', 'ast'), 'pr': ('pts', 'reb'), 'pa': ('pts', 'ast'), 'ra': ('reb', 'ast')}
# dispersión extra (gamma) por estadística: cuanto más chico, más variable
FORMA = {'pts': 5.5, 'reb': 7.0, 'ast': 6.0}
REGRESION = 0.55      # cuánto se cree de las diferencias entre equipos
PESO_BAJAS = 0.22     # parte de los puntos del ausente que el equipo no recupera
TOPE_BAJAS = 7.0      # máximo de puntos que se descuentan por bajas
RUIDO = 10.3          # desvío del puntaje de cada equipo


PESO_MERCADO = 0.75   # cuánto se le cree a la línea de las casas (DraftKings vía ESPN)
ESPN_A_NBA = {'WSH': 'WAS', 'UTAH': 'UTA', 'NO': 'NOP', 'GS': 'GSW', 'SA': 'SAS', 'NY': 'NYK', 'PHO': 'PHX'}


def mercado(hoy):
    """spread y total de DraftKings desde la API pública de ESPN. Si falla, no pasa nada."""
    out = {}
    try:
        ruta = os.environ.get('SIM_MERCADO')
        if ruta:
            with open(ruta, encoding='utf-8') as f:
                j = json.load(f)
        else:
            import urllib.request
            fechas = {hoy.replace('-', ''), (dt.date.fromisoformat(hoy) + dt.timedelta(days=1)).isoformat().replace('-', '')}
            j = {'events': []}
            for fch in sorted(fechas):
                url = 'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates=' + fch
                with urllib.request.urlopen(url, timeout=15) as r:
                    j['events'] += json.load(r).get('events', [])
        for e in j.get('events', []):
            c = e['competitions'][0]
            o = (c.get('odds') or [{}])[0]
            if o.get('spread') is None or o.get('overUnder') is None:
                continue
            eq = {x['homeAway']: ESPN_A_NBA.get(x['team']['abbreviation'], x['team']['abbreviation']) for x in c['competitors']}
            out[(eq['away'], eq['home'])] = {'spread': float(o['spread']), 'total': float(o['overUnder']),
                                             'txt': o.get('details', ''), 'casa': (o.get('provider') or {}).get('name', '')}
    except Exception as ex:
        print('Sin líneas de mercado:', ex)
    return out


def leer_js(ruta):
    with open(ruta, encoding='utf-8') as f:
        t = f.read()
    return json.loads(t.split('=', 1)[1].strip().rstrip(';'))


def peso_recencia(i):
    # i = 0 el partido más reciente
    return 0.94 ** i


def posesiones(t):
    return t['fga'] + 0.44 * t['fta'] + t['tov'] - t['oreb']


def main():
    hoy = sys.argv[1] if len(sys.argv) > 1 else dt.datetime.now(AR).date().isoformat()
    D = leer_js(os.path.join(RAIZ, 'data', 'datos.js'))
    cols = D['cols']
    temp = D['temporada']
    logs = [dict(zip(cols, r)) for r in D['logs'] if r]
    reg = [g for g in logs if g['type'] == 'REG' and g['date'] < hoy]
    cur = [g for g in reg if g['season'] == temp]
    prev = [g for g in reg if g['season'] != temp]
    J = D['jugadores']
    les = D.get('lesiones', {})

    # ---------- totales por equipo y partido ----------
    def totales(rows):
        T = {}
        for g in rows:
            k = (g['gid'], g['team'])
            t = T.setdefault(k, {'gid': g['gid'], 'team': g['team'], 'opp': g['opp'], 'date': g['date'],
                                 'home': g['home'], 'pts': 0, 'fga': 0, 'fta': 0, 'tov': 0, 'oreb': 0})
            for c in ('pts', 'fga', 'fta', 'tov', 'oreb'):
                t[c] += g[c] or 0
        for (gid, team), t in T.items():
            o = T.get((gid, t['opp']))
            t['opp_pts'] = o['pts'] if o else None
            t['poss'] = (posesiones(t) + posesiones(o)) / 2 if o else posesiones(t)
        return [t for t in T.values() if t['opp_pts'] is not None and t['poss'] > 60]

    TC, TP = totales(cur), totales(prev)
    porEq = {}
    for t in TC:
        porEq.setdefault(t['team'], []).append(t)
    for v in porEq.values():
        v.sort(key=lambda t: t['date'], reverse=True)
    lg_pace = np.mean([t['poss'] for t in TC]) if TC else 99.0
    lg_rtg = np.mean([100 * t['pts'] / t['poss'] for t in TC]) if TC else 114.0
    prevEq = {}
    for t in TP:
        prevEq.setdefault(t['team'], []).append(t)

    def rating(team):
        gs = porEq.get(team, [])
        w = [peso_recencia(i) for i in range(len(gs))]
        def wavg(f, arr, ww):
            return sum(f(x) * p for x, p in zip(arr, ww)) / sum(ww) if arr else None
        o = wavg(lambda t: 100 * t['pts'] / t['poss'], gs, w)
        d = wavg(lambda t: 100 * t['opp_pts'] / t['poss'], gs, w)
        p = wavg(lambda t: t['poss'], gs, w)
        n = len(gs)
        # con pocos partidos, mezclar con la liga (y la temporada pasada si hay)
        pv = prevEq.get(team, [])
        base_o = np.mean([100 * t['pts'] / t['poss'] for t in pv]) if pv else lg_rtg
        base_d = np.mean([100 * t['opp_pts'] / t['poss'] for t in pv]) if pv else lg_rtg
        base_p = np.mean([t['poss'] for t in pv]) if pv else lg_pace
        a = n / (n + 6.0)
        o = a * (o if o else lg_rtg) + (1 - a) * (0.5 * base_o + 0.5 * lg_rtg)
        d = a * (d if d else lg_rtg) + (1 - a) * (0.5 * base_d + 0.5 * lg_rtg)
        p = a * (p if p else lg_pace) + (1 - a) * base_p
        # regresión a la media: los ratings de una muestra corta exageran las diferencias
        o = lg_rtg + REGRESION * (o - lg_rtg)
        d = lg_rtg + REGRESION * (d - lg_rtg)
        return o, d, p, n

    # ---------- jugadores ----------
    porJug = {}
    for g in cur:
        porJug.setdefault(g['pid'], []).append(g)
    for v in porJug.values():
        v.sort(key=lambda g: g['date'], reverse=True)

    def fuera(pid):
        l = les.get(str(pid))
        return bool(l) and l.get('s') == 'Out'

    def duda(pid):
        l = les.get(str(pid))
        return bool(l) and l.get('s') not in (None, 'Out')

    def plantel(team):
        """jugadores que jugaron en los últimos 10 partidos del equipo"""
        gs = porEq.get(team, [])[:10]
        gids = {t['gid'] for t in gs}
        ult = {t['gid']: i for i, t in enumerate(gs)}
        res = {}
        for g in cur:
            if g['team'] == team and g['gid'] in gids:
                res.setdefault(g['pid'], []).append(g)
        out = []
        for pid, rows in res.items():
            rows.sort(key=lambda g: g['date'], reverse=True)
            # equipo actual: el del último partido del jugador
            todos = porJug.get(pid, [])
            if todos and todos[0]['team'] != team:
                continue
            jugados = [ult[g['gid']] for g in rows]
            reciente = sum(1 for i in jugados if i < 5)
            w = [0.8 ** ult[g['gid']] for g in rows]  # minutos: pesa mucho lo último
            mins = sum((g['min'] or 0) * p for g, p in zip(rows, w)) / sum(w)
            if reciente < 3:
                # no es fijo en la rotación: contar los partidos que no jugó como 0
                wt = sum(0.8 ** i for i in range(len(gs)))
                mins = sum((g['min'] or 0) * p for g, p in zip(rows, w)) / wt
            out.append({'pid': pid, 'rows': rows, 'min': mins, 'reciente': reciente, 'n': len(rows)})
        return out

    def tasas(pid):
        """por minuto, mezcla de temporada (ponderada) y temporada pasada"""
        rows = [g for g in porJug.get(pid, []) if (g['min'] or 0) >= 6]
        w = [peso_recencia(i) for i in range(len(rows))]
        r = {}
        mins = sum((g['min'] or 0) * p for g, p in zip(rows, w)) or 1
        for s in STATS:
            r[s] = sum((g[s] or 0) * p for g, p in zip(rows, w)) / mins
        pv = [g for g in prev if g['pid'] == pid and (g['min'] or 0) >= 6]
        n = len(rows)
        if pv and n < 15:
            pm = sum(g['min'] for g in pv) or 1
            a = n / 15.0
            for s in STATS:
                r[s] = a * r[s] + (1 - a) * sum(g[s] for g in pv) / pm
        return r

    # ---------- partidos del día ----------
    partidos = []
    for c in D.get('calendario', []):
        try:
            t = dt.datetime.fromisoformat(c['utc'].replace('Z', '+00:00')).astimezone(AR)
        except Exception:
            continue
        # la jornada NBA de hoy: de 06:00 de hoy a 05:59 de mañana (hora ARG)
        j = (t - dt.timedelta(hours=6)).date().isoformat()
        if j == hoy:
            partidos.append((t, c))
    partidos.sort(key=lambda x: x[0])

    rng = np.random.default_rng(SEMILLA)
    MER = mercado(hoy)
    juegos = []
    for t, c in partidos:
        H, A = c['home'], c['away']
        oH, dH, pH, nH = rating(H)
        oA, dA, pA, nA = rating(A)
        pace = pH * pA / lg_pace
        info_eq = {}
        rost = {}
        for team, opp_d in ((H, dA), (A, dH)):
            pl = plantel(team)
            act, aus = [], []
            for p in pl:
                if fuera(p['pid']):
                    if p['reciente'] >= 2:
                        aus.append(p)
                elif p['n'] >= 2 and p['min'] >= 8:
                    act.append(p)
            # rotación: los 11 con más minutos
            act.sort(key=lambda p: -p['min'])
            act = act[:11]
            # minutos: los que no juegan se reparten entre los que juegan
            min_aus = sum(p['min'] for p in aus)
            tot = sum(p['min'] for p in act) or 1
            for p in act:
                extra = min_aus * p['min'] / tot
                p['min_hoy'] = min(40.0, p['min'] + extra * 0.9)
            # ajustar a 240 minutos
            s = sum(p['min_hoy'] for p in act) or 1
            f = 240.0 / s
            for p in act:
                p['min_hoy'] = min(42.0, p['min_hoy'] * f)
            # impacto de bajas en la ofensiva: se recupera ~65% de lo que aportaba
            pts_aus = 0
            for p in aus:
                rr = tasas(p['pid'])
                pts_aus += rr['pts'] * p['min']
            act.sort(key=lambda p: -p['min_hoy'])
            for i, p in enumerate(act):
                p['titular'] = i < 5
                p['r'] = tasas(p['pid'])
            rost[team] = act
            info_eq[team] = {'aus': [J.get(str(p['pid']), {}).get('n', str(p['pid'])) for p in aus],
                             'duda': [J.get(str(p['pid']), {}).get('n', str(p['pid'])) for p in act if duda(p['pid'])],
                             'pts_aus': pts_aus}
        # puntos esperados
        def media(o, d_opp, home):
            return pace * (o * d_opp / lg_rtg) / 100 + (1.4 if home else -1.4)
        mH = media(oH, dA, True) - min(TOPE_BAJAS, PESO_BAJAS * info_eq[H]['pts_aus'])
        mA = media(oA, dH, False) - min(TOPE_BAJAS, PESO_BAJAS * info_eq[A]['pts_aus'])
        mk = MER.get((A, H))
        if mk:
            # mezclar con la línea de la casa: margen local = -spread del local
            M = PESO_MERCADO * (-mk['spread']) + (1 - PESO_MERCADO) * (mH - mA)
            T = PESO_MERCADO * mk['total'] + (1 - PESO_MERCADO) * (mH + mA)
            mH, mA = (T + M) / 2, (T - M) / 2
        # simulación: ritmo compartido + ruido de cada equipo
        ritmo = rng.normal(0, 0.045, N)
        sH = mH * (1 + ritmo) + rng.normal(0, RUIDO, N)
        sA = mA * (1 + ritmo) + rng.normal(0, RUIDO, N)
        sH, sA = np.round(sH), np.round(sA)
        ot = sH == sA
        n_ot = np.zeros(N)
        # prórrogas: 5 minutos cada una
        pend = ot.copy()
        while pend.any():
            k = pend.sum()
            aH = np.round(rng.normal(mH * 5 / 48, 3.2, k))
            aA = np.round(rng.normal(mA * 5 / 48, 3.2, k))
            sH[pend] += aH
            sA[pend] += aA
            n_ot[pend] += 1
            pend = pend & (sH == sA)
        marg = sH - sA  # positivo = gana local

        # ---------- jugadores ----------
        jug = []
        for team, score, sign in ((H, sH, 1), (A, sA, -1)):
            act = rost[team]
            if not act:
                continue
            m_eq = marg * sign  # margen a favor del equipo
            paliza = np.abs(m_eq)
            fac_tit = np.where(paliza >= 22, 0.78, np.where(paliza >= 15, 0.88, np.where(paliza >= 10, 0.96, 1.0)))
            P = len(act)
            MIN = np.zeros((N, P))
            for j, p in enumerate(act):
                base = p['min_hoy']
                f = fac_tit if p['titular'] else (2 - fac_tit) * 0.5 + 0.5  # suplentes suben un poco
                mm = base * f + rng.normal(0, 3.2, N)
                mm = mm + n_ot * 5 * (base / 48) * 1.1
                MIN[:, j] = np.clip(mm, 0, 48 + 5 * n_ot)
            # puntos de cada jugador atados al marcador del equipo
            lam = {}
            for s in STATS:
                rate = np.array([p['r'][s] for p in act])
                L = MIN * rate
                if s == 'pts':
                    tot = L.sum(axis=1, keepdims=True)
                    tot[tot == 0] = 1
                    L = L * (score[:, None] / tot)
                else:
                    # rebotes y asistencias se mueven con el ritmo del partido
                    L = L * (1 + ritmo[:, None])
                g = rng.gamma(FORMA[s], 1.0 / FORMA[s], (N, P))
                lam[s] = rng.poisson(np.clip(L * g, 0, None))
            for j, p in enumerate(act):
                pid = p['pid']
                info = J.get(str(pid), {})
                vals = {s: lam[s][:, j] for s in STATS}
                for k, comp in COMBOS.items():
                    vals[k] = sum(vals[s] for s in comp)
                d = {'id': pid, 'n': info.get('n', str(pid)), 't': team, 'p': info.get('p', ''),
                     'tit': bool(p['titular']), 'min': round(float(MIN[:, j].mean()), 1),
                     'duda': duda(pid), 'm': {}, 'c': {}}
                for k, v in vals.items():
                    d['m'][k] = round(float(v.mean()), 1)
                    mx = int(min(v.max(), np.percentile(v, 99.9) + 1))
                    # c[k][x] = porcentaje de simulaciones con al menos x
                    cnt = np.bincount(np.clip(v, 0, mx).astype(int), minlength=mx + 1)
                    ge = cnt[::-1].cumsum()[::-1] / N
                    d['c'][k] = [round(float(x) * 1000) for x in ge]  # en milésimas
                jug.append(d)
        jug.sort(key=lambda d: -d['min'])

        # cómo termina
        ganaH = float((marg > 0).mean())
        def pct(x):
            return round(float(x.mean()) * 100, 1)
        res = {
            'paliza_h': pct(marg >= 16), 'h7_15': pct((marg >= 7) & (marg <= 15)),
            'cerrado': pct((np.abs(marg) <= 6)), 'a7_15': pct((-marg >= 7) & (-marg <= 15)),
            'paliza_a': pct(-marg >= 16), 'prorroga': pct(n_ot > 0),
        }
        hist = np.bincount(np.clip(marg + 40, 0, 80).astype(int), minlength=81)
        juegos.append({
            'id': f'{hoy}|{A}@{H}', 'fecha': hoy, 'hora': t.strftime('%H:%M'), 'utc': c['utc'],
            'home': H, 'away': A, 'status': c.get('status'),
            'mh': round(float(sH.mean()), 1), 'ma': round(float(sA.mean()), 1),
            'gh': round(ganaH * 100, 1), 'spread': round(float(np.median(marg)), 1),
            'total': round(float((sH + sA).mean()), 1), 'res': res,
            'hist': [round(float(x) / N * 1000, 1) for x in hist],
            'ritmo': round(pace, 1), 'nh': nH, 'na': nA, 'mercado': mk,
            'aus': {H: info_eq[H]['aus'], A: info_eq[A]['aus']},
            'duda': {H: info_eq[H]['duda'], A: info_eq[A]['duda']},
            'jug': jug,
        })

    # ---------- guardar (con los días anteriores para comparar después) ----------
    ruta = os.path.join(RAIZ, 'data', 'sim.js')
    viejos = []
    if os.path.exists(ruta):
        try:
            viejos = leer_js(ruta).get('juegos', [])
        except Exception:
            viejos = []
    limite = (dt.date.fromisoformat(hoy) - dt.timedelta(days=DIAS_GUARDADOS)).isoformat()
    ids = {g['id'] for g in juegos}
    # un partido que ya empezó o terminó no se vuelve a simular: se conserva la previa
    previa = {g['id']: g for g in viejos}
    viejos = [g for g in viejos if g['fecha'] >= limite and g['id'] not in ids]
    finales = []
    for g in juegos:
        v = previa.get(g['id'])
        finales.append(g if not v or (g.get('status') or 1) <= 1 else v)
    out = {'generado': dt.datetime.now(AR).strftime('%Y-%m-%d %H:%M'), 'n': N,
           'juegos': sorted(viejos + finales, key=lambda g: (g['fecha'], g['utc']))}
    with open(ruta, 'w', encoding='utf-8') as f:
        f.write('window.SIM=' + json.dumps(out, ensure_ascii=False, separators=(',', ':')) + ';')
    print(f'Simulados {len(juegos)} partidos del {hoy} ({N} veces cada uno). Archivo: {os.path.getsize(ruta)//1024} KB')
    for g in juegos:
        print(f"  {g['hora']} {g['away']} {g['ma']} @ {g['home']} {g['mh']}  gana local {g['gh']}%  total {g['total']}  "
              f"paliza {g['res']['paliza_h']+g['res']['paliza_a']:.0f}%  cerrado {g['res']['cerrado']}%")


if __name__ == '__main__':
    main()
