#!/bin/bash
# Arma la carpeta que se publica (Cloudflare la ejecuta en cada actualización)
set -e
rm -rf web && mkdir -p web/data
cp index.html web/
cp data/datos.js web/data/
[ -f data/cuotas.js ] && cp data/cuotas.js web/data/ || true
[ -f data/roto.js ] && cp data/roto.js web/data/ || true
[ -f data/trk.js ] && cp data/trk.js web/data/ || true
[ -f data/lol.js ] && cp data/lol.js web/data/ || true
[ -f data/sim.js ] && cp data/sim.js web/data/ || true
[ -f data/telegram.js ] && cp data/telegram.js web/data/ || true
