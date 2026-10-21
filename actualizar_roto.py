"""Formaciones del día y noticias de jugadores (uso personal). Genera data/roto.js."""
import json, os, re, html
from datetime import datetime, timedelta, timezone
import requests
from bs4 import BeautifulSoup

H = {"user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
     "accept-language": "en-US,en;q=0.9"}
BASE = "https://www.rotoballer.com"
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
SALIDA = os.path.join(DATA, "roto.js")
ET = timezone(timedelta(hours=-4))


def previo():
    try:
        t = open(SALIDA, encoding="utf-8").read().strip()
        return json.loads(t[t.index("=") + 1:].rstrip(";"))
    except Exception:  # noqa
        return {}


def formaciones(fecha):
    r = requests.get(f"{BASE}/wp-json/rb/v1/nba-lineups", params={"date": fecha}, headers=H, timeout=30)
    r.raise_for_status()
    js = r.json()
    juegos = []
    for g in js.get("games", []):
        lados = {}
        for lado in ("away", "home"):
            s = g.get(lado) or {}
            card = s.get("card") or {}
            lados[lado] = {
                "t": s.get("team"), "n": s.get("teamName"),
                "st": card.get("status") or "none",
                "cambios": len(card.get("changes") or []),
                "j": [{"n": p.get("name"), "pos": p.get("pos"), "inj": (p.get("inj") or {}).get("status") if isinstance(p.get("inj"), dict) else p.get("inj")}
                      for p in card.get("starters") or []],
            }
        juegos.append({"tip": g.get("tip"), "estado": g.get("status"), **lados})
    return juegos


def noticias():
    r = requests.get(f"{BASE}/player-news", params={"sport": "nba"}, headers=H, timeout=30)
    r.raise_for_status()
    s = BeautifulSoup(r.text, "html.parser")
    out = []
    for e in s.select(".newsdeskContentEntry"):
        tw = e.select_one('a.share[href*="twitter.com"]')
        url = titulo = ""
        if tw:
            m = re.search(r"url=([^&]+)&(?:amp;)?text=([^&]+)", html.unescape(tw["href"]))
            if m:
                url, titulo = m.group(1), m.group(2).replace("+", " ")
        ts = e.select_one(".post-time")
        ts = int(ts["data-timestamp"]) if ts is not None and ts.get("data-timestamp", "").isdigit() else 0
        fuente = e.select_one(".newsSource a")
        fuente = fuente.get_text(strip=True) if fuente is not None else ""
        jugadores = [re.sub(r"\s+", " ", a.get_text()).strip() for a in e.select("a.rbPlayer")]
        for x in e.select("style,script,svg,.shareBox,.newsByline,.newsSource,.post-time,a.google-preferences-button"):
            x.decompose()
        texto = re.sub(r"\s+", " ", e.get_text(" ")).strip()
        texto = re.sub(r"\s+([,.;:)'])", r"\1", texto)
        if not texto:
            continue
        out.append({"id": url.rstrip("/").split("/")[-1] if url else texto[:40], "ts": ts,
                    "titulo": titulo, "texto": texto[:1200], "jug": jugadores[:4], "url": url,
                    "fuente": fuente})
    return out


def main():
    viejo = previo()
    hoy = datetime.now(ET).date()
    lineups = {}
    for d in (hoy, hoy + timedelta(days=1)):
        f = d.isoformat()
        try:
            lineups[f] = formaciones(f)
        except Exception as ex:  # noqa
            print("formaciones", f, "fallo:", ex)
            lineups[f] = (viejo.get("lineups") or {}).get(f, [])
    try:
        nuevas = noticias()
    except Exception as ex:  # noqa
        print("noticias fallo:", ex)
        nuevas = []
    todas = {n["id"]: n for n in (viejo.get("noticias") or [])}
    for n in nuevas:
        todas[n["id"]] = n
    lista = sorted(todas.values(), key=lambda n: -n["ts"])[:80]
    salida = {"generado": datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%d %H:%M"), "lineups": lineups, "noticias": lista}
    with open(SALIDA, "w", encoding="utf-8") as fh:
        fh.write("window.ROTO = " + json.dumps(salida, ensure_ascii=False, separators=(",", ":")) + ";")
    print(f"Formaciones: {sum(len(v) for v in lineups.values())} partidos | noticias: {len(nuevas)} nuevas, {len(lista)} guardadas")


if __name__ == "__main__":
    main()
