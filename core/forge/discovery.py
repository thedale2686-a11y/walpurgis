# Intent extraction, package discovery (apt/pip/npm/installed), and proposal building.
import os
import sys
import re
import json
import shutil
import subprocess
import urllib.request

from . import config

sys.path.insert(0, "/home/dale/.agy/core")
from agyd import call_llm  # noqa: E402


def _extract_json(text):
    cleaned = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL)
    m = re.search(r"\{.*\}", cleaned, re.DOTALL)
    return json.loads(m.group(0) if m else cleaned)


def _fallback_intent(text):
    # cheap regex: "install/get <token>" implies a single install candidate
    m = re.search(r"\b(?:install|get)\s+(?:the\s+|a\s+)?([A-Za-z0-9][A-Za-z0-9._+-]*)\b", text, re.IGNORECASE)
    if m and config.PKG_NAME_RE.match(m.group(1)):
        return {"summary": text.strip(), "kind": "install_candidate", "candidates": [m.group(1)]}
    return {"summary": text.strip(), "kind": "custom_build", "candidates": []}


def parse_intent(text):
    system_prompt = (
        "Extract from the user's request a JSON object with exactly these keys: "
        '"summary" (one-line capability summary), '
        '"kind" ("install_candidate" or "custom_build"), '
        '"candidates" (up to 4 plausible package names, empty list if custom build). '
        "Output ONLY the JSON object, nothing else."
    )
    try:
        reply = call_llm(system_prompt, text)
        data = _extract_json(reply)
        summary = str(data.get("summary") or text).strip()
        kind = data.get("kind") if data.get("kind") in ("install_candidate", "custom_build") else "custom_build"
        candidates = [c for c in data.get("candidates", []) if isinstance(c, str) and config.PKG_NAME_RE.match(c)]
        return {"summary": summary, "kind": kind, "candidates": candidates[:4]}
    except Exception:
        return _fallback_intent(text)


def _installed(name):
    if shutil.which(name):
        return True
    try:
        r = subprocess.run(["dpkg", "-s", name], capture_output=True, timeout=10)
        if r.returncode == 0:
            return True
    except Exception:
        pass
    if os.path.exists(config.FORGE_VENV_PIP):
        try:
            r = subprocess.run([config.FORGE_VENV_PIP, "show", name], capture_output=True, timeout=10)
            if r.returncode == 0:
                return True
        except Exception:
            pass
    return False


def _check_apt(name):
    try:
        r = subprocess.run(["apt-cache", "show", name], capture_output=True, text=True, timeout=10)
        if r.returncode == 0 and r.stdout.strip():
            for line in r.stdout.splitlines():
                if line.startswith("Description"):
                    return True, line.split(":", 1)[-1].strip()
            return True, ""
    except Exception:
        pass
    return False, ""


def _check_pip(name):
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/json", timeout=5) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                return True, (data.get("info") or {}).get("summary") or ""
    except Exception:
        pass
    return False, ""


def _check_npm(name):
    try:
        r = subprocess.run(["npm", "view", name, "description", "--json"], capture_output=True, text=True, timeout=10)
        if r.returncode == 0 and r.stdout.strip():
            try:
                desc = json.loads(r.stdout)
            except Exception:
                desc = r.stdout.strip()
            return True, desc if isinstance(desc, str) else ""
    except Exception:
        pass
    return False, ""


def discover(candidates):
    results = []
    for name in candidates:
        if not config.PKG_NAME_RE.match(name):
            continue
        if _installed(name):
            results.append({"source": "installed", "name": name, "found": True, "detail": "already installed"})
            continue
        found, detail = _check_apt(name)
        results.append({"source": "apt", "name": name, "found": found, "detail": detail})
        found, detail = _check_pip(name)
        results.append({"source": "pip", "name": name, "found": found, "detail": detail})
        if shutil.which("npm"):
            found, detail = _check_npm(name)
            results.append({"source": "npm", "name": name, "found": found, "detail": detail})
    return results


def _proposal_text(headline, command):
    lines = [headline]
    if command:
        lines.append("Will run: " + " ".join(command))
    else:
        lines.append("Will generate and sandbox-validate a custom Python script for this capability.")
    lines.append("To proceed: forge approve <id>   |   To reject: forge deny <id>")
    return "\n".join(lines)


def build_proposal(intent, discovery_results, request_text):
    for source in ("installed", "apt", "pip", "npm"):
        for d in discovery_results:
            if d["source"] != source or not d["found"]:
                continue
            name = d["name"]
            if source == "installed":
                return {"action": "already_installed", "command": None, "build_spec": None,
                        "text": _proposal_text(f"'{name}' is already installed.", None)}
            if source == "apt":
                cmd = ["sudo", "-n", "apt-get", "install", "-y", name]
                return {"action": "install_apt", "command": cmd, "build_spec": None,
                        "text": _proposal_text(f"Found '{name}' in apt: {d['detail']}", cmd)}
            if source == "pip":
                cmd = [config.FORGE_VENV_PIP, "install", name]
                return {"action": "install_pip", "command": cmd, "build_spec": None,
                        "text": _proposal_text(f"Found '{name}' on PyPI: {d['detail']}", cmd)}
            if source == "npm":
                cmd = ["npm", "install", "-g", "--prefix", os.path.expanduser("~/.local"), name]
                return {"action": "install_npm", "command": cmd, "build_spec": None,
                        "text": _proposal_text(f"Found '{name}' on npm: {d['detail']}", cmd)}
    build_spec = f"{intent.get('summary', '')}\n\nOriginal request: {request_text}"
    return {"action": "build_python", "command": None, "build_spec": build_spec,
            "text": _proposal_text("No existing package matched; will build a custom tool.", None)}
