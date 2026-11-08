# Proceso de análisis de apuestas (para Claude)

Leer esto al empezar un chat nuevo de apuestas. Las reglas de Exequiel también están en engram (proyecto system32, topic la-fija).

## 1. Datos
- `git pull` del repo (La-Fija). Datos en `data/`: datos.js (logs, jugadores, lesiones, calendario), trk.js (potenciales {fecha:{pid:[astPot,rebDisputables]}}), roto.js (formaciones), lol.js.
- La PC de Exequiel sube trk.js (13:45) y roto.js (cada 30 min) solo.

## 2. Líneas de Stake (pestaña del navegador integrado en stake1017.com)
JS en la página (salida grande: agregar `'x'.repeat(200000)` y leer el archivo guardado):
```js
const q=async(query,variables)=>{const r=await fetch('/_api/v1/graphql',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({query,variables})});return await r.json();};
const t=await q('query{slugTournament(sport:"basketball",category:"usa",tournament:"nba"){fixtureList(type:upcoming,limit:25){slug}}}',{});
// por partido:
q('query($f:String!){slugFixture(fixture:$f){swishGameCompetitorTeams{players{name markets(inPlay:false,statTypes:[player]){stat{name} lines{line over under}}}}}}',{f})
// ganador/total: groups(groups:["main"],status:[active]){templates{markets{name outcomes{name odds}}}}
// en vivo: inPlay:true y fixtureList(type:live)
// ver apuesta compartida por link (iid=sport:XXXX):
q('query($iid:String!){bet(iid:$iid){bet{... on SwishBet{amount outcomes{odds lineType outcome{line market{stat{name} competitor{name}}}}}}}}',{iid})
```
Armar salida `'NBA'+JSON.stringify([[jugador,stat,[[linea,over,under],...]],...])+'NBA'`.

## 3. Checklist (obligatorio antes de pasar CUALQUIER línea)
`python3 herramientas/checklist.py <archivo_tool_result> TEAM1,TEAM2 "Ausente1;Ausente2" 1.28 1.75`
Muestra: aciertos temporada, % año pasado, ranking del rival (1 = el que más permite), split sin ausentes, potenciales, últimos 2 vs rival, minutos.
Además revisar a mano:
- Bajas (incluidas Day-To-Day) y que el partido siga en Stake.
- NUNCA under de un jugador que gana uso por una baja (errores: Daniels sin J. Johnson, Wagner sin Bane).
- NUNCA under de asistencias si las potenciales superan bastante la línea.
- Unders: cuidado en partidos parejos (alargue los rompe). Overs mejores en partidos parejos.
- Paliza (favorito <1.30): titulares juegan menos; preferir líneas bajas o unders del favorito.
- Nada de ganador de partido en combinadas. Mínimo 2 líneas por partido (regla de Stake).
- Lista negra: Wendell Carter Jr., unders de rebotes de pivotes, nada de LoL.
- Mencionar el ranking del rival en cada línea que se pase.

## 4. En vivo / resultados
Pestaña en nba.com/games y fetch de `cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json` y `.../boxscore/boxscore_{gameId}.json`. Siempre verificar en vivo, no confiar solo en lo que dice Exequiel.
Cobertura solo con la MISMA línea: cobertura = pago total / (cuota + 1).
