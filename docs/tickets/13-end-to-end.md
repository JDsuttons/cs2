# 13 Demo to replay, end to end

Blocked by: 12, 08

## Do

Design note first, then a local version: drop or upload a demo in the web app, a Python worker runs ingest and the viewer export, and the app lists the match and opens its rounds. Parsing stays server-side (see `docs/plan.md`). Write up what changes for hosting: object storage, a queue, a hosted database, retention for full-tick data, FACEIT webhook and Valve share-code sync.

## Done when

A new demo dropped into the running app appears as a playable match without running any command by hand, and the design note lists the hosting choices still to make.
