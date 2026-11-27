"""
SAMM Caching Proxy Launcher (Laptop 2)
Configures ORIGIN_HOST dynamically over CLI without modifying original proxy.py.
Exposes accurate, event-sequenced telemetry over HTTP (default port 6001)
for the Client GUI (Laptop 3).
"""

import sys
import os
import argparse
import time
import json
import socket
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

import proxy
import protocol

telemetry = {
    "hits": 0,
    "misses": 0,
    "entries": [],
    "hit_rate": 0.0,
    "logs": [],
    "origin_host": "127.0.0.1",
    "origin_port": 5000,
    "origin_online": None,  # None = UNKNOWN, True = ONLINE, False = OFFLINE
    "proxy_port": 6000,
    "event_seq": 0,
    "last_event": None
}
telemetry_lock = threading.RLock()


def add_log_event(event_text):
    timestamp = time.strftime("%H:%M:%S")
    entry = f"[{timestamp}] {event_text}"
    with telemetry_lock:
        telemetry["logs"].append(entry)
        if len(telemetry["logs"]) > 100:
            telemetry["logs"].pop(0)


def record_cache_event(method, target, cache_status, code, description):
    with telemetry_lock:
        telemetry["event_seq"] += 1
        telemetry["last_event"] = {
            "seq": telemetry["event_seq"],
            "method": method,
            "target": target,
            "cache_status": cache_status,
            "code": code,
            "description": description,
            "timestamp": time.time()
        }


def probe_origin_connectivity(host, port, timeout=1.5):
    """
    Checks TCP reachability to Laptop 1 (Origin Server) once during startup.
    Does NOT loop repeatedly in the background to keep the server terminal completely silent.
    """
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class TelemetryCacheEntry(dict):
    """
    Wraps individual cache entry dicts {"body": bytes, "cached_at": float}
    to hook actual cache hits when proxy.py accesses entry["body"].
    """

    def __init__(self, key, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.key = key

    def __getitem__(self, item_key):
        val = super().__getitem__(item_key)
        if item_key == "body":
            # In proxy.py, cache[target]["body"] is ONLY read on a verified cache hit
            with telemetry_lock:
                telemetry["hits"] += 1
                add_log_event(f"REQUEST: {protocol.OP_GET} {self.key}")
                add_log_event(f"CACHE HIT: {self.key}")
                add_log_event(f"RESPONSE SERVED FROM CACHE: {protocol.CODE_OK} {protocol.MSG_OK}")
                record_cache_event(protocol.OP_GET, self.key, "HIT", protocol.CODE_OK, protocol.MSG_OK)
        return val


class TelemetryCache(dict):
    """
    Subclasses dict to instrument cache operations (hits, insertions, expirations)
    without modifying proxy.py.
    """

    def __setitem__(self, key, value):
        if isinstance(value, dict) and not isinstance(value, TelemetryCacheEntry):
            entry = TelemetryCacheEntry(key, value)
        else:
            entry = value
        super().__setitem__(key, entry)
        with telemetry_lock:
            add_log_event(f"STORED IN PROXY CACHE: {key}")

    def __delitem__(self, key):
        super().__delitem__(key)
        with telemetry_lock:
            add_log_event(f"CACHE EXPIRED: {key}")


class TelemetryHandler(BaseHTTPRequestHandler):
    """Serves real proxy telemetry to the Client GUI over the LAN."""

    def log_message(self, format, *args):
        pass

    def _send_json(self, status_code, data):
        payload = json.dumps(data).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        url = self.path.split("?")[0]
        if url in ["/stats", "/api/stats"]:
            with telemetry_lock:
                total = telemetry["hits"] + telemetry["misses"]
                telemetry["hit_rate"] = round((telemetry["hits"] / total) * 100, 1) if total > 0 else 0.0
                
                # Active cache entries (filter out expired if TTL passed)
                now = time.time()
                ttl = getattr(proxy, "CACHE_TTL", 30)
                active_entries = [
                    k for k, v in list(proxy.cache.items())
                    if isinstance(v, dict) and (now - v.get("cached_at", 0) < ttl)
                ]
                telemetry["entries"] = active_entries

                snapshot = {
                    "available": True,
                    "hits": telemetry["hits"],
                    "misses": telemetry["misses"],
                    "hit_rate": telemetry["hit_rate"],
                    "entries": telemetry["entries"],
                    "origin_host": telemetry["origin_host"],
                    "origin_port": telemetry["origin_port"],
                    "origin_online": telemetry["origin_online"],
                    "proxy_port": telemetry["proxy_port"],
                    "event_seq": telemetry["event_seq"],
                    "last_event": telemetry["last_event"]
                }

            self._send_json(200, snapshot)

        elif url in ["/logs", "/api/logs"]:
            with telemetry_lock:
                logs_copy = list(telemetry["logs"])
            self._send_json(200, logs_copy)

        else:
            self.send_error(404)

    def do_POST(self):
        url = self.path.split("?")[0]
        if url in ["/clear-logs", "/api/clear-logs"]:
            with telemetry_lock:
                telemetry["logs"] = []
            self._send_json(200, {"success": True})
        else:
            self.send_error(404)


def start_telemetry_server(host, port):
    try:
        server = ThreadingHTTPServer((host, port), TelemetryHandler)
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        print(f"SAMM Proxy Telemetry listening on {host}:{port} (for Client GUI)")
    except Exception as e:
        print(f"Note: Telemetry server could not bind to {port}: {e}")


def setup_proxy_instrumentation():
    """
    Wraps proxy.cache and proxy.contact_origin in memory to capture
    authentic cache operations and monitor origin health dynamically
    on genuine SAMM exchanges without background polling loops.
    """
    proxy.cache = TelemetryCache()
    orig_contact_origin = proxy.contact_origin

    def hooked_contact_origin(method, target, payload):
        with telemetry_lock:
            if method == protocol.OP_GET:
                add_log_event(f"REQUEST: {protocol.OP_GET} {target}")
                add_log_event(f"CACHE MISS: {target}")
                add_log_event("FORWARDING GET TO ORIGIN")
            elif method == protocol.OP_POST:
                add_log_event(f"REQUEST: {protocol.OP_POST} {target}")
                add_log_event("FORWARDING POST TO ORIGIN")

        code, description, body = orig_contact_origin(method, target, payload)

        with telemetry_lock:
            if code == protocol.CODE_BAD_GATEWAY:
                telemetry["origin_online"] = False
                add_log_event(f"ORIGIN ERROR: {code} {description}")
                if method == protocol.OP_GET:
                    record_cache_event(method, target, "GATEWAY_ERROR", code, description)
                else:
                    record_cache_event(method, target, "BYPASS_POST", code, description)
            else:
                telemetry["origin_online"] = True
                add_log_event(f"RESPONSE FROM ORIGIN: {code} {description}")
                if method == protocol.OP_GET:
                    telemetry["misses"] += 1
                    record_cache_event(method, target, "MISS", code, description)
                else:
                    record_cache_event(method, target, "BYPASS_POST", code, description)

        return code, description, body

    proxy.contact_origin = hooked_contact_origin


def main():
    parser = argparse.ArgumentParser(description="SAMM Caching Proxy Launcher (Laptop 2)")
    parser.add_argument(
        "--origin-host",
        required=True,
        help="IPv4 address of Laptop 1 (Origin Server), e.g. 192.168.1.100"
    )
    parser.add_argument(
        "--origin-port",
        type=int,
        default=5000,
        help="Port of Origin Server (default: 5000)"
    )
    parser.add_argument(
        "--proxy-host",
        default="0.0.0.0",
        help="Bind host for Proxy (default: 0.0.0.0)"
    )
    parser.add_argument(
        "--proxy-port",
        type=int,
        default=6000,
        help="Listen port for Proxy (default: 6000)"
    )
    parser.add_argument(
        "--telemetry-port",
        type=int,
        default=6001,
        help="Listen port for GUI telemetry bridge (default: 6001)"
    )

    args = parser.parse_args()

    proxy.ORIGIN_HOST = args.origin_host
    proxy.ORIGIN_PORT = args.origin_port
    proxy.PROXY_HOST = args.proxy_host
    proxy.PROXY_PORT = args.proxy_port

    telemetry["origin_host"] = args.origin_host
    telemetry["origin_port"] = args.origin_port
    telemetry["proxy_port"] = args.proxy_port
    
    # Check origin reachability once at startup without recurring background polling loops
    telemetry["origin_online"] = probe_origin_connectivity(args.origin_host, args.origin_port, timeout=1.5)

    setup_proxy_instrumentation()
    start_telemetry_server(args.proxy_host, args.telemetry_port)

    print("==================================================")
    print("  SAMM Caching Proxy Launcher")
    print(f"  Listening on:     {proxy.PROXY_HOST}:{proxy.PROXY_PORT}")
    print(f"  Forwarding to:    {proxy.ORIGIN_HOST}:{proxy.ORIGIN_PORT}")
    print(f"  Telemetry port:   {args.telemetry_port}")
    print("==================================================")

    proxy.start_proxy()


if __name__ == "__main__":
    main()
