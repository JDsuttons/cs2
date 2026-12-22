# 12 2D viewer

Blocked by: 11

## Do

`web/`: Vite, React, TypeScript, Canvas 2D. Load `match.json` and a round file; draw the radar, players as dots with view cones and names, kills, bomb, smokes, fires, flashes and grenade paths as toggleable layers; interpolate between samples; play, pause, scrub, speed and round picker. Accept a `?tick=` link to open at a moment.

## Done when

One Ancient round plays smoothly at 60 frames a second in a desktop browser, players stay on the floor, and kill markers sit where the kills happened. Then every map in `demos/`.
