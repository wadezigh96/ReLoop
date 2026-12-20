# ReLoop MCP server

ReLoop ships a standard **stdio MCP server** (`mcp_server.py`, Python
standard library only — nothing to install). Any MCP client can call:

| Tool | What it does |
|---|---|
| `analyze_pile_photo` | Photo path **or** base64 → items + routes (Nemotron vision on Nebius Token Factory) |
| `route_items` | Detected items + verification answers → routes |
| `draft_listing` | One sell/donate item → listing draft (refuses hazardous) |
| `deposit_card` | Recycle items + user-entered weights → waste-bank card |

Every response carries `mode`: `live`, `demo` (recorded result, no key
set), `rules`, or `draft`. Hazardous routing is sticky — verification
answers can never downgrade a hazardous item to sell/donate.

## Key handling

Live analysis reads `NEBIUS_API_KEY` from the server process
environment only. Create a key at tokenfactory.nebius.com → API keys.
Never paste the key into chat or commit it. Without a key the server
still runs and `analyze_pile_photo` returns the labelled demo.

Optional hardening: set `RELOOP_ALLOWED_PHOTO_DIRS` (OS path-separator
joined) to restrict `photo_path` to those directories. Photos are
capped at 8 MB and checked by magic bytes.

Replace `/path/to/reloop` below with your clone path.

## Claude Desktop

Settings → Developer → Edit Config (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "reloop": {
      "command": "python3",
      "args": ["/path/to/reloop/mcp_server.py"],
      "env": { "NEBIUS_API_KEY": "your-key-here" }
    }
  }
}
```

Restart Claude Desktop, then ask: *"Use reloop to analyze this pile
photo: /path/to/pile.jpg"*.

## Claude Code

```bash
claude mcp add reloop -e NEBIUS_API_KEY="$NEBIUS_API_KEY" -- \
  python3 /path/to/reloop/mcp_server.py
```

Or commit a project `.mcp.json`:

```json
{
  "mcpServers": {
    "reloop": {
      "command": "python3",
      "args": ["./mcp_server.py"],
      "env": { "NEBIUS_API_KEY": "${NEBIUS_API_KEY}" }
    }
  }
}
```

## Grok (Grok Build CLI)

```bash
grok mcp add reloop -e NEBIUS_API_KEY="$NEBIUS_API_KEY" -- \
  python3 /path/to/reloop/mcp_server.py
grok mcp doctor reloop
```

Or in `~/.grok/config.toml` (Grok expands `${VAR}` in env values, so
the secret stays in your environment):

```toml
[mcp_servers.reloop]
command = "python3"
args = ["/path/to/reloop/mcp_server.py"]
env = { NEBIUS_API_KEY = "${NEBIUS_API_KEY}" }
tool_timeout_sec = 180
```

## Codex

```bash
codex mcp add reloop --env NEBIUS_API_KEY="$NEBIUS_API_KEY" -- \
  python3 /path/to/reloop/mcp_server.py
codex mcp list
```

Or in `~/.codex/config.toml` (`env_vars` forwards the variable from
your environment so the secret never lands in the file):

```toml
[mcp_servers.reloop]
command = "python3"
args = ["/path/to/reloop/mcp_server.py"]
env_vars = ["NEBIUS_API_KEY"]
startup_timeout_sec = 20
```

## Muse agent

Inside Muse, the Nebius key lives in the Secure Vault connector
(`custom.nebius-token-factory`), never in a file. Register ReLoop as a
custom MCP connector pointing at the stdio server, or run it from a
task with the connector surrogate:

```bash
RELOOP_CONNECTOR=1 python3 /path/to/reloop/mcp_server.py
```

With `RELOOP_CONNECTOR=1` and no `NEBIUS_API_KEY`, live calls go
through the Secure Vault surrogate for `api.tokenfactory.nebius.com`.
Outside Muse that variable does nothing useful — use
`NEBIUS_API_KEY` there.

## Smoke test (no client needed)

```bash
printf '%s\n%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  | python3 mcp_server.py
```
