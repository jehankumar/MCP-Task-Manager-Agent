"""MCP client + Groq agent. Tools are discovered from the MCP server at runtime (nothing hard-coded);
any non-read-only / destructive tool call must be confirmed by the user before it runs."""
import os
import sys
import json
import traceback
import asyncio
from datetime import date

from dotenv import load_dotenv
from groq import Groq
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
if not GROQ_API_KEY:
    raise RuntimeError("GROQ_API_KEY is missing. Add it to your .env file.")

MODEL = os.getenv("MODEL", "openai/gpt-oss-120b")
HERE = os.path.dirname(os.path.abspath(__file__))
groq = Groq(api_key=GROQ_API_KEY)

# Used ONLY when the MCP server declares no annotations for a tool.
FALLBACK_GATED = {"update_task", "delete_task"}

pending_action = None   # [{"tool", "input"}] waiting for the user's confirmation
chat_history = []       # recent plain-text turns, so follow-ups like "delete it" work


def server_parameters():
    return StdioServerParameters(command=sys.executable,
                                 args=[os.path.join(HERE, "server.py")], cwd=HERE,
                                 env=dict(os.environ))


def extract_mcp_result(result):
    data = getattr(result, "structuredContent", None)
    if data:
        return data["result"] if list(data) == ["result"] else data
    out = []
    for item in getattr(result, "content", []):
        if hasattr(item, "text"):
            try:
                out.append(json.loads(item.text))
            except Exception:
                out.append(item.text)
    return out[0] if len(out) == 1 else out


def convert_tools(mcp_tools):
    return [{"type": "function",
             "function": {"name": t.name, "description": t.description or "",
                          "parameters": t.inputSchema}} for t in mcp_tools]


def needs_confirmation(name, tools_by_name):
    """Decided from MCP annotations; unknown tools fail safe (confirm)."""
    tool = tools_by_name.get(name)
    if tool is None:
        return True
    ann = tool.annotations
    if ann is None:
        return name in FALLBACK_GATED
    if ann.readOnlyHint:
        return False
    return ann.destructiveHint is not False


async def run_tool(session, name, args):
    try:
        r = await session.call_tool(name, args)
        result = extract_mcp_result(r)
        if r.isError and not result:
            result = "The tool returned an error with no message."
        if r.isError:
            print(f"[tool error] {name} {args} -> {result}", file=sys.stderr)
        return {"tool": name, "input": args, "result": result, "success": not r.isError}
    except BaseException as e:  # noqa: BLE001
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        traceback.print_exc()
        return {"tool": name, "input": args,
                "result": f"{type(e).__name__}: {e}".strip() + " (MCP server stopped or crashed; see the terminal running app.py)",
                "success": False}


def llm_call(messages, tools):
    """One model call with guards against runaway/looping output."""
    kwargs = dict(model=MODEL, messages=messages, tools=tools, tool_choice="auto",
                  temperature=0.2, max_tokens=1200)
    if "gpt-oss" in MODEL:
        kwargs["extra_body"] = {"reasoning_effort": "low"}
    return groq.chat.completions.create(**kwargs)


def is_garbled(text):
    t = text or ""
    if len(t) < 150:
        return False
    alnum = sum(ch.isalnum() for ch in t) / len(t)
    lines = [l.strip() for l in t.splitlines() if l.strip()]
    noise = sum(1 for l in lines if len(l) <= 3 or not any(c.isalnum() for c in l))
    return alnum < 0.4 or (len(lines) > 15 and noise / len(lines) > 0.5)


def clean_reply(text, tool_logs):
    """Replace a garbled model reply with a summary built from real tool results."""
    text = dedupe(text)
    if not is_garbled(text):
        return text or "Done."
    done = [f"{'✓' if x['success'] else '✗'} {x['tool']} {json.dumps(x['input'])}" for x in tool_logs]
    return ("Done. " + "; ".join(done)) if done else "Sorry, I could not produce a reply. Please try again."


def dedupe(text):
    """Some models repeat their whole reply twice; collapse that."""
    t = (text or "").strip()
    n = len(t)
    if n > 10 and n % 2 == 0 and t[: n // 2] == t[n // 2:]:
        return t[: n // 2]
    return t


def remember(user_text, assistant_text):
    chat_history.extend([{"role": "user", "content": user_text},
                         {"role": "assistant", "content": assistant_text}])
    del chat_history[:-12]


def confirmation_response(queued, message, tool_logs):
    global pending_action
    pending_action = queued
    lines = "\n".join(f"- {p['tool']}: {json.dumps(p['input'])}" for p in queued)
    remember(message, "(I proposed these changes and the user has not decided yet; do not repeat them: "
                      + "; ".join(f"{p['tool']} {json.dumps(p['input'])}" for p in queued) + ")")
    return {
        "response": "Confirmation required before performing these operations.",
        "confirmation_required": True,
        "confirmation_message": (f"The agent wants to perform {len(queued)} operation(s):\n\n"
                                 f"{lines}\n\nDo you want to continue?"),
        "tool_calls": tool_logs}


async def process_message(message):
    global pending_action
    pending_action = None
    today = date.today()

    system_prompt = f"""You are an AI task-management agent.
Today is {today.strftime('%A')}, {today.isoformat()}.
Manage tasks ONLY through the MCP tools supplied. Never invent task IDs.
Act ONLY on the user's latest message. Earlier messages are context; never continue or repeat earlier requests.
For "move all overdue tasks to Friday": call list_tasks (overdue_only=true), then call update_task for EVERY
task returned (due_date = the upcoming Friday as YYYY-MM-DD). The same applies to any bulk update or delete.
update_task/delete_task calls are queued and approved by the user afterwards: when a tool result says
"Queued", do NOT repeat that call, and continue issuing the remaining calls the request needs.
Do NOT ask for confirmation in text. Pass integers as numbers.
If a name matches several tasks and the user did not say "all", ask which one instead of guessing.
Do not claim success unless a tool result confirms it. Be concise."""

    messages = [{"role": "system", "content": system_prompt}, *chat_history,
                {"role": "user", "content": message}]
    tool_logs = []
    queued = []      # gated calls waiting for the user's approval

    async with stdio_client(server_parameters()) as streams:
        async with ClientSession(streams[0], streams[1]) as session:
            await session.initialize()
            mcp_tools = (await session.list_tools()).tools          # dynamic discovery
            tools_by_name = {t.name: t for t in mcp_tools}
            tools = convert_tools(mcp_tools)

            failed_rounds = 0
            reviewed = False
            for _ in range(25):
                resp = llm_call(messages, tools)
                msg = resp.choices[0].message

                if not msg.tool_calls:
                    if queued and not reviewed:
                        reviewed = True
                        summary = "; ".join(f"{p['tool']} {json.dumps(p['input'])}" for p in queued)
                        messages.append({"role": "assistant", "content": msg.content or "OK"})
                        messages.append({"role": "user", "content":
                            f"Review before the user approves. You queued {len(queued)} operation(s): {summary}. "
                            "Compare them with the tool results you received. If any task covered by the user's "
                            "request is missing, issue the missing calls now. If everything is covered, "
                            "reply with the single word: complete."})
                        continue
                    if queued:
                        return confirmation_response(queued, message, tool_logs)
                    text = clean_reply(msg.content, tool_logs)
                    remember(message, text)
                    return {"response": text, "tool_calls": tool_logs}

                messages.append({
                    "role": "assistant", "content": msg.content or "",
                    "tool_calls": [{"id": tc.id, "type": "function",
                                    "function": {"name": tc.function.name,
                                                 "arguments": tc.function.arguments}}
                                   for tc in msg.tool_calls]})

                round_logs = []
                for tc in msg.tool_calls:
                    name = tc.function.name
                    try:
                        args = json.loads(tc.function.arguments or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    if needs_confirmation(name, tools_by_name):
                        item = {"tool": name, "input": args}
                        if item not in queued:
                            queued.append(item)
                        messages.append({"role": "tool", "tool_call_id": tc.id, "content":
                                         "Queued: awaiting the user's approval, NOT executed yet. "
                                         "Do not repeat it. Continue with any remaining operations, "
                                         "then reply briefly."})
                        continue
                    log = await run_tool(session, name, args)
                    tool_logs.append(log)
                    round_logs.append(log)
                    content = log["result"] if log["success"] else {"error": log["result"]}
                    messages.append({"role": "tool", "tool_call_id": tc.id,
                                     "content": json.dumps(content, default=str)})

                if round_logs:
                    failed_rounds = failed_rounds + 1 if not any(x["success"] for x in round_logs) else 0
                    if failed_rounds >= 2:
                        return {"response": f"The tool keeps failing, so I stopped. Error: {round_logs[-1]['result']}",
                                "tool_calls": tool_logs}

    if queued:
        return confirmation_response(queued, message, tool_logs)
    return {"response": "The agent could not complete the request.", "tool_calls": tool_logs}


async def execute_pending_action():
    global pending_action
    if not pending_action:
        return {"response": "There is no pending action.", "tool_calls": []}
    actions, pending_action = pending_action, None
    tool_logs = []

    async with stdio_client(server_parameters()) as streams:
        async with ClientSession(streams[0], streams[1]) as session:
            await session.initialize()
            available = {t.name for t in (await session.list_tools()).tools}
            for a in actions:
                if a["tool"] not in available:
                    tool_logs.append({"tool": a["tool"], "input": a["input"],
                                      "result": "Tool not found.", "success": False})
                else:
                    tool_logs.append(await run_tool(session, a["tool"], a["input"]))

    ok = sum(1 for x in tool_logs if x["success"])
    failed = len(tool_logs) - ok
    text = (f"Completed {ok} operation(s) successfully." if not failed
            else f"Completed {ok} operation(s). {failed} operation(s) failed.")
    done = "; ".join(f"{x['tool']} {json.dumps(x['input'])} -> {'ok' if x['success'] else 'failed'}" for x in tool_logs)
    remember("(the user approved the proposed changes)", f"{text} Executed: {done}")
    return {"response": text, "tool_calls": tool_logs}


def cancel_pending_action():
    global pending_action
    pending_action = None
    remember("(rejected pending operations)", "Action cancelled.")
    return {"response": "Action cancelled.", "tool_calls": []}