"""
SAMM Client GUI Backend (Laptop 3)
CS-327 Computer Communication Networks
Academic Project Client-Side Console Bridge

Communicates with Laptop 2 (Caching Proxy) over real TCP sockets using:
  from protocol import build_request, parse_response
  from framing import send_message, receive_full_message
"""

import sys
import os
import json
import time
import socket
import threading
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from protocol import (
    build_request,
    parse_response,
    MODE_PERSISTENT,
    MODE_CLOSE,
    OP_GET,
    OP_POST,
    CODE_OK,
    CODE_BAD_GATEWAY
)
from framing import send_message, receive_full_message

GUI_HOST = "0.0.0.0"
GUI_PORT = 8000
WEB_DIR = os.path.join(BASE_DIR, "web")
CONFIG_FILE = os.path.join(BASE_DIR, "gui_config.json")

DEFAULT_CONFIG = {
    "proxy_host": "",
    "proxy_port": 6000,
    "telemetry_port": 6001
}

config = dict(DEFAULT_CONFIG)
config_lock = threading.Lock()

# Persistent Socket State for Client-to-Proxy TCP connection (JARI)
client_socket = None
client_lock = threading.Lock()

# Rate-limiting cache for raw TCP probes to port 6000 (prevents proxy terminal log spam)
_last_tcp_probe_time = 0.0
_last_tcp_probe_result = False
_tcp_probe_lock = threading.Lock()


def is_valid_ipv4(ip):
    """Validates an IPv4 address string (4 octets, 0-255, no leading zeroes)."""
    if not isinstance(ip, str):
        return False
    parts = ip.strip().split(".")
    if len(parts) != 4:
        return False
    for p in parts:
        if not p.isdigit():
            return False
        n = int(p)
        if n < 0 or n > 255:
            return False
        if len(p) > 1 and p.startswith("0"):
            return False
    return True


def load_persisted_config():
    """Loads saved Proxy IP configuration from disk if available."""
    if not os.path.exists(CONFIG_FILE):
        return
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
        host = str(saved.get("proxy_host", "")).strip()
        if is_valid_ipv4(host):
            config["proxy_host"] = host
        if isinstance(saved.get("proxy_port"), int) and 1 <= saved["proxy_port"] <= 65535:
            config["proxy_port"] = saved["proxy_port"]
        if isinstance(saved.get("telemetry_port"), int) and 1 <= saved["telemetry_port"] <= 65535:
            config["telemetry_port"] = saved["telemetry_port"]
    except Exception:
        pass


def save_persisted_config():
    """Persists Proxy IP configuration to disk."""
    with config_lock:
        snapshot = dict(config)
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, indent=2)
    except Exception:
        pass


def _is_private_lan_ipv4(ip):
    """Checks if IPv4 belongs to standard RFC1918 LAN ranges."""
    if not is_valid_ipv4(ip) or ip.startswith("127.") or ip.startswith("169.254."):
        return False
    octets = [int(x) for x in ip.split(".")]
    if octets[0] == 10:
        return True
    if octets[0] == 192 and octets[1] == 168:
        return True
    if octets[0] == 172 and 16 <= octets[1] <= 31:
        return True
    return False


def get_local_lan_ip():
    """
    Reliably detects Laptop 3's local LAN IPv4 address without requiring
    external internet connectivity (supports offline three-laptop switch/Wi-Fi).
    """
    # 1. If a valid proxy IP is configured, check routing table for which local IP reaches it
    with config_lock:
        target_ip = config["proxy_host"]

    if is_valid_ipv4(target_ip) and not target_ip.startswith("127."):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect((target_ip, 6000))
            ip = s.getsockname()[0]
            s.close()
            if is_valid_ipv4(ip) and not ip.startswith("127."):
                return ip
        except OSError:
            pass

    # 2. Enumerate host interface addresses locally (works completely offline)
    try:
        _, _, ip_list = socket.gethostbyname_ex(socket.gethostname())
        private_ips = [ip for ip in ip_list if _is_private_lan_ipv4(ip)]
        if private_ips:
            return private_ips[0]
        non_loopback = [ip for ip in ip_list if is_valid_ipv4(ip) and not ip.startswith("127.")]
        if non_loopback:
            return non_loopback[0]
    except OSError:
        pass

    # 3. Probing standard private subnet routing endpoints (offline UDP routing table check)
    for probe_dest in ["192.168.1.1", "192.168.0.1", "10.0.0.1", "172.16.0.1", "10.255.255.255"]:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect((probe_dest, 1))
            ip = s.getsockname()[0]
            s.close()
            if _is_private_lan_ipv4(ip):
                return ip
        except OSError:
            pass

    return "127.0.0.1"


def query_proxy_telemetry(path):
    """
    Queries real telemetry from Laptop 2 (run_proxy.py) over LAN HTTP.
    Returns parsed dict/list or None if telemetry is unreachable.
    """
    with config_lock:
        proxy_ip = config["proxy_host"]
        telemetry_port = config["telemetry_port"]

    if not proxy_ip or not is_valid_ipv4(proxy_ip):
        return None

    url = f"http://{proxy_ip}:{telemetry_port}{path}"
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=0.5) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except Exception:
        pass
    return None


def check_proxy_online(force_probe=False):
    """
    Checks if Laptop 2 (Proxy) is online WITHOUT spamming raw TCP connections to port 6000:
    1. If persistent client_socket is already open and connected, return True.
    2. If run_proxy telemetry endpoint (/stats on port 6001) responds, return True.
    3. Fall back to rate-limited TCP check to port 6000 (cached for at least 10s
       unless force_probe is True, e.g. on user-initiated APPLY PROXY IP).
    """
    global _last_tcp_probe_time, _last_tcp_probe_result

    with config_lock:
        p_host = config["proxy_host"]
        p_port = config["proxy_port"]

    if not p_host or not is_valid_ipv4(p_host):
        return False, None

    # 1. Check if client_socket is already open and connected to (proxy_host, proxy_port)
    with client_lock:
        if client_socket is not None:
            try:
                peer_ip, peer_port = client_socket.getpeername()
                if peer_ip == p_host and peer_port == p_port:
                    telemetry = query_proxy_telemetry("/stats")
                    return True, telemetry
            except OSError:
                pass

    # 2. Query run_proxy.py HTTP telemetry endpoint (port 6001)
    # This verifies Laptop 2 is running and proxy is live without touching port 6000's accept loop
    telemetry = query_proxy_telemetry("/stats")
    if isinstance(telemetry, dict):
        return True, telemetry

    # 3. Only fall back to rate-limited TCP check to port 6000 if telemetry is unreachable
    now = time.time()
    with _tcp_probe_lock:
        if force_probe or (now - _last_tcp_probe_time >= 10.0):
            try:
                with socket.create_connection((p_host, p_port), timeout=0.35):
                    _last_tcp_probe_result = True
            except OSError:
                _last_tcp_probe_result = False
            _last_tcp_probe_time = now
        return _last_tcp_probe_result, None


def wait_for_request_cache_event(seq_before, method, target, timeout=0.5):
    """
    Polls Laptop 2's telemetry until the new event sequence ID is recorded,
    eliminating arbitrary fixed sleeps and stale counter comparisons.
    """
    if seq_before is None:
        return "UNAVAILABLE – CACHE EVENT NOT VERIFIED"

    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        stats = query_proxy_telemetry("/stats")
        if not stats:
            return "UNAVAILABLE – CACHE EVENT NOT VERIFIED"

        seq_now = stats.get("event_seq")
        last_ev = stats.get("last_event")
        if (
            isinstance(seq_now, int)
            and seq_now > seq_before
            and isinstance(last_ev, dict)
            and last_ev.get("method") == method
            and last_ev.get("target") == target
        ):
            status = last_ev.get("cache_status", "")
            if status == "HIT":
                return "HIT"
            if status == "MISS":
                return "MISS"
            if status == "BYPASS_POST":
                return "BYPASS (POST)"
            if status == "GATEWAY_ERROR":
                return "GATEWAY ERROR (502)"
            return status or "UNAVAILABLE – CACHE EVENT NOT VERIFIED"

        time.sleep(0.015)

    return "UNAVAILABLE – CACHE EVENT NOT VERIFIED"


def execute_samm_exchange(method, target, mode, payload_str):
    """
    Sends an actual SAMM request over TCP to Laptop 2's Caching Proxy.
    Implements persistent connection (JARI) and close (BAND) semantics.
    """
    global client_socket

    with config_lock:
        proxy_ip = config["proxy_host"]
        proxy_port = config["proxy_port"]

    if not proxy_ip or not is_valid_ipv4(proxy_ip):
        return {
            "success": False,
            "error": "Proxy IPv4 address not configured. Enter Laptop 2's valid IPv4 address above.",
            "duration_ms": 0.0,
            "socket_reused": False,
            "connection_open": False
        }

    payload_bytes = payload_str.encode("utf-8") if payload_str else b""

    telemetry_before = query_proxy_telemetry("/stats")
    seq_before = telemetry_before.get("event_seq") if isinstance(telemetry_before, dict) else None

    t_start = time.perf_counter()
    reused = False

    with client_lock:
        try:
            # 1. Establish or reuse TCP socket to Proxy
            if client_socket is None:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(6.0)
                sock.connect((proxy_ip, proxy_port))
                client_socket = sock
            else:
                reused = True

            # 2. Build SAMM request using original protocol.py
            req_bytes = build_request(method, target, mode, payload_bytes)

            # 3. Send using original framing.py (4-byte length prefix)
            if method == OP_POST:
                send_message(client_socket, req_bytes)
                res_raw = receive_full_message(client_socket)
            else:
                try:
                    send_message(client_socket, req_bytes)
                    res_raw = receive_full_message(client_socket)
                except (ConnectionError, OSError):
                    if reused:
                        try:
                            client_socket.close()
                        except Exception:
                            pass
                        client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                        client_socket.settimeout(6.0)
                        client_socket.connect((proxy_ip, proxy_port))
                        reused = False
                        send_message(client_socket, req_bytes)
                        res_raw = receive_full_message(client_socket)
                    else:
                        raise

            if res_raw is None:
                raise ConnectionError("Proxy closed TCP connection unexpectedly.")

            # 4. Parse SAMM response using original protocol.py
            resp_mode, resp_code, resp_desc, resp_body = parse_response(res_raw)
            t_end = time.perf_counter()
            duration_ms = round((t_end - t_start) * 1000, 2)

            # 5. Connection lifecycle handling (JARI vs BAND)
            conn_open = True
            if mode == MODE_CLOSE or resp_mode == MODE_CLOSE:
                try:
                    client_socket.close()
                except Exception:
                    pass
                client_socket = None
                conn_open = False

            # 6. Verify exact request-specific cache event from telemetry
            if method == OP_POST:
                cache_result = "BYPASS (POST)"
            elif resp_code == CODE_BAD_GATEWAY:
                cache_result = "GATEWAY ERROR (502)"
            else:
                cache_result = wait_for_request_cache_event(seq_before, method, target)

            body_str = resp_body.decode("utf-8", errors="replace") if resp_body else ""

            return {
                "success": True,
                "code": resp_code,
                "description": resp_desc,
                "mode": resp_mode,
                "data_size": len(resp_body) if resp_body else 0,
                "body": body_str,
                "cache_result": cache_result,
                "duration_ms": duration_ms,
                "socket_reused": reused,
                "connection_open": conn_open
            }

        except Exception as e:
            t_end = time.perf_counter()
            if client_socket is not None:
                try:
                    client_socket.close()
                except Exception:
                    pass
                client_socket = None
            return {
                "success": False,
                "error": str(e),
                "duration_ms": round((t_end - t_start) * 1000, 2),
                "socket_reused": reused,
                "connection_open": False
            }


class GuiRequestHandler(BaseHTTPRequestHandler):
    """HTTP Request Handler for Client GUI Frontend and Bridge Endpoints."""

    def log_message(self, format, *args):
        pass

    def send_json(self, status_code, data):
        response_bytes = json.dumps(data).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(response_bytes)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(response_bytes)

    def do_GET(self):
        url = self.path.split("?")[0]

        if url in ["/", "/index.html"]:
            index_path = os.path.join(WEB_DIR, "index.html")
            try:
                with open(index_path, "rb") as f:
                    content = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            except FileNotFoundError:
                self.send_error(404, "index.html not found")

        elif url == "/api/config":
            with config_lock:
                cfg_copy = dict(config)
            self.send_json(200, cfg_copy)

        elif url == "/api/status":
            with config_lock:
                p_host = config["proxy_host"]
                p_port = config["proxy_port"]

            proxy_online, telemetry = check_proxy_online(force_probe=False)
            client_ip = get_local_lan_ip()

            with client_lock:
                socket_is_open = (client_socket is not None)

            if isinstance(telemetry, dict):
                origin_info = {
                    "host": telemetry.get("origin_host") or "UNKNOWN",
                    "port": telemetry.get("origin_port", 5000),
                    "online": telemetry.get("origin_online", None),
                    "telemetry_available": True
                }
            else:
                origin_info = {
                    "host": "UNKNOWN",
                    "port": 5000,
                    "online": None,
                    "telemetry_available": False
                }

            self.send_json(200, {
                "client_ip": client_ip,
                "client_socket_open": socket_is_open,
                "proxy_host": p_host,
                "proxy_port": p_port,
                "proxy_online": proxy_online,
                "origin": origin_info
            })

        elif url == "/api/stats":
            data = query_proxy_telemetry("/stats")
            if isinstance(data, dict):
                self.send_json(200, {
                    "available": True,
                    "hits": data.get("hits", 0),
                    "misses": data.get("misses", 0),
                    "entries": data.get("entries", []),
                    "hit_rate": data.get("hit_rate", 0.0)
                })
            else:
                self.send_json(200, {
                    "available": False,
                    "message": "Telemetry not reachable. Run Laptop 2 with run_proxy.py to stream telemetry."
                })

        elif url == "/api/logs":
            logs = query_proxy_telemetry("/logs")
            if isinstance(logs, list):
                self.send_json(200, {"available": True, "logs": logs})
            else:
                self.send_json(200, {"available": False, "logs": []})

        else:
            self.send_error(404)

    def do_POST(self):
        global client_socket
        url = self.path.split("?")[0]

        if url == "/api/config":
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length)
            try:
                data = json.loads(body.decode("utf-8"))
            except Exception:
                self.send_json(400, {"success": False, "error": "Invalid JSON"})
                return

            new_proxy_host = str(data.get("proxy_host", "")).strip()
            if not is_valid_ipv4(new_proxy_host):
                self.send_json(400, {"success": False, "error": "Invalid IPv4 address format"})
                return

            with config_lock:
                if config["proxy_host"] != new_proxy_host:
                    config["proxy_host"] = new_proxy_host
                    with client_lock:
                        if client_socket is not None:
                            try:
                                client_socket.close()
                            except Exception:
                                pass
                            client_socket = None

            save_persisted_config()

            # Immediate force probe on explicit configuration change
            proxy_online, _ = check_proxy_online(force_probe=True)

            with config_lock:
                p_host = config["proxy_host"]
                p_port = config["proxy_port"]

            self.send_json(200, {
                "success": True,
                "proxy_host": p_host,
                "proxy_port": p_port,
                "proxy_online": proxy_online
            })

        elif url == "/api/send":
            content_length = int(self.headers.get("Content-Length", 0))
            post_body = self.rfile.read(content_length)
            try:
                payload = json.loads(post_body.decode("utf-8"))
            except Exception:
                self.send_json(400, {"success": False, "error": "Invalid JSON"})
                return

            method = str(payload.get("method", OP_GET)).strip().upper()
            target = str(payload.get("target", "/index.html")).strip()
            mode = str(payload.get("mode", MODE_PERSISTENT)).strip().upper()
            body = str(payload.get("body", ""))

            if not target:
                target = "/index.html"
            elif not target.startswith("/"):
                target = "/" + target

            result = execute_samm_exchange(method, target, mode, body)
            self.send_json(200, result)

        elif url == "/api/reset-connection":
            with client_lock:
                if client_socket is not None:
                    try:
                        client_socket.close()
                    except Exception:
                        pass
                    client_socket = None
            self.send_json(200, {"success": True, "message": "Client socket closed."})

        elif url == "/api/clear-logs":
            with config_lock:
                p_host = config["proxy_host"]
                t_port = config["telemetry_port"]

            if not is_valid_ipv4(p_host):
                self.send_json(200, {"success": False, "error": "Proxy IP not configured"})
                return

            try:
                req = urllib.request.Request(
                    f"http://{p_host}:{t_port}/clear-logs",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST"
                )
                with urllib.request.urlopen(req, timeout=1.0) as resp:
                    if resp.status == 200:
                        self.send_json(200, {"success": True})
                        return
            except Exception as e:
                self.send_json(200, {"success": False, "error": f"Telemetry unreachable: {e}"})
                return

            self.send_json(200, {"success": False, "error": "Failed to clear remote logs"})

        else:
            self.send_error(404)


def start_gui_backend():
    load_persisted_config()
    local_lan = get_local_lan_ip()
    server = ThreadingHTTPServer((GUI_HOST, GUI_PORT), GuiRequestHandler)
    configured_target = config["proxy_host"] if config["proxy_host"] else "(Not Configured)"
    print("==================================================")
    print("  SAMM Client GUI Backend Running (Laptop 3)")
    print(f"  Local Browser Access: http://127.0.0.1:{GUI_PORT}")
    print(f"  LAN Access:           http://{local_lan}:{GUI_PORT}")
    print(f"  Saved Proxy Target:   {configured_target}:{config['proxy_port']}")
    print("==================================================")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping GUI backend...")
        with client_lock:
            if client_socket is not None:
                try:
                    client_socket.close()
                except Exception:
                    pass
                client_socket = None
        server.server_close()


if __name__ == "__main__":
    start_gui_backend()
