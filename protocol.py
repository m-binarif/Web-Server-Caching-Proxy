# protocol.py

# -------------------- Protocol Constants --------------------

# Message types
MSG_REQ = "SAMM SAWAL"
MSG_RES = "SAMM JAWAB"

# Operations
OP_GET = "MANGWAO"
OP_POST = "BHEJO"

# Connection modes
MODE_PERSISTENT = "JARI"
MODE_CLOSE = "BAND"

# Headers
HDR_CONNECTION = "RAABTA"
HDR_DATA_SIZE = "DATA-SIZE"

# Separate headers from body
HEADER_END = b"\r\n\r\n"

# Status codes
CODE_OK = "804"
MSG_OK = "OK"

CODE_BAD_REQUEST = "400"
MSG_BAD_REQUEST = "Bad-Request"

CODE_BAD_FORMAT = "410"
MSG_BAD_FORMAT = "Bad-Format"

CODE_NOT_FOUND = "420"
MSG_NOT_FOUND = "Not-Found"

CODE_BAD_GATEWAY = "502"
MSG_BAD_GATEWAY = "Bad-Gateway"

CODE_TOO_LARGE = "430"
MSG_TOO_LARGE = "Payload-Too-Large"

# -------------------- Build Request --------------------

def build_request(method, target, mode, payload=b""):
    """
    Constructs a SAMM request message (SAWAL) by appending headers and an optional payload.
    Raises ValueError if invalid arguments are passed locally.
    
    Example Arguments:
        method = "MANGWAO"
        target = "index.html"
        mode = "JARI"
        payload = b""
        
    Example Return:
        b'SAMM SAWAL MANGWAO index.html\\r\\nRAABTA: JARI\\r\\nDATA-SIZE: 0\\r\\n\\r\\n'
    """
    if method not in [OP_GET, OP_POST]:
        raise ValueError(f'{MSG_BAD_REQUEST}: Invalid method')

    if mode not in [MODE_PERSISTENT, MODE_CLOSE]:
        raise ValueError(f'{MSG_BAD_REQUEST}: Invalid connection mode')

    if method == OP_GET and payload:
        raise ValueError(f'{MSG_BAD_REQUEST}: GET request cannot contain a body')

    header = (
        f"{MSG_REQ} {method} {target}\r\n"
        f"{HDR_CONNECTION}: {mode}\r\n"
        f"{HDR_DATA_SIZE}: {len(payload)}"
    )

    message_bytes = header.encode("utf-8") + HEADER_END + payload

    return message_bytes


# -------------------- Build Response --------------------

def build_response(code, description, mode, payload=b""):
    """
    Constructs a SAMM response message (JAWAB) by appending status codes, headers, and payload data.
    Raises ValueError if invalid arguments are passed locally.
    
    Example Arguments:
        code = "804"
        description = "OK"
        mode = "BAND"
        payload = b"<html>Hello</html>"
        
    Example Return:
        b'SAMM JAWAB 804 OK\\r\\nRAABTA: BAND\\r\\nDATA-SIZE: 18\\r\\n\\r\\n<html>Hello</html>'
    """
    # Remove this if considering that server, cache always builds right response.
    if mode not in [MODE_PERSISTENT, MODE_CLOSE]:
        raise ValueError(f'{MSG_BAD_REQUEST}: Invalid connection mode')

    header = (
        f"{MSG_RES} {code} {description}\r\n"
        f"{HDR_CONNECTION}: {mode}\r\n"
        f"{HDR_DATA_SIZE}: {len(payload)}"
    )

    message_bytes = header.encode("utf-8") + HEADER_END + payload

    return message_bytes


# -------------------- Common Message Parser --------------------

def parse_message(message):
    """Splits raw SAMM bytes into (start_line, headers, body). Raises ValueError on invalid format."""
    if HEADER_END not in message:
        raise ValueError("Missing header delimiter")

    try:
        header_part, body = message.split(HEADER_END, 1)
        lines = header_part.decode("utf-8").split("\r\n")
    except UnicodeDecodeError:
        raise ValueError("Invalid header encoding")

    start_line = lines[0]
    headers = {}

    for line in lines[1:]:
        if ":" not in line:
            raise ValueError("Malformed header line")
        name, value = line.split(":", 1)
        headers[name.strip()] = value.strip()

    if HDR_DATA_SIZE not in headers:
        raise ValueError("Missing DATA-SIZE header")

    try:
        expected_size = int(headers[HDR_DATA_SIZE])
    except ValueError:
        raise ValueError("Invalid DATA-SIZE value")

    if len(body) != expected_size:
        raise ValueError("Invalid body size")

    return start_line, headers, body


# -------------------- Parse Request --------------------

def parse_request(message):
    """
    Validates the protocol grammar and extracts standard components from an incoming SAMM SAWAL request.
    
    Example Arguments:
        message = b'SAMM SAWAL MANGWAO index.html\\r\\nRAABTA: JARI\\r\\nDATA-SIZE: 0\\r\\n\\r\\n'
        
    Example Return:
        ('MANGWAO', 'index.html', 'JARI', b'', '804', 'OK')
    """
    try:
        start_line, headers, payload = parse_message(message)
    except ValueError as e:
        # Catches ValueError, KeyError, missing delimiters, etc. from parse_message
        return None, None, None, None, CODE_BAD_FORMAT, f"{MSG_BAD_FORMAT}: {e}"
    
    parts = start_line.split(maxsplit=3)

    if len(parts) != 4:
        return None, None, None, None, CODE_BAD_FORMAT, f'{MSG_BAD_REQUEST}: Invalid request line'

    protocol, message_type, method, target = parts

    if protocol != "SAMM" or message_type != "SAWAL":
        return None, None, None, None, CODE_BAD_FORMAT, f'{MSG_BAD_REQUEST}: Invalid request type'

    if method not in [OP_GET, OP_POST]:
        return None, None, None, None, CODE_BAD_FORMAT, f'{MSG_BAD_REQUEST}: Invalid method'

    mode = headers.get(HDR_CONNECTION)

    if mode not in [MODE_PERSISTENT, MODE_CLOSE]:
        return None, None, None, None, CODE_BAD_FORMAT, f'{MSG_BAD_REQUEST}: Invalid connection mode'

    if method == OP_GET and payload:
        return None, None, None, None, CODE_BAD_FORMAT, f'{MSG_BAD_REQUEST}: GET request cannot contain a body'

    return method, target, mode, payload, CODE_OK, MSG_OK


# -------------------- Parse Response --------------------

def parse_response(message):
    """
    Validates the protocol grammar and extracts status codes and components from an incoming SAMM JAWAB response.
    
    Example Arguments:
        message = b'SAMM JAWAB 804 OK\\r\\nRAABTA: BAND\\r\\nDATA-SIZE: 4\\r\\n\\r\\ndata'
        
    Example Return:
        ('BAND', '804', 'OK', b'data')
    """
    try:
        start_line, headers, payload = parse_message(message)
    except ValueError as e:
        # Catches ValueError, KeyError, missing delimiters, etc. from parse_message
        return None, CODE_BAD_FORMAT, f"{MSG_BAD_FORMAT}: {e}", None

    parts = start_line.split(maxsplit=3)

    if len(parts) != 4:
        return None, CODE_BAD_FORMAT, f'{MSG_BAD_REQUEST}: Invalid response line', None

    protocol, message_type, code, description = parts

    if protocol != "SAMM" or message_type != "JAWAB":
        return None, CODE_BAD_FORMAT,f'{MSG_BAD_REQUEST}: Invalid response type', None

    mode = headers.get(HDR_CONNECTION)

    if mode not in [MODE_PERSISTENT, MODE_CLOSE]:
        return None, CODE_BAD_FORMAT, f'{MSG_BAD_REQUEST}: Invalid connection mode', None

    return mode, code, description, payload