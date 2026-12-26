#  coding: utf-8
"""A small local HTTP proxy that lets connections reach only the public internet.

The MCP server sends all its traffic through it - Chrome (pages, iframes, images, scripts), image
downloads and yt-dlp - so the rule is enforced when a connection is made, not only when an address is
checked beforehand. That closes three gaps a pre-check leaves open:
- DNS rebinding: a name that resolves to a public address when checked and a private one when used.
  Here the name is resolved once and the connection goes to exactly that address.
- Content embedded in a public page (an iframe or image from 192.168.x.x or localhost).
- Redirects followed by a downloader that resolves names itself.

Chrome must be started with --proxy-bypass-list=<-loopback> (it otherwise skips proxies for localhost).
"""

import ipaddress
import socket
import threading
from collections import deque
from urllib.parse import urlsplit

ALLOWED_PORTS = frozenset([80, 443, 8080, 8443])
MAX_HEAD = 65536
CONNECT_TIMEOUT = 20


def public_address(address):
    """True for an address on the public internet (not private, loopback, link-local, metadata, ...)."""
    try:
        return ipaddress.ip_address(address.split('%')[0]).is_global
    except ValueError:
        return False


def _split_host_port(target, default_port):
    if target.startswith('['):  # [ipv6]:port
        host, _, rest = target[1:].partition(']')
        port = rest[1:] if rest.startswith(':') else ''
    else:
        host, _, port = target.rpartition(':') if target.count(':') == 1 else (target, '', '')
    return host, int(port) if port else default_port


class EgressGuard(object):

    def __init__(self, allow_private=False, upstream=None, resolver=None, is_allowed=None,
                 ports=ALLOWED_PORTS):
        """upstream: optional 'host:port' of an HTTP proxy to send the (checked) traffic through.
        resolver and is_allowed are replaceable for tests."""
        self.allow_private = allow_private
        self.upstream = _split_host_port(upstream.split('://')[-1].rstrip('/'), 8080) if upstream else None
        self.resolver = resolver or socket.getaddrinfo
        self.is_allowed = is_allowed or public_address
        self.ports = ports
        self.blocked = deque(maxlen=50)  # (host, reason) of recent refusals, newest last
        self.connections = 0              # connections handled (allowed or refused)
        self._server = None

    # ---- life cycle ----
    def start(self):
        """Start listening on a free port of 127.0.0.1; returns 'host:port' for --proxy-server."""
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind(('127.0.0.1', 0))
        self._server.listen(128)
        thread = threading.Thread(target=self._accept, name='cuttings-egress-guard', daemon=True)
        thread.start()
        return '127.0.0.1:%d' % self._server.getsockname()[1]

    def stop(self):
        if self._server is not None:
            try:
                self._server.close()
            except OSError:
                pass
            self._server = None

    def _accept(self):
        while self._server is not None:
            try:
                client, _ = self._server.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(client,), daemon=True).start()

    # ---- policy ----
    def check(self, host, port):
        """The address to connect to, or raises PermissionError with the reason."""
        if port not in self.ports:
            raise PermissionError('port %d is not allowed' % port)
        try:
            infos = self.resolver(host, port, 0, socket.SOCK_STREAM)
        except (socket.gaierror, UnicodeError, OSError):
            raise PermissionError('%s does not resolve' % host)
        addresses = [info[4][0] for info in infos]
        if not addresses:
            raise PermissionError('%s does not resolve' % host)
        if not self.allow_private:
            for address in addresses:
                if not self.is_allowed(address):
                    raise PermissionError('%s is a private network address (%s)' % (host, address))
        return addresses[0]

    # ---- one client connection ----
    def _handle(self, client):
        upstream_socket = None
        self.connections += 1
        try:
            client.settimeout(30)
            head = b''
            while b'\r\n\r\n' not in head:
                chunk = client.recv(4096)
                if not chunk:
                    return
                head += chunk
                if len(head) > MAX_HEAD:
                    return self._refuse(client, 'request too large', status=431)
            head, rest = head.split(b'\r\n\r\n', 1)
            lines = head.decode('latin-1').split('\r\n')
            method, target, version = (lines[0].split(' ') + ['', ''])[:3]

            if method.upper() == 'CONNECT':
                host, port = _split_host_port(target, 443)
                request = None
            else:
                parts = urlsplit(target)
                if parts.scheme != 'http' or not parts.hostname:
                    return self._refuse(client, 'only http:// requests and https tunnels are allowed', status=400)
                host, port = parts.hostname, parts.port or 80
                path = (parts.path or '/') + ('?' + parts.query if parts.query else '')
                # one request per connection: a reused connection could otherwise carry a
                # second request for another host past the check
                headers = [line for line in lines[1:] if line and not line.lower().startswith(
                    ('proxy-connection:', 'proxy-authorization:', 'connection:', 'keep-alive:'))]
                request = ('%s %s %s\r\n%s\r\nConnection: close\r\n\r\n' % (
                    method, path, version or 'HTTP/1.1', '\r\n'.join(headers))).encode('latin-1') + rest
                rest = b''

            try:
                address = self.check(host, port)
            except PermissionError as e:
                self.blocked.append((host, str(e)))
                return self._refuse(client, str(e))

            if self.upstream:
                upstream_socket = socket.create_connection(self.upstream, timeout=CONNECT_TIMEOUT)
                upstream_socket.sendall(('CONNECT %s:%d HTTP/1.1\r\nHost: %s:%d\r\n\r\n' % (
                    host, port, host, port)).encode('latin-1'))
                reply = b''
                while b'\r\n\r\n' not in reply:
                    chunk = upstream_socket.recv(4096)
                    if not chunk:
                        return self._refuse(client, 'the upstream proxy closed the connection', status=502)
                    reply += chunk
                if b' 200' not in reply.split(b'\r\n', 1)[0]:
                    return self._refuse(client, 'the upstream proxy refused the connection', status=502)
            else:
                upstream_socket = socket.create_connection((address, port), timeout=CONNECT_TIMEOUT)

            if request is None:
                client.sendall(b'HTTP/1.1 200 Connection established\r\n\r\n')
                if rest:
                    upstream_socket.sendall(rest)
            else:
                upstream_socket.sendall(request)
            client.settimeout(None)
            upstream_socket.settimeout(None)
            other = threading.Thread(target=self._pipe, args=(client, upstream_socket), daemon=True)
            other.start()
            self._pipe(upstream_socket, client)
            other.join(5)
        except (OSError, ValueError):
            pass
        finally:
            for sock in (client, upstream_socket):
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass

    def _refuse(self, client, reason, status=403):
        body = ('Blocked by cuttings: %s\n' % reason).encode('utf-8')
        try:
            client.sendall(('HTTP/1.1 %d Blocked\r\nContent-Type: text/plain; charset=utf-8\r\n'
                            'Content-Length: %d\r\nConnection: close\r\n\r\n' % (status, len(body))).encode('latin-1')
                           + body)
        except OSError:
            pass

    @staticmethod
    def _pipe(source, destination):
        try:
            while True:
                data = source.recv(65536)
                if not data:
                    break
                destination.sendall(data)
        except OSError:
            pass
        finally:
            try:
                destination.shutdown(socket.SHUT_WR)
            except OSError:
                pass
