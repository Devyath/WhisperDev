"""Local agent harness.

  python agent.py                  interactive chat in the terminal
  python agent.py --once "..."     single request
  python agent.py --serve          local HTTP endpoint for voice/dictation tools
"""
import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

import ollama

import config
import tools


class Agent:
    def __init__(self, confirm=None):
        # confirm(name, args) -> bool ; None means always deny risky tools
        self.confirm = confirm
        self.messages = [{"role": "system", "content": config.SYSTEM_PROMPT}]

    def ask(self, text: str) -> str:
        self.messages.append({"role": "user", "content": text})
        for _ in range(config.MAX_TOOL_ROUNDS):
            resp = ollama.chat(model=config.MODEL, messages=self.messages,
                               tools=tools.TOOLS, think=config.THINK,
                               options={"num_ctx": config.NUM_CTX},
                               keep_alive=config.KEEP_ALIVE)
            msg = resp["message"]
            self.messages.append(msg)
            if not msg.get("tool_calls"):
                return msg["content"]
            for call in msg["tool_calls"]:
                name, args = call["function"]["name"], call["function"]["arguments"]
                self.messages.append({"role": "tool", "tool_name": name,
                                      "content": self._run(name, args)})
        return "Stopped: too many tool steps."

    def _run(self, name: str, args: dict) -> str:
        fn = tools.REGISTRY.get(name)
        if fn is None:
            return f"Unknown tool {name}"
        if name in tools.NEEDS_CONFIRM and not (self.confirm and self.confirm(name, args)):
            return "User declined this action."
        try:
            print(f"  [tool] {name}({json.dumps(args)[:120]})")
            return str(fn(**args))
        except Exception as e:  # report to the model so it can recover
            return f"Error: {e}"


def cli_confirm(name, args) -> bool:
    print("  " + tools.preview_for_confirm(name, args))
    return input(f"  Allow '{name}'? [y/N] ").strip().lower() == "y"


def chat():
    agent = Agent(confirm=cli_confirm)
    print(f"Model: {config.MODEL}  |  allowed folders: "
          f"{[str(r) for r in config.ALLOWED_ROOTS]}\nType 'exit' to quit.\n")
    while True:
        try:
            text = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text.lower() in {"exit", "quit"}:
            break
        if text:
            print("ai>", agent.ask(text), "\n")


def serve():
    """POST {"text": "..."} to /ask -> {"reply": "..."}. Local only.
    Risky tools are denied here (no human to confirm) unless you change that."""
    agent = Agent(confirm=None)

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            reply = agent.ask(body.get("text", ""))
            out = json.dumps({"reply": reply}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    print(f"Listening on http://{config.SERVER_HOST}:{config.SERVER_PORT}/ask")
    HTTPServer((config.SERVER_HOST, config.SERVER_PORT), H).serve_forever()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--once")
    ap.add_argument("--serve", action="store_true")
    a = ap.parse_args()
    if a.serve:
        serve()
    elif a.once:
        print(Agent(confirm=cli_confirm).ask(a.once))
    else:
        chat()
