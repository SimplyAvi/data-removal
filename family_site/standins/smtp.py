"""A stand-in mail server for the simulation and its tests: encrypted from the first byte, with a login,
and it keeps every message it is given instead of delivering it anywhere."""

import base64
import email
import email.policy
import os
import secrets
import socket
import socketserver
import ssl
import subprocess
import tempfile
import threading
from pathlib import Path


def make_certificate(folder):
    """A self-signed certificate for localhost, so the letters tool's real certificate check runs."""
    cert, key = Path(folder) / 'cert.pem', Path(folder) / 'key.pem'
    # Each certificate gets its own subject: OpenSSL 3.5 trusts only one of two self-signed certificates that share a
    # subject in one trust file, and a test may trust two stand-in servers from one file.
    subject = '/O=Stand-in ' + secrets.token_hex(8) + '/CN=localhost'
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', subject,
                    '-addext', 'subjectAltName=DNS:localhost,IP:127.0.0.1', '-keyout', str(key), '-out', str(cert)],
                   check=True, capture_output=True)
    return cert, key


class StandInMail:
    def __init__(self, folder, user, password, more_users=()):
        self.cert, self.key = make_certificate(folder)
        self.users, self.password = {user, *more_users}, password
        self.messages = []
        self.refused_logins = 0
        self.refused_recipients = set()  # addresses the server answers with 550, as a real one does for a dead mailbox
        self.lock = threading.Lock()
        outer = self
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(self.cert), str(self.key))

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                try:
                    outer.session(self, context)
                except (OSError, ssl.SSLError):
                    pass

        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        self.server = Server(('127.0.0.1', 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def hostport(self):
        return 'localhost:' + str(self.port)

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def session(self, handler, context):
        secure = context.wrap_socket(handler.request, server_side=True)
        try:
            self.talk(secure)
        finally:
            secure.close()

    def talk(self, secure):
        reader, writer = secure.makefile('rb'), secure.makefile('wb')

        def say(text):
            writer.write((text + '\r\n').encode())
            writer.flush()

        def line():
            return reader.readline().decode('utf-8', 'replace').rstrip('\r\n')
        say('220 localhost stand-in ready')
        signed_in, sender, recipients = False, '', []
        while True:
            text = line()
            if not text:
                return
            verb = text.split(' ', 1)[0].upper()
            if verb in ('EHLO', 'HELO'):
                say('250-localhost')
                say('250 AUTH PLAIN LOGIN')
            elif verb == 'AUTH':
                parts = text.split()
                if parts[1].upper() == 'PLAIN':
                    blob = parts[2] if len(parts) > 2 else (say('334 ') or line())
                    _, user, password = base64.b64decode(blob).decode().split('\0')
                else:
                    say('334 VXNlcm5hbWU6')
                    user = base64.b64decode(line()).decode()
                    say('334 UGFzc3dvcmQ6')
                    password = base64.b64decode(line()).decode()
                signed_in = user in self.users and password == self.password
                if not signed_in:
                    with self.lock:
                        self.refused_logins += 1
                say('235 ok' if signed_in else '535 login refused')
            elif verb == 'MAIL':
                sender, recipients = text.split(':', 1)[1].strip().strip('<>'), []
                say('250 ok' if signed_in else '530 log in first')
            elif verb == 'RCPT':
                recipients.append(text.split(':', 1)[1].strip().strip('<>'))
                say('550 5.1.1 no such mailbox' if recipients[-1] in self.refused_recipients else '250 ok')
            elif verb == 'DATA':
                say('354 go ahead')
                chunks = []
                while True:
                    row = reader.readline()
                    if row in (b'.\r\n', b''):
                        break
                    chunks.append(row[1:] if row.startswith(b'..') else row)
                message = email.message_from_bytes(b''.join(chunks), policy=email.policy.default)
                with self.lock:
                    self.messages.append({'from': sender, 'to': list(recipients), 'subject': str(message['Subject']),
                                          'body': message.get_body(('plain',)).get_content() if message.get_body(('plain',)) else ''})
                say('250 queued')
            elif verb == 'QUIT':
                say('221 bye')
                return
            else:
                say('250 ok')

    def mail_to(self, address, since=0):
        with self.lock:
            return [m for m in self.messages[since:] if address in m['to']]
