"""Register this folder's server with Claude Code as "plaid", in ~/.claude.json.

  .venv\\Scripts\\python.exe register.py
"""

import json
import os
import shutil
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
py = here / ".venv" / "Scripts" / "python.exe"
if not py.exists():
    sys.exit(f"Missing {py}. Create the virtual environment first.")
cfg = Path.home() / ".claude.json"
data = json.loads(cfg.read_text(encoding="utf-8")) if cfg.exists() else {}
if cfg.exists():
    shutil.copy(cfg, str(cfg) + ".bak-plaid-bridge")
data.setdefault("mcpServers", {})["plaid"] = {
    "type": "stdio", "command": str(py), "args": [str(here / "server.py")], "env": {}}
tmp = cfg.with_name(f".claude.json.plaid-{os.getpid()}.tmp")
tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
os.replace(tmp, cfg)
print("Registered plaid ->", py, here / "server.py")
print("User MCP servers:", list(data["mcpServers"]))
