# -*- coding: utf-8 -*-
"""
Calibración del simulador con partidos ya jugados.

Para cada día de la muestra arma el contexto con lo que se sabía ANTES de ese día,
simula los partidos con los jugadores que realmente jugaron, y compara la chance
que daba el simulador con lo que pasó, en varias líneas por jugador.

Prueba varias combinaciones de dispersión y se queda con la que mejor acierta
(menor puntaje Brier). Guarda el resultado en herramientas/calibracion.json,
que simular.py lee solo.

Uso: python herramientas/calibrar_sim.py [desde YYYY-MM-DD] [hasta YYYY-MM-DD]
"""
import json, os, sys, itertools, datetime as dt
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import simular as S

N = 1500
MERCADOS = {'pts': (-6, -3, 0, 3, 6), 'reb': (-3, -1, 0, 1, 3), 'ast': (-3, -1, 0, 1, 3), 'pra': (-8, -4, 0, 4, 8)}


def valor(g, mk):
    return sum(g[s] for s in S.COMBOS[mk]) if mk in S.COMBOS else g[mk]


def preparar(D, desde, hasta):
    logs = [dict(zip(D['cols'], r)) for r in D['logs'] if r]
    temp = D['temporada']
    dias = sorted({g['date'] for g in logs if g['type'] == 'REG' and g['season'] == temp and desde <= g['date'] <= hasta})
    casos = []
    for dia in dias:
        ctx = S.Contexto(logs, temp, dia, D['jugadores'])
        rows = [g for g in logs if g['date'] == dia and g['type'] == 'REG']
        porg = {}
        for g in rows:
            porg.setdefault(g['gid'], []).append(g)
        for gid, rs in porg.items():
            teams = {g['team']: g['home'] for g in rs}
            if len(teams) != 2:
                continue
            H = [t for t, h in teams.items() if h == 1]
            A = [t for t, h in teams.items() if h != 1]
            if not H or not A:
                continue
            disp = {t: {g['pid'] for g in rs if g['team'] == t and (g['min'] or 0) > 0} for t in teams}
            realj = {g['pid']: g for g in rs if (g['min'] or 0) > 0}
            casos.append((ctx, H[0], A[0], disp, realj))
    return casos


def evaluar(casos, seed=1):
    rng = np.random.default_rng(seed)
    pr, ys, hr = [], [], []
    nada = lambda pid: False
    for ctx, H, A, disp, realj in casos:
        g = S.simular_partido(ctx, H, A, None, rng, N, nada, nada, disponibles=disp)
        for j in g['jug']:
            r = realj.get(j['id'])
            if not r:
                continue
            ult = [x for x in ctx.porJug.get(j['id'], [])][:10]
            for mk, offs in MERCADOS.items():
                base = int(j['m'][mk])
                c = j['c'][mk]
                v = valor(r, mk)
                for o in offs:
                    line = base + o + 0.5
                    if line < 0.5:
                        continue
                    k = int(line) + 1
                    p = c[k] / 1000 if k < len(c) else 0.0
                    pr.append(p)
                    ys.append(1.0 if v > line else 0.0)
                    hr.append(sum(1 for x in ult if valor(x, mk) > line) / len(ult) if ult else 0.5)
    return np.array(pr), np.array(ys), np.array(hr)


def resumen(p, y):
    brier = float(np.mean((p - y) ** 2))
    bins = []
    for lo in np.arange(0, 1.0, 0.1):
        m = (p >= lo) & (p < lo + 0.1)
        if m.sum() >= 30:
            bins.append({'chance': f'{int(lo*100)}-{int(lo*100)+10}%', 'casos': int(m.sum()),
                         'dijo': round(float(p[m].mean()) * 100, 1), 'salio': round(float(y[m].mean()) * 100, 1)})
    return brier, bins


def main():
    desde = sys.argv[1] if len(sys.argv) > 1 else '2026-11-25'
    hasta = sys.argv[2] if len(sys.argv) > 2 else (dt.date.today() - dt.timedelta(days=1)).isoformat()
    S.MAPA = None   # se calibra sobre las probabilidades crudas
    D = S.leer_js(os.path.join(S.RAIZ, 'data', 'datos.js'))
    casos = preparar(D, desde, hasta)
    print(f'{len(casos)} partidos del {desde} al {hasta}')
    base = json.loads(json.dumps(S.P))
    mejores = []
    grilla = {'fmul': (1.0,), 'ruido_min': (3.2, 4.5), 'escala': (1.0,), 'p_corte': (0.0,)}
    for fmul, rm, esc, pc in itertools.product(grilla['fmul'], grilla['ruido_min'], grilla['escala'], grilla['p_corte']):
        S.P['p_corte'] = pc
        S.P['forma'] = {k: v * fmul for k, v in base['forma'].items()}
        S.P['ruido_min'] = rm
        S.P['escala'] = esc
        p, y, hr = evaluar(casos)
        b, _ = resumen(p, y)
        mejores.append((b, fmul, rm, esc, pc))
        print(f'  forma x{fmul:<4} ruido_min {rm:<4} escala {esc:<5} corte {pc:<5} Brier {b:.4f}')
    mejores.sort()
    b, fmul, rm, esc, pc = mejores[0]
    S.P['p_corte'] = pc
    S.P['forma'] = {k: round(v * fmul, 2) for k, v in base['forma'].items()}
    S.P['ruido_min'] = rm
    S.P['escala'] = esc
    p, y, hr = evaluar(casos, seed=2)
    b, bins = resumen(p, y)
    # mapa de corrección: lo que dijo -> lo que salió (en tramos de 5%, sin bajar nunca)
    xs, ys_ = [0.0], [0.0]
    for lo in np.arange(0, 1.0, 0.05):
        m = (p >= lo) & (p < lo + 0.05)
        if m.sum() >= 40:
            xs.append(float(p[m].mean())); ys_.append(float(y[m].mean()))
    ys_ = list(np.maximum.accumulate(ys_))
    xs.append(1.0); ys_.append(max(ys_[-1], min(0.99, ys_[-1] + 0.03)))
    mapa = [[round(a, 4), round(b2, 4)] for a, b2 in zip(xs, ys_)]
    pc_ = np.interp(p, xs, ys_)
    bc, bins_c = resumen(pc_, y)
    print(f'Con el mapa de corrección: Brier {bc:.4f}')
    for x in bins_c:
        print('   ', x)
    bh, _ = resumen(np.clip(hr, 0.03, 0.97), y)
    print(f'Elegido: forma x{fmul}, ruido_min {rm}, escala {esc}, corte {pc}. Brier simulador {b:.4f} vs últimos 10 {bh:.4f}')
    for x in bins:
        print('   ', x)
    out = {'mapa': mapa, 'parametros': {'forma': S.P['forma'], 'ruido_min': rm, 'escala': esc, 'p_corte': pc},
           'resumen': {'desde': desde, 'hasta': hasta, 'partidos': len(casos), 'casos': int(len(p)),
                       'brier': round(b, 4), 'brier_corregido': round(bc, 4), 'brier_ult10': round(bh, 4), 'tabla': bins_c,
                       'fecha': dt.date.today().isoformat()}}
    with open(os.path.join(S.RAIZ, 'herramientas', 'calibracion.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('Guardado en herramientas/calibracion.json')


if __name__ == '__main__':
    main()
