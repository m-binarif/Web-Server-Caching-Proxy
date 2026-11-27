import socket
import time
from framing import send_message, receive_full_message
from protocol import build_request, OP_GET, MODE_CLOSE, MODE_PERSISTENT

PROXY_IP = "192.168.0.100"  
PROXY_PORT = 6000

def print_stats(title, times, total_bytes_list):
    avg_time = sum(times) / len(times)
    min_time = min(times)
    max_time = max(times)
    spread = max_time - min_time
    avg_bytes = sum(total_bytes_list) / len(total_bytes_list)
    throughput_kbps = (avg_bytes * 8) / avg_time             # (Bytes * 8 bits) / ms = kbps

    print(f"\n--- {title} ---")
    print(f"5 Trials (ms): {[round(t, 2) for t in times]}")
    print(f"Average Time : {avg_time:.2f} ms")
    print(f"Spread       : {spread:.2f} ms (Min: {min_time:.2f} ms, Max: {max_time:.2f} ms)")
    print(f"Avg Payload  : {avg_bytes:.0f} bytes")
    print(f"Throughput   : {throughput_kbps:.2f} kbps")

# 1. CACHE MISS (Non-Persistent / BAND) 
miss_times, miss_bytes = [], []
for i in range(1, 6):
    t0 = time.perf_counter()
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect((PROXY_IP, PROXY_PORT))
    req = build_request(OP_GET, f"/test{i}.html", MODE_CLOSE)
    send_message(s, req)
    res = receive_full_message(s)
    s.close()
    t1 = time.perf_counter()
    miss_times.append((t1 - t0) * 1000)
    miss_bytes.append(len(res) + 4)  # Response frame size in bytes

print_stats("1. CACHE MISS (BAND Mode)", miss_times, miss_bytes)

# 2. CACHE HIT (Non-Persistent / BAND) 
hit_band_times, hit_band_bytes = [], []
for i in range(1, 6):
    t0 = time.perf_counter()
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect((PROXY_IP, PROXY_PORT))
    req = build_request(OP_GET, "/test1.html", MODE_CLOSE)
    send_message(s, req)
    res = receive_full_message(s)
    s.close()
    t1 = time.perf_counter()
    hit_band_times.append((t1 - t0) * 1000)
    hit_band_bytes.append(len(res) + 4)

print_stats("2. CACHE HIT (BAND / Non-Persistent)", hit_band_times, hit_band_bytes)

# 3. CACHE HIT (Persistent / JARI) 
hit_jari_times, hit_jari_bytes = [], []
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.connect((PROXY_IP, PROXY_PORT))
for i in range(1, 6):
    mode = MODE_CLOSE if i == 5 else MODE_PERSISTENT
    t0 = time.perf_counter()
    req = build_request(OP_GET, "/test1.html", mode)
    send_message(s, req)
    res = receive_full_message(s)
    t1 = time.perf_counter()
    hit_jari_times.append((t1 - t0) * 1000)
    hit_jari_bytes.append(len(res) + 4)
s.close()

print_stats("3. CACHE HIT (JARI / Persistent)", hit_jari_times, hit_jari_bytes)