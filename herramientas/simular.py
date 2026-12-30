# -*- coding: utf-8 -*-
"""
La Fija - Simulador de partidos.

Juega cada partido del día N veces (por defecto 12.000) con:
  - ritmo, ofensiva y defensa de cada equipo (ponderado a lo reciente),
  - las bajas del día (los puntos del que no juega se reparten, no se pierden todos),
  - minutos de cada jugador que bajan si el partido termina en paliza,
  - estadísticas de cada jugador atadas al marcador simulado,
  - mezclado con el spread y el total de DraftKings (API pública de ESPN) cuando están.

Genera data/sim.js con, para cada partido:
  marcador medio, quién gana, cómo termina (paliza, por 7 a 15, cerrado, prórroga),
  el reparto del margen, para cada jugador la chance de pasar cada número,
  y una muestra de simulaciones para el armador de tickets.

Uso: python herramientas/simular.py [YYYY-MM-DD]
Los parámetros de dispersión salen de herramientas/calibrar_sim.py (backtest).
"""
import json, os, sys, base64, datetime as dt
import numpy as np

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = int(os.environ.get('SIM_N', '12000'))
MUESTRAS = int(os.environ.get('SIM_MUESTRAS', '1000'))   # simulaciones guardadas para el armador
SEMILLA = 7
DIAS_GUARDADOS = 7
AR = dt.timezone(dt.timedelta(hours=-3))
STATS = ['pts', 'reb', 'ast']
COMBOS = {'pra': ('pts', 'reb', 'ast'), 'pr': ('pts', 'reb'), 'pa': ('pts', 'ast'), 'ra': ('reb', 'ast')}

# ---- parámetros (calibrados con calibrar_sim.py) ----
P = {
    'forma': {'pts': 5.5, 'reb': 7.0, 'ast': 6.0},  # dispersión extra (gamma): más chico = más variable
    'ruido_min': 3.2,        # desvío de los minutos de cada jugador
    'regresion': 0.55,       # cuánto se cree de las diferencias entre equipos
    'peso_bajas': 0.22,      # parte de los puntos del ausente que el equipo no recupera
    'tope_bajas': 7.0,       # máximo de puntos que se descuentan por bajas
    'ruido': 10.3,           # desvío del puntaje de cada equipo
    'peso_mercado': 0.75,    # cuánto se le cree a la línea de DraftKings
    'w_min': 0.8,            # peso de recencia para los minutos
    'w_tasa': 0.94,          # peso de recencia para lo que hace por minuto
    'escala': 1.0,           # corrección de sesgo de las medias de jugadores
    'p_corte': 0.0,          # chance de que un jugador juegue mucho menos (faltas, lesión, decisión del DT)
}
_cal = os.path.join(RAIZ, 'herramientas', 'calibracion.json')
MAPA = None   # corrección de probabilidades medida en el backtest
if os.path.exists(_cal):
    try:
        with open(_cal, encoding='utf-8') as f:
            _j = json.load(f)
        _c = _j.get('parametros', {})
        if _j.get('mapa') and not os.environ.get('SIM_SIN_MAPA'):
            MAPA = (np.array([a for a, b in _j['mapa']]), np.array([b for a, b in _j['mapa']]))
        for k, v in _c.items():
            if k in P:
                P[k] = v
    except Exception:
        pass

ESPN_A_NBA = {'WSH': 'WAS', 'UTAH': 'UTA', 'NO': 'NOP', 'GS': 'GSW', 'SA': 'SAS', 'NY': 'NYK', 'PHO': 'PHX'}


JUEGOS_ESPN = []   # partidos que trae ESPN (sirve cuando el calendario de La Fija ya no tiene los de hoy)


def mercado(hoy):
    """spread y total de DraftKings desde la API pública de ESPN. Si falla, no pasa nada."""
    out = {}
    JUEGOS_ESPN.clear()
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
            try:
                eq0 = {x['homeAway']: ESPN_A_NBA.get(x['team']['abbreviation'], x['team']['abbreviation']) for x in c['competitors']}
                est = ((c.get('status') or {}).get('type') or {}).get('state', 'pre')
                if e.get('date'):
                    JUEGOS_ESPN.append({'utc': e['date'].replace(':00Z', ':00Z'), 'home': eq0['home'], 'away': eq0['away'],
                                        'status': {'pre': 1, 'in': 2, 'post': 3}.get(est, 1)})
            except Exception:
                pass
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


def posesiones(t):
    return t['fga'] + 0.44 * t['fta'] + t['tov'] - t['oreb']


class Contexto:
    """Todo lo que se sabe antes del día `hoy` (para el día de hoy o para un backtest)."""

    def __init__(self, logs, temp, hoy, J):
        self.J = J
        reg = [g for g in logs if g['type'] == 'REG' and g['date'] < hoy]
        self.cur = [g for g in reg if g['season'] == temp]
        prev = [g for g in reg if g['season'] != temp]
        TC, TP = self._totales(self.cur), self._totales(prev)
        self.porEq = {}
        for t in TC:
            self.porEq.setdefault(t['team'], []).append(t)
        for v in self.porEq.values():
            v.sort(key=lambda t: t['date'], reverse=True)
        self.prevEq = {}
        for t in TP:
            self.prevEq.setdefault(t['team'], []).append(t)
        self.lg_pace = float(np.mean([t['poss'] for t in TC])) if TC else 99.0
        self.lg_rtg = float(np.mean([100 * t['pts'] / t['poss'] for t in TC])) if TC else 114.0
        self.porJug = {}
        for g in self.cur:
            self.porJug.setdefault(g['pid'], []).append(g)
        for v in self.porJug.values():
            v.sort(key=lambda g: g['date'], reverse=True)
        self.prevJug = {}
        for g in prev:
            if (g['min'] or 0) >= 6:
                self.prevJug.setdefault(g['pid'], []).append(g)
        self.porEqJug = {}
        for g in self.cur:
            self.porEqJug.setdefault((g['team'], g['gid']), []).append(g)
        self._tasas = {}

    @staticmethod
    def _totales(rows):
        T = {}
        for g in rows:
            k = (g['gid'], g['team'])
            t = T.setdefault(k, {'gid': g['gid'], 'team': g['team'], 'opp': g['opp'], 'date': g['date'],
                                 'home': g['home'], 'pts': 0, 'fga': 0, 'fta': 0, 'tov': 0, 'oreb': 0})
            for c in ('pts', 'fga', 'fta', 'tov', 'oreb'):
                t[c] += g[c] or 0
        out = []
        for (gid, team), t in T.items():
            o = T.get((gid, t['opp']))
            if not o:
                continue
            t['opp_pts'] = o['pts']
            t['poss'] = (posesiones(t) + posesiones(o)) / 2
            if t['poss'] > 60:
                out.append(t)
        return out

    def rating(self, team):
        gs = self.porEq.get(team, [])
        w = [0.94 ** i for i in range(len(gs))]
        lg_rtg, lg_pace = self.lg_rtg, self.lg_pace

        def wavg(f):
            return sum(f(x) * p for x, p in zip(gs, w)) / sum(w) if gs else None
        o = wavg(lambda t: 100 * t['pts'] / t['poss'])
        d = wavg(lambda t: 100 * t['opp_pts'] / t['poss'])
        p = wavg(lambda t: t['poss'])
        n = len(gs)
        pv = self.prevEq.get(team, [])
        base_o = np.mean([100 * t['pts'] / t['poss'] for t in pv]) if pv else lg_rtg
        base_d = np.mean([100 * t['opp_pts'] / t['poss'] for t in pv]) if pv else lg_rtg
        base_p = np.mean([t['poss'] for t in pv]) if pv else lg_pace
        a = n / (n + 6.0)
        o = a * (o if o else lg_rtg) + (1 - a) * (0.5 * base_o + 0.5 * lg_rtg)
        d = a * (d if d else lg_rtg) + (1 - a) * (0.5 * base_d + 0.5 * lg_rtg)
        p = a * (p if p else lg_pace) + (1 - a) * base_p
        o = lg_rtg + P['regresion'] * (o - lg_rtg)
        d = lg_rtg + P['regresion'] * (d - lg_rtg)
        return o, d, p, n

    def plantel(self, team):
        """jugadores que jugaron en los últimos 10 partidos del equipo"""
        gs = self.porEq.get(team, [])[:10]
        ult = {t['gid']: i for i, t in enumerate(gs)}
        res = {}
        for t in gs:
            for g in self.porEqJug.get((team, t['gid']), []):
                res.setdefault(g['pid'], []).append(g)
        out = []
        wm = P['w_min']
        for pid, rows in res.items():
            todos = self.porJug.get(pid, [])
            if todos and todos[0]['team'] != team:
                continue  # ya juega en otro equipo
            jugados = [ult[g['gid']] for g in rows]
            reciente = sum(1 for i in jugados if i < 5)
            w = [wm ** ult[g['gid']] for g in rows]
            mins = sum((g['min'] or 0) * p for g, p in zip(rows, w)) / sum(w)
            vuelve = False
            if reciente < 3:
                # titular que vuelve de lesión: sus minutos normales cuando juega
                prev = [g for g in todos if g['team'] == team and (g['min'] or 0) > 0][:10]
                avg_prev = sum(g['min'] for g in prev) / len(prev) if prev else 0
                if len(prev) >= 6 and avg_prev >= 22:
                    mins = avg_prev * 0.93
                    vuelve = True
                else:
                    wt = sum(wm ** i for i in range(len(gs)))
                    mins = sum((g['min'] or 0) * p for g, p in zip(rows, w)) / wt
            mx = max((g['min'] or 0) for g in rows) if rows else 0
            out.append({'pid': pid, 'min': mins, 'reciente': reciente, 'n': max(len(rows), 2 if vuelve else 0), 'vuelve': vuelve, 'mx': mx})
        return out

    def tasas(self, pid):
        if pid in self._tasas:
            return self._tasas[pid]
        rows = [g for g in self.porJug.get(pid, []) if (g['min'] or 0) >= 6]
        w = [P['w_tasa'] ** i for i in range(len(rows))]
        r = {}
        mins = sum((g['min'] or 0) * p for g, p in zip(rows, w)) or 1
        for s in STATS:
            r[s] = sum((g[s] or 0) * p for g, p in zip(rows, w)) / mins
        pv = self.prevJug.get(pid, [])
        n = len(rows)
        if pv and n < 15:
            pm = sum(g['min'] for g in pv) or 1
            a = n / 15.0
            for s in STATS:
                r[s] = a * r[s] + (1 - a) * sum(g[s] for g in pv) / pm
        self._tasas[pid] = r
        return r


def simular_partido(ctx, H, A, mk, rng, n, fuera, duda, disponibles=None, muestras=0):
    """Simula un partido. `disponibles` (backtest): {equipo: set(pids que jugaron)}.
    Devuelve (dict para la web, muestras por jugador o None)."""
    oH, dH, pH, nH = ctx.rating(H)
    oA, dA, pA, nA = ctx.rating(A)
    pace = pH * pA / ctx.lg_pace
    info_eq, rost = {}, {}
    for team in (H, A):
        pl = ctx.plantel(team)
        act, aus = [], []
        for p in pl:
            juega = (p['pid'] in disponibles[team]) if disponibles is not None else not fuera(p['pid'])
            if not juega:
                if p['reciente'] >= 2:
                    aus.append(p)
            elif p['n'] >= 2 and p['min'] >= 8:
                act.append(p)
        act.sort(key=lambda p: -p['min'])
        act = act[:11]
        min_aus = sum(p['min'] for p in aus)
        # los minutos del que falta van sobre todo a los de su misma posición
        grp = lambda pid: set((ctx.J.get(str(pid), {}).get('p') or '').replace('-', ''))
        for p in act:
            p['min_hoy'] = p['min']
        tot = sum(p['min'] for p in act) or 1
        for a in aus:
            ga = grp(a['pid'])
            # centro: solo cuentan los otros centros; resto: cualquier letra en común
            if 'C' in ga:
                mismos = [p for p in act if 'C' in grp(p['pid']) and p['min'] >= 10]
            else:
                mismos = [p for p in act if ga & grp(p['pid']) and p['min'] >= 10]
            tm = sum(p['min'] for p in mismos)
            parte = 0.65 if tm >= 15 else 0.0
            for p in act:
                extra = a['min'] * 0.9 * (1 - parte) * p['min'] / tot
                if parte and p in mismos:
                    extra += min(12.0, a['min'] * 0.9 * parte * p['min'] / tm)
                p['min_hoy'] += extra
        for p in act:
            p['min_hoy'] = min(40.0, p['min_hoy'])
        # techo de cada uno: su máximo reciente + 4 (los técnicos reparten, no exprimen a uno solo)
        techo = {id(p): (42.0 if p.get('vuelve') else max(p['min'], p['mx'] + 4.0)) for p in act}
        for _ in range(12):
            s = sum(p['min_hoy'] for p in act) or 1
            libres = [p for p in act if p['min_hoy'] < min(42.0, techo[id(p)]) - 0.01]
            if abs(s - 240.0) < 0.5:
                break
            if not libres:
                if s < 240.0:   # todos topados: se aflojan un poco los techos
                    for k in techo:
                        techo[k] += 1.5
                    continue
                break
            if s > 240.0:
                for p in act:
                    p['min_hoy'] *= 240.0 / s
            else:
                sl = sum(p['min_hoy'] for p in libres) or 1
                for p in libres:
                    p['min_hoy'] += (240.0 - s) * p['min_hoy'] / sl
            for p in act:
                p['min_hoy'] = min(p['min_hoy'], 42.0, techo[id(p)])
        pts_aus = sum(ctx.tasas(p['pid'])['pts'] * p['min'] for p in aus)
        act.sort(key=lambda p: -p['min_hoy'])
        for i, p in enumerate(act):
            p['titular'] = i < 5
            p['r'] = ctx.tasas(p['pid'])
        rost[team] = act
        nom = lambda pid: ctx.J.get(str(pid), {}).get('n', str(pid))
        info_eq[team] = {'aus': [nom(p['pid']) for p in aus],
                         'duda': [nom(p['pid']) for p in act if duda(p['pid'])], 'pts_aus': pts_aus}

    def media(o, d_opp, home):
        return pace * (o * d_opp / ctx.lg_rtg) / 100 + (1.4 if home else -1.4)
    mH = media(oH, dA, True) - min(P['tope_bajas'], P['peso_bajas'] * info_eq[H]['pts_aus'])
    mA = media(oA, dH, False) - min(P['tope_bajas'], P['peso_bajas'] * info_eq[A]['pts_aus'])
    if mk:
        pm = P['peso_mercado']
        M = pm * (-mk['spread']) + (1 - pm) * (mH - mA)
        T = pm * mk['total'] + (1 - pm) * (mH + mA)
        mH, mA = (T + M) / 2, (T - M) / 2

    ritmo = rng.normal(0, 0.045, n)
    sH = np.round(mH * (1 + ritmo) + rng.normal(0, P['ruido'], n))
    sA = np.round(mA * (1 + ritmo) + rng.normal(0, P['ruido'], n))
    n_ot = np.zeros(n)
    pend = sH == sA
    while pend.any():
        k = pend.sum()
        sH[pend] += np.round(rng.normal(mH * 5 / 48, 3.2, k))
        sA[pend] += np.round(rng.normal(mA * 5 / 48, 3.2, k))
        n_ot[pend] += 1
        pend = pend & (sH == sA)
    marg = sH - sA

    jug, mues = [], {}
    for team, score, sign in ((H, sH, 1), (A, sA, -1)):
        act = rost[team]
        if not act:
            continue
        paliza = np.abs(marg * sign)
        fac_tit = np.where(paliza >= 22, 0.78, np.where(paliza >= 15, 0.88, np.where(paliza >= 10, 0.96, 1.0)))
        Pn = len(act)
        MIN = np.zeros((n, Pn))
        for j, p in enumerate(act):
            base = p['min_hoy']
            f = fac_tit if p['titular'] else (2 - fac_tit) * 0.5 + 0.5
            mm = base * f + rng.normal(0, P['ruido_min'], n) + n_ot * 5 * (base / 48) * 1.1
            if P['p_corte'] > 0:
                corte = rng.random(n) < P['p_corte']
                mm = np.where(corte, mm * rng.uniform(0.3, 0.7, n), mm)
            MIN[:, j] = np.clip(mm, 0, 48 + 5 * n_ot)
        lam = {}
        for s in STATS:
            rate = np.array([p['r'][s] for p in act])
            L = MIN * rate
            if s == 'pts':
                tot = L.sum(axis=1, keepdims=True)
                tot[tot == 0] = 1
                L = L * (score[:, None] / tot)
            else:
                L = L * (1 + ritmo[:, None])
            fs = P['forma'][s]
            g = rng.gamma(fs, 1.0 / fs, (n, Pn))
            lam[s] = rng.poisson(np.clip(L * g * P['escala'], 0, None))
        for j, p in enumerate(act):
            pid = p['pid']
            info = ctx.J.get(str(pid), {})
            vals = {s: lam[s][:, j] for s in STATS}
            for k, comp in COMBOS.items():
                vals[k] = sum(vals[s] for s in comp)
            d = {'id': pid, 'n': info.get('n', str(pid)), 't': team, 'p': info.get('p', ''),
                 'tit': bool(p['titular']), 'min': round(float(MIN[:, j].mean()), 1),
                 'min_b': round(float(p['min']), 1),
                 'b': {s: round(float(p['r'][s] * p['min']), 1) for s in STATS},
                 'duda': bool(duda(pid)), 'm': {}, 'c': {}}
            for k, v in vals.items():
                d['m'][k] = round(float(v.mean()), 1)
                mx = int(min(v.max(), np.percentile(v, 99.9) + 1))
                cnt = np.bincount(np.clip(v, 0, mx).astype(int), minlength=mx + 1)
                ge = cnt[::-1].cumsum()[::-1] / n
                if MAPA is not None:
                    ge = np.concatenate([[1.0], np.interp(ge[1:], MAPA[0], MAPA[1])])
                d['c'][k] = [round(float(x) * 1000) for x in ge]
            jug.append(d)
            if muestras:
                mues[pid] = {s: np.clip(vals[s][:muestras], 0, 255).astype(np.uint8) for s in STATS}
                mues[pid]['min'] = np.clip(np.round(MIN[:muestras, j]), 0, 255).astype(np.uint8)
    jug.sort(key=lambda d: -d['min'])

    def pct(x):
        return round(float(x.mean()) * 100, 1)
    res = {'paliza_h': pct(marg >= 16), 'h7_15': pct((marg >= 7) & (marg <= 15)), 'cerrado': pct(np.abs(marg) <= 6),
           'a7_15': pct((-marg >= 7) & (-marg <= 15)), 'paliza_a': pct(-marg >= 16), 'prorroga': pct(n_ot > 0)}
    hist = np.bincount(np.clip(marg + 40, 0, 80).astype(int), minlength=81)
    juego = {'home': H, 'away': A, 'mh': round(float(sH.mean()), 1), 'ma': round(float(sA.mean()), 1),
             'gh': round(float((marg > 0).mean()) * 100, 1), 'spread': round(float(np.median(marg)), 1),
             'total': round(float((sH + sA).mean()), 1), 'res': res,
             'hist': [round(float(x) / n * 1000, 1) for x in hist], 'ritmo': round(pace, 1), 'nh': nH, 'na': nA,
             'mercado': mk, 'aus': {H: info_eq[H]['aus'], A: info_eq[A]['aus']},
             'duda': {H: info_eq[H]['duda'], A: info_eq[A]['duda']}, 'jug': jug}
    if muestras:
        # muestra conjunta (mismas simulaciones para todos): base64 de uint8, orden pts,reb,ast
        juego['mues'] = {'n': int(min(muestras, n)),
                         'j': {str(pid): base64.b64encode(np.concatenate([m['pts'], m['reb'], m['ast'], m['min']]).tobytes()).decode()
                               for pid, m in mues.items()},
                         # marcador de cada simulación (mismo orden), para la vista de cancha
                         'sh': base64.b64encode(np.clip(sH[:muestras], 0, 255).astype(np.uint8).tobytes()).decode(),
                         'sa': base64.b64encode(np.clip(sA[:muestras], 0, 255).astype(np.uint8).tobytes()).decode(),
                         'ot': base64.b64encode(np.clip(n_ot[:muestras], 0, 255).astype(np.uint8).tobytes()).decode()}
    return juego


def main():
    hoy = sys.argv[1] if len(sys.argv) > 1 else dt.datetime.now(AR).date().isoformat()
    D = leer_js(os.path.join(RAIZ, 'data', 'datos.js'))
    logs = [dict(zip(D['cols'], r)) for r in D['logs'] if r]
    J = D['jugadores']
    les = D.get('lesiones', {})
    ctx = Contexto(logs, D['temporada'], hoy, J)

    dia_en = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'][dt.date.fromisoformat(hoy).weekday()]

    # avisos de último momento del canal de Telegram: pisan al parte oficial (llegan antes)
    les = dict(les)
    try:
        tg = leer_js(os.path.join(RAIZ, 'data', 'telegram.js'))
        corte = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=30)
        for a in sorted(tg.get('avisos', []), key=lambda a: a['id']):
            if not a.get('pid') or not a.get('est'):
                continue
            if a.get('dia') and a['dia'] != dia_en.lower():
                continue
            if dt.datetime.fromisoformat(a['utc']) < corte:
                continue
            pid = str(a['pid'])
            if a['est'] == 'juega' or a['est'] == 'probable':
                les.pop(pid, None)
            elif a['est'] in ('out', 'doubtful'):
                les[pid] = {'s': 'Out', 'c': a['txt'] + ' [Telegram]'}
            else:
                les[pid] = {'s': 'Day-To-Day', 'c': a['txt'] + ' [Telegram]'}
        print('Telegram aplicado:', sum(1 for v in les.values() if '[Telegram]' in (v.get('c') or '')), 'jugadores')
    except FileNotFoundError:
        pass
    except Exception as e:
        print('Telegram no aplicado:', e)

    def fuera(pid):
        l = les.get(str(pid))
        if not l:
            return False
        c = (l.get('c') or '').lower()
        # el parte más nuevo dice que juega (probable, disponible, sale del parte)
        if any(x in c for x in ('probable', 'available', 'will play', 'cleared to play', 'good to go', 'off the injury report')):
            return False
        if l.get('s') == 'Out':
            return True
        # "Day-To-Day" pero el parte dice que hoy no juega o que es dudoso
        return ('doubtful' in c) or (f'ruled out for {dia_en.lower()}' in c) or (f"won't play in {dia_en.lower()}" in c) \
            or (f'out for {dia_en.lower()}' in c and 'questionable' not in c)

    def duda(pid):
        l = les.get(str(pid))
        c = ((l or {}).get('c') or '').lower()
        return bool(l) and not fuera(pid) and not any(x in c for x in ('probable', 'available', 'will play', 'cleared to play', 'good to go', 'off the injury report'))

    MER = mercado(hoy)
    cal = list(D.get('calendario', []))
    def jornada(u):
        try:
            return (dt.datetime.fromisoformat(u.replace('Z', '+00:00')).astimezone(AR) - dt.timedelta(hours=6)).date().isoformat()
        except Exception:
            return ''
    vistos = {(c['away'], c['home'], jornada(c['utc'])) for c in cal}
    cal += [g for g in JUEGOS_ESPN if (g['away'], g['home'], jornada(g['utc'])) not in vistos]
    partidos = []
    for c in cal:
        try:
            t = dt.datetime.fromisoformat(c['utc'].replace('Z', '+00:00')).astimezone(AR)
        except Exception:
            continue
        if (t - dt.timedelta(hours=6)).date().isoformat() == hoy:  # jornada NBA de hoy (hora ARG)
            partidos.append((t, c))
    partidos.sort(key=lambda x: x[0])

    rng = np.random.default_rng(SEMILLA)
    juegos = []
    for t, c in partidos:
        H, A = c['home'], c['away']
        g = simular_partido(ctx, H, A, MER.get((A, H)), rng, N, fuera, duda, muestras=MUESTRAS)
        g.update({'id': f'{hoy}|{A}@{H}', 'fecha': hoy, 'hora': t.strftime('%H:%M'), 'utc': c['utc'], 'status': c.get('status')})
        juegos.append(g)

    ruta = os.path.join(RAIZ, 'data', 'sim.js')
    viejos = []
    if os.path.exists(ruta):
        try:
            viejos = leer_js(ruta).get('juegos', [])
        except Exception:
            viejos = []
    limite = (dt.date.fromisoformat(hoy) - dt.timedelta(days=DIAS_GUARDADOS)).isoformat()
    ids = {g['id'] for g in juegos}
    previa = {g['id']: g for g in viejos}   # un partido que ya empezó conserva la simulación de antes
    viejos = [g for g in viejos if g['fecha'] >= limite and g['id'] not in ids]
    for g in viejos:
        g.pop('mues', None)   # las muestras solo hacen falta para los partidos de hoy
    finales = [g if (g.get('status') or 1) <= 1 or g['id'] not in previa else previa[g['id']] for g in juegos]
    cal = {}
    if os.path.exists(_cal):
        try:
            with open(_cal, encoding='utf-8') as f:
                cal = json.load(f).get('resumen', {})
        except Exception:
            cal = {}
    out = {'generado': dt.datetime.now(AR).strftime('%Y-%m-%d %H:%M'), 'n': N, 'calibracion': cal,
           'juegos': sorted(viejos + finales, key=lambda g: (g['fecha'], g['utc']))}
    with open(ruta, 'w', encoding='utf-8') as f:
        f.write('window.SIM=' + json.dumps(out, ensure_ascii=False, separators=(',', ':')) + ';')
    print(f'Simulados {len(juegos)} partidos del {hoy} ({N} veces cada uno). Archivo: {os.path.getsize(ruta)//1024} KB')
    for g in juegos:
        print(f"  {g['hora']} {g['away']} {g['ma']} @ {g['home']} {g['mh']}  gana local {g['gh']}%  total {g['total']}")


if __name__ == '__main__':
    main()
