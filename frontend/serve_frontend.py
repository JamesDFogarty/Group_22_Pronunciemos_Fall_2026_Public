import http.server, os

ROOT = "/home/pronunciemos/Spanish-Pronunciation-Pro/frontend/dist"
PREFIX = "/pronunciemos-app"

class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def translate_path(self, path):
        path = path.split("?", 1)[0].split("#", 1)[0]
        if path.startswith(PREFIX):
            path = path[len(PREFIX):] or "/"
        full = super().translate_path(path)
        # directories and unknown paths fall back to index.html (client-side routing)
        if os.path.isdir(full) or not os.path.exists(full):
            return os.path.join(ROOT, "index.html")
        return full

http.server.ThreadingHTTPServer(("127.0.0.1", 3002), H).serve_forever()