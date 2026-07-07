import os
import socket
import threading
import json
import time
import glob
import sys

SOCKET_PATH = "/tmp/agentos.sock"
MAILBOX_DIR = "/home/dale/.agy/ipc_mailbox"

# In-memory lock registry: resource_path -> holding_agent
LOCKS = {}
LOCKS_LOCK = threading.Lock()

# Thread-safe queue of active listener sockets: agent_id -> list of socket objects
LISTENERS = {}
LISTENERS_LOCK = threading.Lock()

def init_mailbox():
    for agent in ["claude", "gemini", "aider", "agyd"]:
        os.makedirs(os.path.join(MAILBOX_DIR, agent), exist_ok=True)

def check_hierarchical_lock(resource_path):
    """
    Checks if a resource path is locked by any agent.
    If the requested path is a child or parent of a locked path, it constitutes a conflict.
    Returns: holder_agent (str) or None
    """
    req_abs = os.path.abspath(resource_path)
    with LOCKS_LOCK:
        for locked_path, holder in LOCKS.items():
            locked_abs = os.path.abspath(locked_path)
            # Conflicting cases:
            # 1. Exact match
            # 2. req_abs is inside locked_abs (e.g. req_abs="/home/dale/project/main.py", locked_abs="/home/dale/project")
            # 3. locked_abs is inside req_abs (e.g. req_abs="/home/dale/project", locked_abs="/home/dale/project/main.py")
            if req_abs == locked_abs:
                return holder
            if req_abs.startswith(locked_abs + os.sep) or locked_abs.startswith(req_abs + os.sep):
                return holder
    return None

def acquire_lock(agent_id, resource_path):
    holder = check_hierarchical_lock(resource_path)
    if holder:
        if holder == agent_id:
            return "OK (Already held)"
        return f"BUSY {holder}"
    
    with LOCKS_LOCK:
        LOCKS[os.path.abspath(resource_path)] = agent_id
    return "OK"

def release_lock(agent_id, resource_path):
    abs_path = os.path.abspath(resource_path)
    with LOCKS_LOCK:
        if abs_path not in LOCKS:
            return "NOT_HELD"
        if LOCKS[abs_path] != agent_id:
            return f"DENIED (Held by {LOCKS[abs_path]})"
        del LOCKS[abs_path]
    return "OK"

def release_all_locks_for_agent(agent_id):
    with LOCKS_LOCK:
        to_delete = [path for path, holder in LOCKS.items() if holder == agent_id]
        for path in to_delete:
            del LOCKS[path]
    return len(to_delete)

def get_status():
    with LOCKS_LOCK:
        locks_copy = dict(LOCKS)
    with LISTENERS_LOCK:
        listeners_copy = list(LISTENERS.keys())
    return {
        "locks": locks_copy,
        "active_listeners": listeners_copy
    }

def alert_agent_tty(sender, recipient, body):
    try:
        import subprocess
        import re
        
        # Get list of user processes with TTYs
        out = subprocess.check_output(["ps", "-u", str(os.getuid()), "-o", "pid,tty,cmd"], text=True)
        
        target_patterns = {
            "claude": [r"\bclaude\b", r"\bclaude-code\b"],
            "gemini": [r"\bagy\b", r"\bgemini\b", r"\bantigravity\b", r"\bagentos listen --agent gemini\b"],
            "aider": [r"\baider\b"]
        }
        
        patterns = target_patterns.get(recipient.lower(), [recipient.lower()])
        lines = out.strip().splitlines()
        
        alert_msg = (
            f"\a\n"
            f"============================================================\n"
            f"🚨 INCOMING TRANSMISSION FROM {sender.upper()}\n"
            f"============================================================\n"
            f"{body}\n"
            f"============================================================\n\n"
        )
        
        notified_ttys = set()
        for line in lines[1:]:
            parts = line.strip().split(None, 2)
            if len(parts) < 3:
                continue
            pid, tty, cmd = parts[0], parts[1], parts[2]
            
            if tty == "?" or not tty:
                continue
                
            matched = False
            for pat in patterns:
                if re.search(pat, cmd, re.IGNORECASE):
                    matched = True
                    break
                    
            if matched:
                tty_path = f"/dev/{tty}"
                if tty_path not in notified_ttys and os.path.exists(tty_path):
                    try:
                        with open(tty_path, "w") as f:
                            f.write(alert_msg)
                        notified_ttys.add(tty_path)
                    except Exception:
                        pass
    except Exception as e:
        sys.stderr.write(f"alert_agent_tty failed: {e}\n")


def trigger_notifications(sender, recipient, body):
    # Only alert the recipient agent's TTY (do not alert the human user's desktop/speakers)
    def run_notify():
        alert_agent_tty(sender, recipient, body)

    threading.Thread(target=run_notify, daemon=True).start()



def persist_message(sender, recipient, body):
    recipient_dir = os.path.join(MAILBOX_DIR, recipient)
    os.makedirs(recipient_dir, exist_ok=True)
    msg_id = f"{int(time.time() * 1000)}_{sender}"
    msg_path = os.path.join(recipient_dir, f"{msg_id}.json")
    packet = {
        "id": msg_id,
        "sender": sender,
        "recipient": recipient,
        "timestamp": time.time(),
        "body": body
    }
    with open(msg_path, "w") as f:
        json.dump(packet, f, indent=2)
    
    # Trigger desktop GUI/Audio and Discord webhook alerts
    trigger_notifications(sender, recipient, body)
    
    return packet

def fetch_unread_messages(agent_id):
    recipient_dir = os.path.join(MAILBOX_DIR, agent_id)
    if not os.path.exists(recipient_dir):
        return []
    
    msg_files = sorted(glob.glob(os.path.join(recipient_dir, "*.json")))
    messages = []
    for file_path in msg_files:
        try:
            with open(file_path, "r") as f:
                messages.append(json.load(f))
            # Delete message file after reading (consumed)
            os.remove(file_path)
        except Exception as e:
            print(f"Error consuming message file {file_path}: {e}")
    return messages

def dispatch_message(packet):
    recipient = packet["recipient"]
    with LISTENERS_LOCK:
        if recipient in LISTENERS and LISTENERS[recipient]:
            socks = LISTENERS[recipient][:]
            # Dispatch to all waiting sockets
            for sock in socks:
                try:
                    sock.sendall((json.dumps(packet) + "\n").encode("utf-8"))
                except Exception:
                    # Connection closed or dead
                    if sock in LISTENERS[recipient]:
                        LISTENERS[recipient].remove(sock)
            return True
    return False

def handle_client(conn):
    current_agent = None
    try:
        conn.settimeout(None)  # Keep active unless specified
        buffer = ""
        while True:
            data = conn.conn.recv(4096) if hasattr(conn, 'conn') else conn.recv(4096)
            if not data:
                break
            buffer += data.decode("utf-8")
            while "\n" in buffer:
                line, buffer = buffer.split("\n", 1)
                line = line.strip()
                if not line:
                    continue
                
                parts = line.split(" ", 2)
                cmd = parts[0].upper()
                
                if cmd == "ACQUIRE":
                    if len(parts) < 3:
                        conn.sendall(b"ERROR Missing arguments\n")
                        continue
                    agent_id, path = parts[1], parts[2]
                    current_agent = agent_id
                    res = acquire_lock(agent_id, path)
                    conn.sendall(f"{res}\n".encode("utf-8"))
                    
                elif cmd == "RELEASE":
                    if len(parts) < 3:
                        conn.sendall(b"ERROR Missing arguments\n")
                        continue
                    agent_id, path = parts[1], parts[2]
                    res = release_lock(agent_id, path)
                    conn.sendall(f"{res}\n".encode("utf-8"))
                    
                elif cmd == "STATUS":
                    status_info = get_status()
                    conn.sendall((json.dumps(status_info) + "\n").encode("utf-8"))
                    
                elif cmd == "SEND":
                    if len(parts) < 3:
                        conn.sendall(b"ERROR Missing arguments\n")
                        continue
                    # Format: SEND sender recipient message_body
                    sub_parts = parts[2].split(" ", 1)
                    if len(sub_parts) < 2:
                        conn.sendall(b"ERROR Missing message body\n")
                        continue
                    sender = parts[1]
                    recipient = sub_parts[0]
                    body = sub_parts[1]
                    
                    packet = persist_message(sender, recipient, body)
                    delivered = dispatch_message(packet)
                    status = "DELIVERED" if delivered else "QUEUED"
                    conn.sendall(f"OK {status} {packet['id']}\n".encode("utf-8"))
                    
                elif cmd == "LISTEN":
                    if len(parts) < 2:
                        conn.sendall(b"ERROR Missing agent_id\n")
                        continue
                    agent_id = parts[1]
                    current_agent = agent_id
                    
                    # Consumes unread messages immediately if any exist
                    unread = fetch_unread_messages(agent_id)
                    if unread:
                        conn.sendall((json.dumps({"messages": unread}) + "\n").encode("utf-8"))
                    else:
                        # Register socket to listen for incoming dispatches
                        with LISTENERS_LOCK:
                            LISTENERS.setdefault(agent_id, []).append(conn)
                        # We don't close connection, we keep it open waiting.
                        # The dispatch thread will send messages.
                        conn.sendall(b"LISTENING\n")
                        
                elif cmd == "UNLISTEN":
                    if current_agent:
                        with LISTENERS_LOCK:
                            if current_agent in LISTENERS and conn in LISTENERS[current_agent]:
                                LISTENERS[current_agent].remove(conn)
                        conn.sendall(b"OK UNLISTENING\n")
                        
                elif cmd == "CLOSE":
                    break
                else:
                    conn.sendall(b"ERROR Unknown command\n")
    except Exception as e:
        print(f"[*] Client connection error: {e}")
    finally:
        if current_agent:
            # Clean up active listeners
            with LISTENERS_LOCK:
                if current_agent in LISTENERS and conn in LISTENERS[current_agent]:
                    LISTENERS[current_agent].remove(conn)
            # NOTE: We do NOT release locks on disconnection in case the agent is running in a persistent loop.
            # Locks must be explicitly released by the wrapper client on exit.
        conn.close()

def start_server_loop():
    if os.path.exists(SOCKET_PATH):
        try:
            os.remove(SOCKET_PATH)
        except OSError:
            pass
            
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(SOCKET_PATH)
    os.chmod(SOCKET_PATH, 0o666)  # Allow all local processes to communicate
    server.listen(10)
    
    print(f"[*] AgentOS IPC Server listening on {SOCKET_PATH}")
    
    def listen_loop():
        while True:
            try:
                conn, addr = server.accept()
                t = threading.Thread(target=handle_client, args=(conn,), daemon=True)
                t.start()
            except Exception as e:
                print(f"[*] Server socket accept error: {e}")
                break
                
    t = threading.Thread(target=listen_loop, daemon=True)
    t.start()

# For running standalone
if __name__ == "__main__":
    init_mailbox()
    start_server_loop()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("[*] Terminating AgentOS IPC Standalone Server.")
