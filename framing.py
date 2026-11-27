# framing.py

import struct
import socket

def receive_exactly(sock: socket.socket, size: int) -> bytes:
    """ 
    Receive exactly the requested number of bytes from the TCP socket, 
    looping until the exact size is met.
    
    Example Arguments:git
        size = 4
        
    Example Return:
        b'\\x00\\x00\\x00\\x1a'  (4 bytes representing the integer 26)
    """
    data = b""

    while len(data) < size:
        chunk = sock.recv(size - len(data))

        if not chunk:
            if len(data) == 0:
                return None  # Connection closed cleanly by the other side
            
            raise ConnectionError(f"Connection closed mid-message. Expected {size} bytes, got {len(data)}.")

        data += chunk

    return data


def send_message(sock: socket.socket, message: bytes) -> None:
    """
    Prepends a 4-byte network-byte-order (big-endian) integer representing 
    the total message length, then sends the complete frame over the socket.
    
    Example Arguments:
        sock = <socket.socket object>
        message = b'SAMM SAWAL MANGWAO index.html\\r\\nRAABTA: JARI\\r\\nDATA-SIZE: 0\\r\\n\\r\\n'
        
    Example Return:
        None (Data is transmitted directly over the socket)
    """
    if not isinstance(message, bytes):
        raise TypeError("Message must be encoded to bytes before sending.")

    # Pack the total message length into a 4-byte unsigned integer (big-endian)
    length_prefix = struct.pack("!I", len(message))

    # sendall guarantees the prefix and the message are fully transmitted
    sock.sendall(length_prefix + message)


def receive_full_message(sock: socket.socket) -> bytes:
    """
    Reads the 4-byte length prefix to determine the exact frame size, 
    then performs a bulk read for the complete SAMM message payload.
    
    Example Arguments:
        sock = <socket.socket object>
        
    Example Return:
        b'SAMM SAWAL MANGWAO index.html\\r\\nRAABTA: JARI\\r\\nDATA-SIZE: 0\\r\\n\\r\\n'
    """
    # 1. Read exactly 4 bytes to get the prefix
    prefix = receive_exactly(sock, 4)

    if prefix is None:
        return None

    # 2. Unpack the 4 bytes back into a standard Python integer
    message_length = struct.unpack("!I", prefix)[0]

    if message_length == 0:
        raise ValueError("Received an empty SAMM message (0 bytes).")

    # 3. Read the exact payload size in bulk
    message = receive_exactly(sock, message_length)

    if message is None:
        raise ConnectionError("Connection closed before the full message could be downloaded.")

    return message