
# client.py

import socket
import os

from framing import send_message, receive_full_message
from protocol import *


# -------------------- Proxy Configuration --------------------

HOST = "192.168.0.100"
PORT = 6000


# -------------------- Start Client --------------------

def start_client():

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    try:
        # Connect to caching proxy
        client.connect((HOST, PORT))

        print(f"Connected to SAMM Proxy at {HOST}:{PORT}")

        # Interactive request loop
        while True:

            # Select request method
            method = input(
                "\nEnter method (MANGWAO to retrieve, BHEJO to send): "
            ).strip().upper()

            if method not in [OP_GET, OP_POST]:
                print("Invalid method. Please try again.")
                continue

            # Enter resource path
            target = input("Enter filename to request (or type 'exit' to quit): ").strip()

            if target.lower() == "exit":
                break

            # Select connection mode
            mode = input("Enter mode (JARI / BAND): ").strip().upper()

            if mode not in [MODE_PERSISTENT, MODE_CLOSE]:
                print("Invalid mode. Using JARI.")
                mode = MODE_PERSISTENT

            # Get POST data if required
            payload = b""

            if method == OP_POST:
                data = input("Enter data to send: ")
                payload = data.encode("utf-8")

            # Build SAMM request
            try:
                request = build_request(
                    method,
                    target,
                    mode,
                    payload
                )

            except ValueError as error:
                print("Invalid request:", error)
                continue

            # Send request
            send_message(client, request)

            print(f"\nSent: {method} {target}")

            # Receive response
            response = receive_full_message(client)

            if response is None:
                print("Connection closed by server.")
                break

            # Parse response
            response_mode, code, description, body = parse_response(response)

            print(f"\nStatus: {code} {description}")

            # Display or save response
            if code == CODE_OK:

                if method == OP_GET:

                    # Save downloaded resource
                    filename = os.path.basename(target.rstrip("/"))

                    if not filename:
                        filename = "index.html"

                    output_file = "client_downloaded_" + filename

                    with open(output_file, "wb") as file:
                        file.write(body)

                    print(f"Downloaded successfully: {output_file}")

                elif method == OP_POST:

                    print("Server response:", body.decode("utf-8", errors="replace"))

            else:
                print("Request failed.")

                if body:
                    print("Details:", body.decode("utf-8", errors="replace"))

            # Follow the connection mode returned by server
            if response_mode == MODE_CLOSE or response_mode is None:
                print("\nServer closed the connection.")
                break

    except (ConnectionError, OSError) as error:
        print("Network error:", error)

    finally:
        client.close()
        print("\nClient socket closed.")


if __name__ == "__main__":
    start_client()
