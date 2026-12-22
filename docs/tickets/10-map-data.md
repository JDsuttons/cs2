# 10 Map data and coordinate transform

Blocked by: 04

## Do

- `ingest/maps/*.json`: per map, `pos_x`, `pos_y`, `scale`, and for two-level maps the height that splits upper and lower. Take values from CS2's overview files (`resource/overviews/<map>.txt` in the game's VPKs, readable with Source 2 Viewer) or a source with a compatible licence; record the source in the file.
- `uv run cs2 maps fetch` copies radar images from a local CS2 install, or a documented download, into `data/maps/`. Never commit images.
- Transform: `px = (X - pos_x) / scale`, `py = (pos_y - Y) / scale`.
- A check script that draws every live position of a match onto its radar image.

## Done when

The check image for one match on each map in `demos/` (Ancient, Anubis, Dust2, Inferno, Mirage, Nuke, Train) shows positions on walkable floor only, with Nuke split by level. Save the images to `data/maps/checks/` and look at them.
