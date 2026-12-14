"""One bounded HTTP exchange in a cancellable, isolated Python child."""

import http.client
import json
import sys
from urllib.parse import urlsplit


def main() -> int:
    endpoint, body, timeout, limit = json.load(sys.stdin.buffer)
    url = urlsplit(endpoint)
    cls = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    conn = cls(url.hostname, url.port, timeout=timeout)
    try:
        if body is None:
            conn.request("GET", "/api/tags")
        else:
            conn.request("POST", "/api/generate", json.dumps(body).encode(), {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            return {401: 11, 403: 11, 404: 12, 429: 13}.get(response.status, 14)
        data = response.read(limit + 1)
        if len(data) > limit:
            return 15
        sys.stdout.buffer.write(data)
        return 0
    except TimeoutError:
        return 16
    except (OSError, http.client.HTTPException):
        return 17
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
