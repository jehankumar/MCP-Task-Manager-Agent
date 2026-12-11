# MCP Task-Manager Server + AI Agent Client

A web chat app whose AI agent (Groq) manages tasks **only** through a Model Context Protocol (MCP) server.

```
Browser (templates/index.html)
   │  fetch /chat, /confirm
Flask (app.py)
   │
agent.py ── MCP client (stdio) ──► server.py (official MCP SDK / FastMCP) ──► database.py ──► tasks.db (SQLite)
   │
Groq LLM (tool calling)
```

## Features
- **MCP server** (`server.py`) exposing `create_task`, `list_tasks`, `update_task`, `delete_task`.
- **SQLite** storage (`database.py`) and **typed input/output schemas** (`models.py`: enums for priority/status,
  `YYYY-MM-DD` date pattern, title length limits). Invalid input is rejected by the server.
- **No hard-coded tool list:** `agent.py` calls `list_tools()` on every connection and passes the discovered
  names/schemas to the model.
- **Natural-language requests**, e.g. "move all overdue tasks to Friday" (list overdue -> one update per task).
- **Confirmation gate:** every update/delete (even a single one) pauses and shows Approve/Reject in the UI. The decision
  comes from the server's MCP annotations (`readOnlyHint` / `destructiveHint`); unknown tools default to "confirm".
  Rejecting leaves data untouched.
- **Transparent UI:** each tool call (name, input, result, success/failure) is displayed in the chat.

## Setup
Python 3.10+.
```bash
pip install -r Requirements.txt
```
Create a `.env` file (see `.env.example`):
```
GROQ_API_KEY=your_groq_key
```
> `mcp` is pinned to `<2` because mcp 2.x renamed `FastMCP`. Do not upgrade without porting `server.py`.

## Run
```bash
python app.py
```
Open http://127.0.0.1:5000. Optional env vars: `MODEL` (default `openai/gpt-oss-120b`), `TASKS_DB`.

Inspect the MCP server on its own: `npx @modelcontextprotocol/inspector python server.py`

## Demo script
1. `Create a task: submit report, due 2026-10-01, high priority` -> `create_task` runs immediately.
2. `Create a task: book venue, due 2026-10-03`, then `Show my tasks` -> `list_tasks`.
3. `Move all overdue tasks to Friday` -> `list_tasks`, then a **confirmation card** listing every `update_task`. Approve.
4. `Delete the submit report task` -> confirmation card. Reject -> task survives. (Approve -> deleted.)

## Files
| File | Purpose |
|---|---|
| `server.py` | MCP server and tool definitions |
| `database.py` | SQLite access |
| `models.py` | Typed schemas |
| `agent.py` | MCP client, Groq agent loop, confirmation logic |
| `app.py` | Flask routes `/`, `/chat`, `/confirm` |
| `templates/index.html` | Chat UI |

(`client.py` from the earlier layout is no longer needed; its role is in `agent.py`.)

## Limitations
Single-user (one global pending action and chat history); stdio transport; no authentication.