# SAMM Web Server & Caching Proxy

A distributed, three-tier networked application implementing **SAMM** (*Socket Application Messaging Model*), a custom TCP-based application-layer protocol built from scratch in Python. The system features a multi-threaded origin web server, an in-memory TTL caching proxy, an interactive CLI client, an automated performance benchmarking suite, and a real-time browser-based network console with live telemetry streaming.

---

## Table of Contents
- [Architecture & Network Topology](#architecture--network-topology)
- [Key Features](#key-features)
- [SAMM Protocol Specification](#samm-protocol-specification)
- [Web Console (GUI) & Live Telemetry](#web-console-gui--live-telemetry)
- [Project Structure](#project-structure)
- [Setup & Execution](#setup--execution)
- [Performance Benchmarking](#performance-benchmarking)
- [API Reference (GUI Bridge & Telemetry)](#api-reference-gui-bridge--telemetry)

---

## Architecture & Network Topology

The system is designed for a three-host LAN deployment (Wi-Fi hotspot or Ethernet switch), isolating the **Client**, **Caching Proxy**, and **Origin Server** onto separate physical hosts:

```text
┌──────────────────────────┐         ┌──────────────────────────┐         ┌──────────────────────────┐
│     Host 3: Client       │         │  Host 2: Caching Proxy   │         │  Host 1: Origin Server   │
│                          │         │                          │         │                          │
│ • Web Console (web/)     │─SAMM/TCP─▶ • Proxy Listener (:6000) │─SAMM/TCP─▶ • Origin Server (:5000)  │
│ • GUI Bridge (:8000)     │         │ • RAM Cache (TTL: 30s)   │         │ • Static Root (./www)    │
│ • CLI Client (client.py) │◀─HTTP────│ • Telemetry API (:6001)  │         │ • POST Store             │
│ • Benchmark (measure.py) │         │                          │         │                          │
└──────────────────────────┘         └──────────────────────────┘         └──────────────────────────┘
```

---

## Key Features

- **4-Byte Length-Prefixed TCP Framing (`framing.py`):** Prepends a 4-byte big-endian unsigned integer (`!I`) header to every message to preserve exact message boundaries over byte-stream TCP sockets and prevent partial reads or stream concatenation issues.
- **Stateful Connection Modes (`RAABTA`):** Supports persistent connections (`RAABTA: JARI`) for multi-request TCP socket reuse without repeated 3-way handshakes, as well as non-persistent connections (`RAABTA: BAND`) for single-request teardown.
- **In-Memory TTL Caching Proxy (`proxy.py`):** Caches `MANGWAO` (GET) responses in RAM with a 30-second Time-To-Live (`CACHE_TTL = 30`). Valid cache hits are served directly from memory without contacting the origin server, while expired entries, cache misses, and `BHEJO` (POST) requests are forwarded upstream.
- **Security & Payload Boundary Enforcement (`server.py`):** Prevents directory traversal attacks outside `./www` using `os.path.commonpath` and enforces the 4 GB (`4,294,967,295` bytes) 32-bit framing size limit prior to reading files into memory.
- **Non-Invasive Runtime Telemetry (`run_proxy.py`):** Subclasses Python's dictionary (`TelemetryCache`) and wraps upstream calls dynamically at runtime to record cache hits, misses, expirations, and timestamped logs without altering `proxy.py`.
- **Interactive Web Console (`gui_backend.py` & `web/index.html`):** Provides a terminal-themed web interface for dispatching SAMM requests, toggling connection modes, inspecting response latency and cache status, and monitoring live network health.

---

## SAMM Protocol Specification

### 1. Wire Frame Structure
Every packet exchanged over TCP follows this binary framing layout:

```text
+-----------------------------------+------------------------------------------+
|     4-Byte Payload Length (!I)    |        UTF-8 Headers + Binary Body       |
|      (Big-Endian Unsigned Int)    |             (N bytes total)              |
+-----------------------------------+------------------------------------------+
```

### 2. Request Message (`SAMM SAWAL`)
```text
SAMM SAWAL <METHOD> <TARGET>\r\n
RAABTA: <MODE>\r\n
DATA-SIZE: <LENGTH>\r\n
\r\n
<OPTIONAL PAYLOAD>
```
- **Methods:**
  - `MANGWAO`: Retrieve a resource from the origin server or proxy cache (GET equivalent).
  - `BHEJO`: Submit data payload to `/submit` on the origin server (POST equivalent).
- **Connection Modes (`RAABTA`):**
  - `JARI`: Keep the TCP socket open for subsequent requests.
  - `BAND`: Close the TCP socket immediately after the response is transmitted.

### 3. Response Message (`SAMM JAWAB`)
```text
SAMM JAWAB <CODE> <DESCRIPTION>\r\n
RAABTA: <MODE>\r\n
DATA-SIZE: <LENGTH>\r\n
\r\n
<RESPONSE BODY>
```

### 4. Protocol Status Codes
| Code | Description | Meaning |
| :--- | :--- | :--- |
| `804` | `OK` | Request succeeded; requested file or confirmation payload follows. |
| `400` | `Bad-Request` | Invalid method, unsupported connection mode, or body attached to `MANGWAO`. |
| `410` | `Bad-Format` | Missing `\r\n\r\n` delimiter, invalid `DATA-SIZE`, or path traversal attempt. |
| `420` | `Not-Found` | Requested file in `./www` or POST endpoint does not exist. |
| `430` | `Payload-Too-Large` | Requested resource exceeds the 4 GB (`2^32 - 1` bytes) framing limit. |
| `502` | `Bad-Gateway` | Caching proxy could not connect to or parse a response from the origin server. |

---

## Web Console (GUI) & Live Telemetry

The browser-based **SAMM / Network Console** (`http://localhost:8000`) bridges HTTP/JSON requests from the browser to genuine length-prefixed SAMM TCP sockets:

- **Proxy IP Configuration Bar:** Validates IPv4 syntax, persists target proxy settings to `gui_config.json`, and automatically detects the client's local LAN IPv4 address even on offline networks.
- **Network Status Panel:** Displays live online/offline reachability for the Client, Caching Proxy, and Origin Server, along with persistent client-to-proxy TCP socket status (`OPEN` / `CLOSED`).
- **Request Panel:** Allows selecting `MANGWAO` or `BHEJO`, specifying target paths (e.g., `/index.html`, `/about.html`, `/submit`), toggling `JARI` vs. `BAND`, and closing persistent sockets on demand (`[ CLOSE SOCKET ]`).
- **Response Panel:** Displays status code, negotiated `RAABTA` mode, payload byte size, round-trip response latency (`ms`), socket reuse status, and verified cache outcome (`HIT`, `MISS`, or `BYPASS (POST)`).
- **Cache Statistics & Activity Log:** Streams real-time hit/miss counters, hit ratio percentage, active non-expired keys in proxy RAM, and a chronological terminal log from port `6001`.

---

## Project Structure

```text
web-server-caching-proxy/
├── protocol.py         # SAMM constants, request/response builders, and message parsers
├── framing.py          # 4-byte length-prefixed TCP framing (send_message / receive_full_message)
├── server.py           # Multi-threaded Origin Web Server listening on port 5000
├── proxy.py            # Multi-threaded In-Memory TTL Caching Proxy listening on port 6000
├── client.py           # Interactive command-line SAMM client (MANGWAO/BHEJO & JARI/BAND)
├── run_proxy.py        # Proxy launcher with runtime cache instrumentation & HTTP telemetry (:6001)
├── gui_backend.py      # Client-side HTTP-to-SAMM TCP bridge server listening on port 8000
├── gui_config.json     # Persisted proxy host and port configuration for the web console
├── measure.py          # 5-trial automated performance benchmark (Cache Miss vs Hit, BAND vs JARI)
├── web/
│   └── index.html      # Terminal-themed single-page web console frontend
└── www/
    ├── index.html      # Default origin server landing page
    └── about.html      # Secondary static page for multi-resource testing
```

---

## Setup & Execution

### Prerequisites
- **Python 3.10+** (uses only the Python Standard Library; no third-party dependencies required).
- All hosts connected to the same local network (LAN or mobile hotspot), with firewall rules allowing inbound TCP traffic on ports `5000`, `6000`, `6001`, and `8000`.

### Step 1: Start the Origin Server (Host 1)
Identify Host 1's LAN IPv4 address (e.g., `192.168.0.103`) and start the server:
```bash
python server.py
```
*Binds to `0.0.0.0:5000`, serves static resources from `./www/`, and logs `BHEJO` submissions to `submissions.txt`.*

### Step 2: Start the Caching Proxy (Host 2)
Identify Host 2's LAN IPv4 address (e.g., `192.168.0.100`) and launch the proxy pointing to Host 1:
```bash
python run_proxy.py --origin-host 192.168.0.103
```
**Optional CLI Arguments:**
- `--origin-port`: Origin server TCP port (default: `5000`)
- `--proxy-host`: Proxy bind address (default: `0.0.0.0`)
- `--proxy-port`: Proxy SAMM listener port (default: `6000`)
- `--telemetry-port`: HTTP telemetry bridge port (default: `6001`)

*(Alternatively, update `ORIGIN_HOST` in `proxy.py` and run `python proxy.py` directly if telemetry is not required.)*

### Step 3: Launch the Client (Host 3)

#### Option A: Web Console (GUI)
1. Start the client-side GUI backend:
   ```bash
   python gui_backend.py
   ```
2. Open `http://localhost:8000` in any web browser.
3. Enter Host 2's IPv4 address (e.g., `192.168.0.100`) in the top configuration bar and click **`[ APPLY PROXY IP ]`**.

#### Option B: Interactive CLI Client
1. Set `HOST` in `client.py` to Host 2's IPv4 address (`"192.168.0.100"`).
2. Run the CLI client:
   ```bash
   python client.py
   ```

---

## Performance Benchmarking

`measure.py` evaluates end-to-end response time (`ms`), spread ($\text{Max} - \text{Min}$), and application-level throughput (`kbps`) across **5 trials** per condition:
1. **Cache Miss (`BAND`):** Fetches 5 distinct uncached files (`/test1.html`–`/test5.html`) over separate TCP connections.
2. **Cache Hit (`BAND`):** Fetches `/test1.html` 5 times from proxy RAM, opening and closing a new TCP connection per request.
3. **Cache Hit (`JARI`):** Fetches `/test1.html` 5 times from proxy RAM over a single reused persistent TCP socket.

To run the benchmark:
1. Ensure `test1.html` through `test5.html` exist inside `./www/` on Host 1.
2. Start `server.py` on Host 1 and a fresh instance of `proxy.py` (or `run_proxy.py`) on Host 2.
3. Update `PROXY_IP` in `measure.py` to Host 2's IPv4 address and execute:
   ```bash
   python measure.py
   ```

---

## API Reference (GUI Bridge & Telemetry)

### Client GUI Bridge (`gui_backend.py` — Port `8000`)
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Serves the web dashboard (`web/index.html`). |
| `GET` / `POST` | `/api/config` | Reads or updates and persists the target Proxy IPv4 configuration. |
| `GET` | `/api/status` | Returns Client LAN IP, socket state, and Proxy/Origin online status. |
| `POST` | `/api/send` | Sends a framed SAMM `MANGWAO` or `BHEJO` request over TCP to the proxy. |
| `POST` | `/api/reset-connection` | Closes an active persistent (`JARI`) client-to-proxy TCP socket. |
| `GET` | `/api/stats` | Fetches live cache hit/miss metrics and active cache entries from Host 2. |
| `GET` / `POST` | `/api/logs` & `/api/clear-logs` | Streams or clears remote proxy activity logs. |

### Proxy Telemetry Server (`run_proxy.py` — Port `6001`)
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/stats` | Returns JSON telemetry (`hits`, `misses`, `hit_rate`, active `entries`, `last_event`). |
| `GET` | `/logs` | Returns the latest 100 timestamped proxy cache and forwarding events. |
| `POST` | `/clear-logs` | Clears the in-memory proxy telemetry log buffer. |