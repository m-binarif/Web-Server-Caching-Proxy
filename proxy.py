
# proxy.py

import socket, time

from protocol import *
from framing import send_message, receive_full_message


# -------------------- Proxy Configuration --------------------

PROXY_HOST = "0.0.0.0"
PROXY_PORT = 6000

ORIGIN_HOST = "192.168.0.103"
ORIGIN_PORT = 5000

CACHE_TTL = 60 # Cache lifetime in seconds

# Store cached GET responses
cache = {}

# Example:
# cache = {
#     "index.html": {
#         "body": b"<html><h1>Welcome to SAMM Server</h1></html>", 
#         "cached_at": 1732059055.12 
#     },
#     "logo.png": {
#         "body": b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR...",
#         "cached_at": 1732059062.85 
#     }
# }

# -------------------- Contact Origin Server --------------------

def contact_origin(method, target, payload):

    origin = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    try:
        origin.settimeout(5)
        origin.connect((ORIGIN_HOST, ORIGIN_PORT))

        # Each origin connection handles one request
        request = build_request(
            method,
            target,
            MODE_CLOSE,
            payload
        )

        send_message(origin, request)

        # Receive origin response
        message = receive_full_message(origin)

        if message is None:
            return CODE_BAD_GATEWAY, MSG_BAD_GATEWAY, b"Origin server closed connection"

        mode, code, description, body = parse_response(message)

        if mode is None or body is None:
            return CODE_BAD_GATEWAY, MSG_BAD_GATEWAY, b"Invalid response from origin"

        return code, description, body

    except (OSError, ConnectionError, ValueError) as error:

        print("Origin server error:", error)

        return CODE_BAD_GATEWAY, MSG_BAD_GATEWAY, b"Origin server unavailable"

    finally:
        origin.close()


# -------------------- Handle Client Connection --------------------

def handle_client(conn, address):

    print(f"\nClient connected: {address}")

    while True:

        try:
            # Receive one complete SAMM request
            message = receive_full_message(conn)

            if message is None:
                break

            # Parse request
            method, target, mode, payload, code, description = parse_request(message)

            # Handle invalid request
            if code != CODE_OK:

                response = build_response(
                    code,
                    description,
                    MODE_CLOSE
                )

                send_message(conn, response)
                break

            # -------------------- GET Request --------------------

            if method == OP_GET:
                current_time = time.time()

                # 1. Immediate Expiration Check
                if target in cache:
                    age = current_time - cache[target]["cached_at"]
                    if age >= CACHE_TTL:
                        print(f"CACHE EXPIRED: {target} (Age: {age:.1f}s)")
                        del cache[target] # Removes stale file, forcing a miss below

                    
                # 2. Handle the Request (Hit vs Miss)
                if target in cache:
                    # CACHE HIT: Resource is present and strictly valid
                    print(f"CACHE HIT: {target}")
                    
                    body = cache[target]["body"]
                    
                    # Hardcode the success status for the response builder
                    code = CODE_OK 
                    description = MSG_OK

                else:
                    # CACHE MISS: Resource was never cached or just expired
                    print(f"CACHE MISS: {target}")

                    code, description, body = contact_origin(
                        method,
                        target,
                        payload
                    )

                    # Cache only successful GET responses
                    if code == CODE_OK:
                        cache[target] = {
                            "body": body,
                            "cached_at": current_time
                        }

            # -------------------- POST Request --------------------

            elif method == OP_POST:

                print(f"FORWARDING POST: {target}")

                code, description, body = contact_origin(
                    method,
                    target,
                    payload
                )

            # -------------------- Send Response to Client --------------------

            response = build_response(
                code,
                description,
                mode,
                body
            )

            send_message(conn, response)

            print(f"Response sent: {code} {description}")

            # Close client connection if requested
            if mode == MODE_CLOSE:
                break

        except (ConnectionError, OSError, ValueError) as error:

            print("Client connection error:", error)
            break

    conn.close()

    print(f"Client disconnected: {address}")


# -------------------- Start Proxy --------------------

def start_proxy():

    proxy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    proxy.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    proxy.bind((PROXY_HOST, PROXY_PORT))
    proxy.listen()

    print(f"SAMM Proxy listening on port {PROXY_PORT}...")

    while True:

        conn, address = proxy.accept()

        handle_client(conn, address)


if __name__ == "__main__":
    start_proxy()
