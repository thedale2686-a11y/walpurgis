# JSON-file persistence for Forge request records.
import os
import json
import glob
import secrets
from datetime import datetime

from . import config


def _new_id():
    return f"REQ-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"


def new_request(text, channel="cli"):
    config.ensure_dirs()
    return {
        "id": _new_id(),
        "created": datetime.now().isoformat(),
        "channel": channel,
        "request_text": text,
        "intent": {"summary": "", "candidates": []},
        "discovery": [],
        "proposal": {"action": None, "command": None, "build_spec": None, "text": ""},
        "status": "proposed",
        "history": [],
        "result": None,
    }


def _path(req_id):
    return os.path.join(config.REQUESTS_DIR, f"{req_id}.json")


def save(req):
    config.ensure_dirs()
    with open(_path(req["id"]), "w") as f:
        json.dump(req, f, indent=2)


def load(req_id):
    config.ensure_dirs()
    p = _path(req_id)
    if os.path.exists(p):
        with open(p) as f:
            return json.load(f)
    # accept an unambiguous prefix/suffix/substring of the id
    matches = [f for f in os.listdir(config.REQUESTS_DIR) if req_id in f]
    if len(matches) == 1:
        with open(os.path.join(config.REQUESTS_DIR, matches[0])) as f:
            return json.load(f)
    if len(matches) > 1:
        raise ValueError(f"ambiguous id '{req_id}' matches: {matches}")
    raise FileNotFoundError(f"no request matching '{req_id}'")


def list_requests(limit=20, status=None):
    config.ensure_dirs()
    files = sorted(glob.glob(os.path.join(config.REQUESTS_DIR, "*.json")), reverse=True)
    out = []
    for f in files:
        with open(f) as fh:
            req = json.load(fh)
        if status and req.get("status") != status:
            continue
        out.append(req)
        if len(out) >= limit:
            break
    return out


def add_history(req, event, detail=""):
    req["history"].append({"ts": datetime.now().isoformat(), "event": event, "detail": detail})
