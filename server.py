
# server.py

import socket
import os

from protocol import *
from framing import send_message, receive_full_message


# -------------------- Server Configuration --------------------

HOST = "0.0.0.0"
PORT = 5000

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_ROOT = os.path.join(BASE_DIR, "www")
SUBMISSIONS_FILE = os.path.join(BASE_DIR, "submissions.txt")

MAX_FILE_SIZE = 4294967295 # Max payload size ~ 4 GB
# MAX_FILE_SIZE = 4 # for testing
# -------------------- Handle GET Request --------------------

def handle_get(target):

    if target == "/":
        target = "/index.html"

    # Locate the requested file inside www
    file_path = os.path.abspath(
        os.path.join(WEB_ROOT, target.lstrip("/"))
    )

    # Prevent access outside the www directory
    try:
        if os.path.commonpath([WEB_ROOT, file_path]) != WEB_ROOT:
            return CODE_BAD_FORMAT, MSG_BAD_FORMAT, b"Invalid file path"
    except ValueError:
        return CODE_BAD_FORMAT, MSG_BAD_FORMAT, b"Invalid file path"

    # FILE SIZE CHECK HERE BEFORE OPENING
    try:
        # Check size before reading into memory
        file_size = os.path.getsize(file_path)
        
        # If file is larger than the 4-byte prefix capacity, return custom 410 error
        if file_size > MAX_FILE_SIZE:
            return CODE_TOO_LARGE, MSG_TOO_LARGE, b"Requested file exceeds 4GB limit"
            
    except FileNotFoundError:
        return CODE_NOT_FOUND, MSG_NOT_FOUND, b"Resource not found"


    try:
        with open(file_path, "rb") as file:
            content = file.read()

        return CODE_OK, MSG_OK, content

    except FileNotFoundError:
        return CODE_NOT_FOUND, MSG_NOT_FOUND, b"Resource not found"


# -------------------- Handle POST Request --------------------

def handle_post(target, payload):

    if target != "/submit":
        return CODE_NOT_FOUND, MSG_NOT_FOUND, b"Unknown POST endpoint"

    # Store the submitted data
    with open(SUBMISSIONS_FILE, "ab") as file:
        file.write(payload + b"\n")

    return CODE_OK, MSG_OK, b"Data received successfully"


# -------------------- Handle Client Connection --------------------

def handle_client(conn, address):

    print(f"\nConnected: {address}")

    while True:

        try:
            # Receive one complete SAMM message
            message = receive_full_message(conn)

            if message is None:
                break

            # Parse the SAMM request
            method, target, mode, payload, code, description = parse_request(message)

            # Handle invalid requests
            if code != CODE_OK:

                response = build_response(
                    code,
                    description,
                    MODE_CLOSE
                )

                send_message(conn, response)
                break

            # Perform the requested operation
            if method == OP_GET:
                code, description, body = handle_get(target)

            elif method == OP_POST:
                code, description, body = handle_post(target, payload)

            # Build and send the response
            response = build_response(
                code,
                description,
                mode,
                body
            )

            send_message(conn, response)

            print(f"{method} {target} -> {code} {description}")

            # Close connection if requested
            if mode == MODE_CLOSE:
                break

        except (ConnectionError, OSError, ValueError) as error:
            print("Connection error:", error)
            break

    conn.close()
    print(f"Disconnected: {address}")


# -------------------- Start Server --------------------

def start_server():

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    server.bind((HOST, PORT))
    server.listen()

    print(f"SAMM Server listening on port {PORT}...")

    while True:

        conn, address = server.accept()

        handle_client(conn, address)


if __name__ == "__main__":
    start_server()
