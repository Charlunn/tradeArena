"""A paused accept loop must retain a bounded training-client connection burst."""
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import socket
from threading import Thread
import unittest

from arena import server as api


class HttpAcceptBurstTests(unittest.TestCase):
    def test_twenty_four_queued_clients_connect_then_receive_http_responses(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = b'{"synthetic":true}'
                self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server_class = getattr(api, 'ArenaHTTPServer', ThreadingHTTPServer)
        http = server_class(('127.0.0.1', 0), Handler)
        clients, thread = [], None
        try:
            def connect(_):
                client = socket.socket()
                client.settimeout(.5)
                try:
                    client.connect(http.server_address)
                    return client
                except OSError:
                    client.close()
                    return None

            # No accept loop yet: measure the real kernel queue, not a mocked
            # sleep in an economic request or an assertion on a class constant.
            with ThreadPoolExecutor(24) as pool:
                clients = list(pool.map(connect, range(24)))
            self.assertEqual(sum(client is not None for client in clients), 24)
            thread = Thread(target=http.serve_forever, kwargs={'poll_interval': .01})
            thread.start()

            def request(client):
                client.settimeout(5)
                client.sendall(b'GET /synthetic HTTP/1.0\r\nHost: localhost\r\n\r\n')
                response = b''
                while block := client.recv(4096):
                    response += block
                return response

            with ThreadPoolExecutor(24) as pool:
                responses = list(pool.map(request, clients))
            self.assertTrue(all(response.startswith(b'HTTP/1.0 200') for response in responses))
            self.assertTrue(all(response.endswith(b'{"synthetic":true}') for response in responses))
        finally:
            for client in clients:
                if client is not None:
                    client.close()
            if thread is not None:
                http.shutdown()
                thread.join(timeout=5)
            http.server_close()


if __name__ == '__main__':
    unittest.main()
