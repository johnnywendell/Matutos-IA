from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


def serve(test, reply):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            mime, body = reply(self.path)
            data = body.encode() if isinstance(body, str) else body
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    worker.start()

    def close():
        server.shutdown()
        worker.join()
        server.server_close()

    test.addCleanup(close)
    return f"http://127.0.0.1:{server.server_port}", requests
