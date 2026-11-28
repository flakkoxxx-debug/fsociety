#!/usr/bin/env python3
# Local Coder - fully local coding assistant UI with tool use and MCP servers.
# Standard library only.
# Backends: "ollama" (Windows default, 127.0.0.1:11434) or "llamacpp"
# (llama-server from llama.cpp, OpenAI-style API, used on Android/Termux).
import itertools
import json
import os
import pathlib
import queue
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent
WORK = HERE / "workspace"
WORK.mkdir(exist_ok=True)
ROOT = WORK.resolve()
MCP_FILE = HERE / "mcp.json"
BACKEND = os.environ.get("LOCAL_CODER_BACKEND", "ollama")  # "ollama" or "llamacpp"
BASE = os.environ.get("LOCAL_CODER_URL") or (
    "http://127.0.0.1:11434" if BACKEND == "ollama" else "http://127.0.0.1:8080")
MODEL = os.environ.get("LOCAL_CODER_MODEL", "huihui_ai/qwen2.5-coder-abliterate:7b")
PORT = 8765
SYSTEM = (
    "You are a local coding assistant running offline on the user's PC. "
    "Use the tools to read, list, write and run things inside the workspace folder "
    "when it helps. Keep answers concise and put code in fenced blocks."
)


class MCPClient:
    """Minimal MCP client over stdio (newline-delimited JSON-RPC)."""

    def __init__(self, name, cfg):
        self.name = name
        exe = shutil.which(cfg["command"]) or cfg["command"]
        self.proc = subprocess.Popen(
            [exe, *cfg.get("args", [])],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={**os.environ, **cfg.get("env", {})}, text=True, encoding="utf-8", bufsize=1,
        )
        self.waiting = {}
        self.ids = itertools.count(1)
        self.lock = threading.Lock()
        threading.Thread(target=self._reader, daemon=True).start()
        self.request("initialize", {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "local-coder", "version": "1.0"},
        }, timeout=120)
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        self.tools = self.request("tools/list", {}).get("tools", [])

    def _reader(self):
        for line in self.proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            q = self.waiting.pop(msg.get("id"), None)
            if q is not None:
                q.put(msg)

    def _send(self, obj):
        with self.lock:
            self.proc.stdin.write(json.dumps(obj) + "\n")
            self.proc.stdin.flush()

    def request(self, method, params, timeout=60):
        rid = next(self.ids)
        q = queue.Queue()
        self.waiting[rid] = q
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        try:
            msg = q.get(timeout=timeout)
        except queue.Empty:
            self.waiting.pop(rid, None)
            raise RuntimeError(f"{self.name}: no reply to {method}")
        if "error" in msg:
            raise RuntimeError(f"{self.name}: {msg['error']}")
        return msg.get("result", {})

    def call(self, tool, args):
        res = self.request("tools/call", {"name": tool, "arguments": args}, timeout=300)
        text = "\n".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        return text or json.dumps(res)


MCP = {}  # exposed tool name -> (client, tool definition)


def load_mcp():
    if not MCP_FILE.exists():
        MCP_FILE.write_text(json.dumps({"mcpServers": {}}, indent=2), encoding="utf-8")
    servers = json.loads(MCP_FILE.read_text(encoding="utf-8")).get("mcpServers", {})
    for name, cfg in servers.items():
        try:
            client = MCPClient(name, cfg)
            for t in client.tools:
                MCP[f"{name}__{t['name']}"] = (client, t)
            print(f"[mcp] {name}: {len(client.tools)} tools")
        except Exception as e:
            print(f"[mcp] {name} failed: {e}")


def obj(props, required):
    return {"type": "object", "properties": props, "required": required}


BUILTIN = {
    "read_file": {"description": "Read a text file from the workspace.", "approval": False,
                  "parameters": obj({"path": {"type": "string"}}, ["path"])},
    "list_dir": {"description": "List files in a workspace folder.", "approval": False,
                 "parameters": obj({"path": {"type": "string"}}, [])},
    "write_file": {"description": "Create or overwrite a file in the workspace.", "approval": True,
                   "parameters": obj({"path": {"type": "string"}, "content": {"type": "string"}},
                                     ["path", "content"])},
    "run_command": {"description": "Run a shell command with the workspace as the working folder.",
                    "approval": True, "parameters": obj({"command": {"type": "string"}}, ["command"])},
}


def safe_path(p):
    t = (ROOT / p).resolve()
    if t != ROOT and ROOT not in t.parents:
        raise ValueError("path is outside the workspace")
    return t


def run_builtin(name, a):
    if name == "read_file":
        return safe_path(a["path"]).read_text(encoding="utf-8", errors="replace")[:200000]
    if name == "list_dir":
        folder = safe_path(a.get("path") or ".")
        return "\n".join(sorted(p.name + ("/" if p.is_dir() else "") for p in folder.iterdir())) or "(empty)"
    if name == "write_file":
        p = safe_path(a["path"])
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(a["content"], encoding="utf-8")
        return f"Wrote {a['path']} ({len(a['content'])} chars)."
    if name == "run_command":
        r = subprocess.run(a["command"], shell=True, cwd=ROOT, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120)
        return (r.stdout + r.stderr)[-20000:] + f"\n[exit code {r.returncode}]"
    raise ValueError("unknown tool")


def catalog():
    tools = [{"name": n, "description": d["description"], "parameters": d["parameters"],
              "approval": d["approval"]} for n, d in BUILTIN.items()]
    for full, (client, t) in MCP.items():
        tools.append({"name": full, "description": f"[MCP {client.name}] {t.get('description', '')}",
                      "parameters": t.get("inputSchema", {"type": "object", "properties": {}}),
                      "approval": True})
    return tools


def call_tool(name, args):
    if name in BUILTIN:
        return run_builtin(name, args)
    if name in MCP:
        client, t = MCP[name]
        return client.call(t["name"], args)
    raise ValueError(f"unknown tool {name}")


def http_json(path, payload=None, timeout=600):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(e.read().decode("utf-8", "replace"))


def to_openai(msgs):
    """Convert the UI's Ollama-style history to OpenAI chat format (llama.cpp)."""
    out, pending = [], []
    for m in msgs:
        if m["role"] == "assistant" and m.get("tool_calls"):
            calls, pending = [], []
            for i, c in enumerate(m["tool_calls"]):
                cid = f"call_{len(out)}_{i}"
                pending.append(cid)
                args = c["function"].get("arguments") or {}
                if not isinstance(args, str):
                    args = json.dumps(args)
                calls.append({"id": cid, "type": "function",
                              "function": {"name": c["function"]["name"], "arguments": args}})
            out.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": calls})
        elif m["role"] == "tool":
            cid = pending.pop(0) if pending else "call_orphan"
            out.append({"role": "tool", "tool_call_id": cid, "content": m.get("content", "")})
        else:
            out.append({"role": m["role"], "content": m.get("content", "")})
    return out


def chat(msgs, tools):
    """Return one assistant message in Ollama-style shape (arguments as dicts)."""
    if BACKEND == "llamacpp":
        resp = http_json("/v1/chat/completions", {"messages": to_openai(msgs), "tools": tools,
                                                  "stream": False, "temperature": 0.2})
        m = resp["choices"][0]["message"]
        calls = []
        for c in m.get("tool_calls") or []:
            f = c.get("function", {})
            raw = f.get("arguments") or "{}"
            try:
                args = json.loads(raw) if isinstance(raw, str) else raw
            except ValueError:
                args = {"_raw": raw}
            calls.append({"function": {"name": f.get("name", ""), "arguments": args}})
        out = {"role": "assistant", "content": m.get("content") or ""}
        if calls:
            out["tool_calls"] = calls
        return out
    resp = http_json("/api/chat", {"model": MODEL, "messages": msgs, "tools": tools, "stream": False})
    return resp["message"]


def backend_up():
    try:
        http_json("/api/tags" if BACKEND == "ollama" else "/health", timeout=5)
        return True
    except Exception:
        return False


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        elif self.path == "/api/tools":
            self._send(200, {"tools": catalog(), "model": MODEL})
        elif self.path == "/api/status":
            self._send(200, {"ollama": backend_up(), "backend": BACKEND})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        try:
            if self.path == "/api/chat":
                msgs = [{"role": "system", "content": SYSTEM}] + body["messages"]
                tools = [{"type": "function", "function": {"name": t["name"],
                          "description": t["description"], "parameters": t["parameters"]}}
                         for t in catalog()]
                self._send(200, {"message": chat(msgs, tools)})
            elif self.path == "/api/tool":
                result = call_tool(body["name"], body.get("arguments") or {})
                self._send(200, {"result": str(result)})
            else:
                self._send(404, {"error": "not found"})
        except Exception as e:
            self._send(500, {"error": str(e)})


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Local Coder</title>
<style>
*{box-sizing:border-box}
body{margin:0;height:100vh;display:flex;font-family:system-ui,Segoe UI,sans-serif;background:#0f1115;color:#e6e6e6}
#side{width:250px;background:#171a21;border-right:1px solid #2a2f3a;padding:16px;overflow:auto}
#side h3{margin:0 0 8px}
#main{flex:1;display:flex;flex-direction:column;min-width:0}
#chat{flex:1;overflow:auto;padding:20px}
.msg{max-width:900px;margin:0 auto 12px;padding:12px 14px;border-radius:10px;background:#1c2029;white-space:pre-wrap;word-break:break-word;line-height:1.45}
.user{background:#1f3a5f}
.tool{background:#1f2b1c;font:13px ui-monospace,Consolas,monospace}
.ask{border:1px solid #d9a441}
#bar{display:flex;gap:8px;padding:12px;border-top:1px solid #2a2f3a}
textarea{flex:1;height:58px;resize:none;background:#171a21;color:#e6e6e6;border:1px solid #2a2f3a;border-radius:8px;padding:10px;font:inherit}
button{background:#3b6ea5;color:#fff;border:0;border-radius:8px;padding:0 16px;cursor:pointer;font:inherit}
button.alt{background:#3a3f4b}
.tag{font-size:11px;background:#2a2f3a;border-radius:6px;padding:1px 6px;margin-left:6px}
.row{margin-top:8px;display:flex;gap:8px}
#tools div{padding:3px 0;font-size:14px}
@media (max-width:700px){#side{display:none}}
</style></head>
<body>
<div id="side">
  <h3>Local Coder</h3>
  <div id="status">Checking Ollama...</div>
  <p><label><input type="checkbox" id="auto"> Auto-approve writes and commands</label></p>
  <h4>Tools (built-in + MCP)</h4>
  <div id="tools"></div>
  <p><button class="alt" id="clear">New chat</button></p>
</div>
<div id="main">
  <div id="chat"></div>
  <div id="bar">
    <textarea id="input" placeholder="Ask for code, or ask it to read or write files in the workspace"></textarea>
    <button id="send">Send</button>
  </div>
</div>
<script>
const chat = document.getElementById('chat');
const input = document.getElementById('input');
const sendBtn = document.getElementById('send');
let history = [], catalog = [], busy = false;

function add(cls, text) {
  const d = document.createElement('div');
  d.className = 'msg ' + cls;
  d.textContent = text;
  chat.appendChild(d);
  chat.scrollTop = chat.scrollHeight;
  return d;
}
async function api(path, body) {
  const opts = body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {};
  const r = await fetch(path, opts);
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
function askApproval(call, args) {
  return new Promise(resolve => {
    const d = add('ask', 'Model wants to run: ' + call.function.name + '\n' + JSON.stringify(args, null, 2));
    const row = document.createElement('div');
    row.className = 'row';
    const yes = document.createElement('button'); yes.textContent = 'Approve';
    const no = document.createElement('button'); no.textContent = 'Deny'; no.className = 'alt';
    const done = ok => { row.remove(); resolve(ok); };
    yes.onclick = () => done(true); no.onclick = () => done(false);
    row.append(yes, no); d.appendChild(row);
  });
}
async function send() {
  const text = input.value.trim();
  if (!text || busy) return;
  busy = true; sendBtn.disabled = true; input.value = '';
  add('user', text);
  history.push({role: 'user', content: text});
  try {
    for (let step = 0; step < 25; step++) {
      const {message} = await api('/api/chat', {messages: history});
      history.push(message);
      if (message.content) add('', message.content);
      const calls = message.tool_calls || [];
      if (!calls.length) break;
      for (const call of calls) {
        const name = call.function.name;
        let args = call.function.arguments || {};
        if (typeof args === 'string') { try { args = JSON.parse(args); } catch (e) { args = {}; } }
        const info = catalog.find(t => t.name === name);
        let allowed = true;
        if (info && info.approval && !document.getElementById('auto').checked) {
          allowed = await askApproval(call, args);
        }
        let result;
        if (!allowed) result = 'The user denied this tool call.';
        else {
          try { result = (await api('/api/tool', {name, arguments: args})).result; }
          catch (e) { result = 'Error: ' + e.message; }
        }
        result = String(result);
        add('tool', name + ' -> ' + result.slice(0, 3000));
        history.push({role: 'tool', content: result});
      }
    }
  } catch (e) {
    add('', 'Error: ' + e.message);
  }
  busy = false; sendBtn.disabled = false; input.focus();
}
sendBtn.onclick = send;
input.addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
});
document.getElementById('clear').onclick = () => { history = []; chat.innerHTML = ''; };
(async () => {
  try {
    const s = await api('/api/status');
    document.getElementById('status').textContent = s.ollama ? 'Ollama: online' : 'Ollama: offline. Start Ollama and reload.';
  } catch (e) {}
  try {
    catalog = (await api('/api/tools')).tools;
    const box = document.getElementById('tools');
    for (const t of catalog) {
      const row = document.createElement('div');
      row.textContent = t.name;
      if (t.approval) {
        const tag = document.createElement('span');
        tag.className = 'tag'; tag.textContent = 'asks';
        row.appendChild(tag);
      }
      box.appendChild(row);
    }
  } catch (e) {}
})();
</script>
</body></html>
"""


if __name__ == "__main__":
    load_mcp()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}"
    print(f"Local Coder running at {url}  (backend: {BACKEND}, model: {MODEL})  Press Ctrl+C to stop")
    try:
        webbrowser.open(url)
    except Exception:
        print(f"Open {url} in your browser.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
