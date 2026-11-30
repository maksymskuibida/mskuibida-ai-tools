# VectorCraft, live

The client watches the canvas while you draw. You drive the app through its MCP server, which connects to the running app's control port.

## Setup (once per machine)

1. **Start the app with its control port** before the Claude session starts: `open -a VectorCraft --args --control <port>`, where the port comes from `SETTINGS get vectorcraft.port` (default 7979).
2. **Pin the MCP server to the live app** in `~/.claude.json`: `"vectorcraft": {"type": "stdio", "command": "<home>/.local/bin/vectorcraft-cli", "args": ["mcp", "--connect", "127.0.0.1:<port>"]}`.
   - With `--headless` instead, it runs a hidden copy, and the client sees nothing.
   - Keep a separate `vectorcraft-headless` entry for work without a window.
   - Ask the client before editing their config, and back it up first.
3. **Check the connection:** call `inspect_ui`. If it fails, or says headless, the session started before the app or the config is not pinned:
   - Ask the client to start the app and restart the session.
   - Meanwhile use the fallback bridge, which calls one tool against the live app: `python3 SCRIPTS/vc.py --data "${CLAUDE_PLUGIN_DATA}" TOOL '{json args}' [--img out.png]`.

## Drawing

- **Place, don't draw:** build the SVG in Python and place it with `file.place` (`dataBase64`), one artboard per option. Gradients and complex paths survive this, while hand-driven `draw_path` calls are slow and lose detail.
- **Name artboards** `R{n}-{k} · description`. A known naming bug renames artboards when many are created at once, so pass the round's prefix as a parameter and check the names with `inspect_document` after placing.
- **Scale proportionally** in `setBounds`: never set width and height on their own.
- **Archive each round:** `save_file` to the studio file, plus a copy to `source/R{n}.vectorcraft`.
- **Screenshots** for yourself: `screenshot` with `window: true` shows what the client sees.
- **Exports** go through your own `render.py` from the SVG source, not the app. The SVG is the source of truth.

## Etiquette

- The client watches live, so clear old rounds off the visible area, or move them aside, before placing a new one.
- Never close or reset the client's document without asking.
