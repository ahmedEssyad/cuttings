"""Tests for the egress guard: a local proxy that only connects to public addresses, checked when the
connection is made. Real sockets against a local test server; name resolution is replaced so that
'public.test' and 'private.test' resolve where the test wants."""

import http.server
import socket
import threading
import unittest
import urllib.error
import urllib.request

from cuttings.browser.egress_guard import EgressGuard, public_address


class Handler(http.server.BaseHTTPRequestHandler):
    seen_headers = []

    def do_GET(self):
        Handler.seen_headers.append(dict(self.headers))
        body = b'hello from ' + self.path.encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class TestEgressGuard(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        names = {'public.test': '127.0.0.1', 'private.test': '10.0.0.1', 'metadata.test': '169.254.169.254'}

        def resolver(host, port, family=0, kind=0):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (names.get(host, host), port))]

        # in this test only the local test server counts as "public"
        self.guard = EgressGuard(resolver=resolver, is_allowed=lambda address: address == '127.0.0.1',
                                 ports={80, 443, self.port})
        self.proxy = self.guard.start()
        self.addCleanup(self.guard.stop)
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({'http': 'http://' + self.proxy}))

    def get(self, url):
        try:
            response = self.opener.open(url, timeout=5)
            return response.status, response.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def tunnel(self, target, request=None):
        sock = socket.create_connection(tuple(self.proxy.split(':')[:1]) + (int(self.proxy.split(':')[1]),), timeout=5)
        sock.sendall(('CONNECT %s HTTP/1.1\r\nHost: %s\r\n\r\n' % (target, target)).encode())
        reply = sock.recv(4096)
        if request and b' 200 ' in reply.split(b'\r\n')[0] + b' ':
            sock.sendall(request)
            data = b''
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                data += chunk
            reply += data
        sock.close()
        return reply

    def test_public_address_is_reached(self):
        status, body = self.get('http://public.test:%d/page' % self.port)
        self.assertEqual((status, body), (200, b'hello from /page'))

    def test_private_and_metadata_addresses_are_refused(self):
        for host in ('private.test', 'metadata.test'):
            status, body = self.get('http://%s:%d/' % (host, self.port))
            self.assertEqual(status, 403, host)
            self.assertIn(b'private network address', body)
        self.assertEqual([host for host, _ in self.guard.blocked], ['private.test', 'metadata.test'])

    def test_tunnel_checks_too(self):
        request = b'GET /tunnelled HTTP/1.1\r\nHost: public.test\r\nConnection: close\r\n\r\n'
        reply = self.tunnel('public.test:%d' % self.port, request)
        self.assertIn(b'200 Connection established', reply)
        self.assertIn(b'hello from /tunnelled', reply)
        self.assertIn(b'403', self.tunnel('private.test:443').split(b'\r\n')[0])

    def test_ports_are_limited(self):
        self.assertIn(b'403', self.tunnel('public.test:22').split(b'\r\n')[0])

    def test_one_request_per_connection(self):
        Handler.seen_headers = []
        self.get('http://public.test:%d/x' % self.port)
        self.assertEqual(Handler.seen_headers[-1].get('Connection'), 'close')
        self.assertNotIn('Proxy-Connection', Handler.seen_headers[-1])

    def test_only_http_and_tunnels(self):
        sock = socket.create_connection(('127.0.0.1', int(self.proxy.split(':')[1])), timeout=5)
        sock.sendall(b'GET ftp://public.test/x HTTP/1.1\r\n\r\n')
        self.assertIn(b'400', sock.recv(4096).split(b'\r\n')[0])
        sock.close()


class TestPublicAddress(unittest.TestCase):

    def test_addresses(self):
        for address in ['127.0.0.1', '10.1.2.3', '172.16.0.1', '192.168.1.1', '169.254.169.254', '100.64.0.1',
                        '0.0.0.0', '::1', 'fe80::1', 'fc00::1', 'not an address']:
            self.assertFalse(public_address(address), address)
        for address in ['8.8.8.8', '93.184.216.34', '2606:4700:4700::1111']:
            self.assertTrue(public_address(address), address)


if __name__ == '__main__':
    unittest.main()
