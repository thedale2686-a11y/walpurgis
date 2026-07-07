# Environment loading, trust mode, path constants, and shared regex for Forge.
import os
import re

ENV_FILE = "/home/dale/.agy/core/.env"
DATA_DIR = "/home/dale/.agy/data/forge"
REQUESTS_DIR = os.path.join(DATA_DIR, "requests")
BUILT_DIR = os.path.join(DATA_DIR, "built")
FORGE_VENV_DIR = os.path.join(DATA_DIR, "venv")
FORGE_VENV_PY = os.path.join(FORGE_VENV_DIR, "bin", "python")
FORGE_VENV_PIP = os.path.join(FORGE_VENV_DIR, "bin", "pip")

# Package names must match this before ever touching a subprocess argv list.
PKG_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")


def load_env():
    # Populate os.environ from ENV_FILE without overwriting anything already set; never writes the file.
    if not os.path.exists(ENV_FILE):
        return
    try:
        with open(ENV_FILE, "r") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("'").strip('"'))
    except Exception:
        pass


def get_trust_mode():
    load_env()
    val = os.environ.get("FORGE_TRUST_MODE", "")
    return "full_auto" if val.strip().lower() == "full_auto" else "ask"


def ensure_dirs():
    for d in (DATA_DIR, REQUESTS_DIR, BUILT_DIR):
        os.makedirs(d, exist_ok=True)
