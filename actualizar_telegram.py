"""Lee el canal público de Telegram @nba_injurynews (t.me/s/...) y guarda los avisos
de las últimas 48 horas en data/telegram.js, ya interpretados: jugador, estado y día.

Estados: out, doubtful, questionable, probable, juega (off the injury report / available / will play).
El simulador los usa por encima del parte oficial, porque llegan antes.
"""
import html
import json
import re
import unicodedata
import urllib.request
import datetime as dt

CANAL = 'nba_injurynews'
URL = 'https://t.me/s/' + CANAL
HORAS = 48


def norm(t):
    t = unicodedata.normalize('NFD', t or '').encode('ascii', 'ignore').decode().lower()
    t = re.sub(r'[^a-z ]', ' ', t)
    t = re.sub(r'\b(jr|sr|ii|iii|iv)\b', ' ', t)
    return re.sub(r'\s+', ' ', t).strip()


def bajar(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (LaFija)'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode('utf-8', 'ignore')


def mensajes(pagina):
    out = []
    for bloque in re.split(r'<div class="tgme_widget_message_wrap', pagina)[1:]:
        m_id = re.search(r'data-post="[^/]+/(\d+)"', bloque)
        m_tx = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', bloque, re.S)
        m_t = re.search(r'<time datetime="([^"]+)"', bloque)
        if not (m_id and m_tx and m_t):
            continue
        tx = re.sub(r'<br\s*/?>', '\n', m_tx.group(1))
        tx = html.unescape(re.sub(r'<[^>]+>', '', tx)).strip()
        out.append({'id': int(m_id.group(1)), 'utc': m_t.group(1), 'txt': tx})
    return out


DIAS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']


def interpretar(tx):
    """Devuelve (nombre, estado, dia) o None."""
    linea = tx.split('\n')[0]
    linea = re.sub(r'#', '', linea)
    linea = re.sub(r'^\W*(?:[A-Z][a-z]+):\s+(?=[A-Z])', '', linea)   # "Splitter: Caleb Wilson ..." (lo dijo el técnico)
    m = re.match(r'^\W*([A-Z][\w\.\'\- ]+?)\s*\(([^)]*)\)\s*[-–:]\s*(.+)$', linea)
    if not m:
        return None
    nombre, resto = m.group(1).strip(), m.group(3).lower()
    if re.search(r'off the (injury )?report|\bavailable\b|will play|cleared to play|will return|returns?\b|good to go|active', resto):
        est = 'juega'
    elif 'doubtful' in resto:
        est = 'doubtful'
    elif 'questionable' in resto or 'game-time' in resto or 'gtd' in resto:
        est = 'questionable'
    elif 'probable' in resto:
        est = 'probable'
    elif re.search(r'\bout\b|ruled out|will not play|won\'t play|inactive|suspended', resto):
        est = 'out'
    else:
        return None
    dia = next((d for d in DIAS if d in resto), None)
    return nombre, est, dia


def main():
    J = {}
    try:
        t = open('data/datos.js', encoding='utf-8').read().split('=', 1)[1]
        datos, _ = json.JSONDecoder().raw_decode(t.strip())
        for pid, v in datos.get('jugadores', {}).items():
            J.setdefault(norm(v.get('n')), pid)
    except Exception as e:
        print('sin datos.js:', e)

    todos, url = [], URL
    for _ in range(3):  # hasta ~60 mensajes hacia atrás
        try:
            ms = mensajes(bajar(url))
        except Exception as e:
            print('no se pudo leer el canal:', e)
            break
        if not ms:
            break
        todos += ms
        url = URL + '?before=' + str(min(m['id'] for m in ms))
    limite = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=HORAS)
    vistos, avisos = set(), []
    for m in sorted(todos, key=lambda m: m['id']):
        if m['id'] in vistos:
            continue
        vistos.add(m['id'])
        try:
            cuando = dt.datetime.fromisoformat(m['utc'])
        except Exception:
            continue
        if cuando < limite:
            continue
        r = interpretar(m['txt'])
        a = {'id': m['id'], 'utc': cuando.astimezone(dt.timezone.utc).isoformat(timespec='minutes'),
             'txt': m['txt'].split('\n')[0][:220]}
        if r:
            a.update({'n': r[0], 'pid': J.get(norm(r[0])), 'est': r[1], 'dia': r[2]})
        avisos.append(a)
    sal = {'canal': CANAL, 'generado': dt.datetime.now(dt.timezone.utc).isoformat(timespec='minutes'), 'avisos': avisos}
    with open('data/telegram.js', 'w', encoding='utf-8') as f:
        f.write('window.TG=' + json.dumps(sal, ensure_ascii=False) + ';')
    ok = sum(1 for a in avisos if a.get('pid'))
    print(f'Telegram: {len(avisos)} avisos en {HORAS} h, {ok} con jugador identificado')


if __name__ == '__main__':
    main()
