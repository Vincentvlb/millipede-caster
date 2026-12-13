#!/usr/bin/env python3

import socket
import sys
import time

#
# http_header_timeout (3 s in caster13.yaml) limits the total time to receive the request line
# and the headers, even if the client keeps sending bytes before the read timeout (10 s).
#

HOST='::1'
PORT=2117

err = 0

def check(cond, what):
  global err
  if not cond:
    print("FAIL:", what)
    err += 1

def connect():
  s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
  s.settimeout(15)
  s.connect((HOST, PORT))
  return s

def read_reply(s):
  """Read one HTTP reply with a Content-Length; returns (status line, body length) or (None, 0) on close"""
  buf = b''
  try:
    while b'\r\n\r\n' not in buf:
      d = s.recv(4096)
      if not d:
        return (buf.split(b'\r\n')[0] or None, 0)
      buf += d
    head, rest = buf.split(b'\r\n\r\n', 1)
    n = 0
    for l in head.split(b'\r\n')[1:]:
      if l.lower().startswith(b'content-length:'):
        n = int(l.split(b':')[1])
    while len(rest) < n:
      d = s.recv(4096)
      if not d:
        break
      rest += d
    return (head.split(b'\r\n')[0], len(rest))
  except socket.timeout:
    return (None, -1)

REQ = b"GET / HTTP/1.1\r\nHost: localhost\r\nUser-Agent: NTRIP test\r\nNtrip-Version: Ntrip/2.0\r\n"

# A normal request
s = connect()
s.sendall(REQ + b"Connection: close\r\n\r\n")
st, n = read_reply(s)
check(st is not None and st.startswith(b"HTTP/1.1 200"), "normal request: %r" % (st,))
s.close()

# Slow, but within the deadline: 1 byte every 50 ms
s = connect()
for b in REQ + b"Connection: close\r\n\r\n":
  s.sendall(bytes([b]))
  time.sleep(.01)
st, n = read_reply(s)
check(st is not None and st.startswith(b"HTTP/1.1 200"), "slow request within the deadline: %r" % (st,))
s.close()

# A drip: 1 byte per second keeps the connection "active" for the read timeout,
# but not beyond the header deadline
s = connect()
t0 = time.time()
s.sendall(b"GET / HTTP/1.1\r\n")
closed = None
for i in range(9):
  time.sleep(1)
  try:
    s.sendall(b"X-Slow-%d: " % i)
  except OSError:
    closed = time.time() - t0
    break
  s.settimeout(0.05)
  try:
    d = s.recv(4096)
    closed = time.time() - t0
    check(d.startswith(b"HTTP/1.1 408"), "drip: reply %r" % (d[:40],))
    break
  except socket.timeout:
    pass
  except OSError:
    closed = time.time() - t0
    break
check(closed is not None, "drip: connection not closed after 9 s")
check(closed is not None and 3 <= closed <= 6, "drip: closed after %s s" % closed)
s.close()

# Same with a partial request line
s = connect()
t0 = time.time()
closed = None
for i in range(9):
  try:
    s.sendall(b"G")
  except OSError:
    closed = time.time() - t0
    break
  time.sleep(1)
  s.settimeout(0.05)
  try:
    d = s.recv(4096)
    closed = time.time() - t0
    break
  except socket.timeout:
    pass
  except OSError:
    closed = time.time() - t0
    break
check(closed is not None and closed <= 6, "drip of the request line: closed after %s s" % closed)
s.close()

# A keep-alive connection is idle for longer than the deadline between two requests: the deadline
# only applies to the time taken to send a request
s = connect()
s.sendall(REQ + b"Connection: keep-alive\r\n\r\n")
st, n = read_reply(s)
check(st is not None and st.startswith(b"HTTP/1.1 200"), "keep-alive, first request: %r" % (st,))
time.sleep(4.5)
s.sendall(REQ + b"Connection: keep-alive\r\n\r\n")
st, n = read_reply(s)
check(st is not None and st.startswith(b"HTTP/1.1 200"), "keep-alive, second request after a pause: %r" % (st,))
s.close()

# The caster still works
s = connect()
s.sendall(REQ + b"Connection: close\r\n\r\n")
st, n = read_reply(s)
check(st is not None and st.startswith(b"HTTP/1.1 200"), "caster alive: %r" % (st,))
s.close()

print()
sys.exit(err)
