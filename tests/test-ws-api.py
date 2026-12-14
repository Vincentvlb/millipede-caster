#!/usr/bin/env python3

import json
import socket
import sys
import time

import testlib

#
# The /adm/api/v1/net list tells which sessions are WebSocket sessions
# ("websocket": true, absent otherwise), with the usual byte counters.
#

HOST='::1'
WSPORT=2110
PORT=2111

err = 0

def check(cond, what):
  global err
  if not cond:
    print("FAIL:", what)
    err += 1

def sessions():
  body = testlib.admin_get(HOST, PORT, "/adm/api/v1/net")
  if body is None:
    check(False, "API request")
    return []
  return [m for m in json.loads(body.decode()).values() if m.get('mountpoint') == 'TEST1' and m.get('type') == 'client']

source = testlib.open_source((HOST, PORT), "TEST1")

ws = testlib.WSClient((HOST, WSPORT)).connect()
check(ws.request("/TEST1") == 101, "upgrade")

ntrip = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
ntrip.settimeout(30)
ntrip.connect((HOST, PORT))
ntrip.sendall(b"GET /TEST1 HTTP/1.1\r\nUser-Agent: NTRIP test\r\n\r\n")
reply = b''
while b"\r\n\r\n" not in reply:
  reply += ntrip.recv(1000)

packets = [testlib.rtcm_frame(1005, n, i) for i, n in enumerate([19, 125, 300])]
for p in packets:
  source.sendall(p)
  time.sleep(.05)

wire = 0
for p in packets:
  f = ws.recv_frame()
  check(f is not None and f[1] == p, "frame received")
  wire += len(p) + (2 if len(p) < 126 else 4)

def counters():
  l = sessions()
  w = [m for m in l if m.get('websocket')]
  n = [m for m in l if 'websocket' not in m]
  return l, w, n

# The counters are updated before the data is sent: all frames are received
l, w, n = counters()
check(len(l) == 2, "2 client sessions, got %d" % len(l))
check(len(w) == 1 and len(n) == 1, "one WebSocket session and one regular session: %r" % ([m.get('websocket') for m in l],))
check(len(w) == 1 and w[0]['sent_bytes'] >= wire, "WebSocket sent_bytes %d" % w[0]['sent_bytes'])

# What a packet adds to sent_bytes: the payload for a regular client, the payload and the frame header for a WebSocket client
w0, n0 = w[0]['sent_bytes'], n[0]['sent_bytes']
extra = [testlib.rtcm_frame(1077, 100, 1), testlib.rtcm_frame(1077, 500, 2)]
for p in extra:
  source.sendall(p)
  f = ws.recv_frame()
  check(f is not None and f[1] == p, "extra frame received")
time.sleep(.2)
l, w, n = counters()
if len(w) == 1 and len(n) == 1:
  check(w[0]['sent_bytes'] - w0 == sum(len(p) for p in extra) + 2 + 4, "WebSocket sent_bytes delta %d" % (w[0]['sent_bytes'] - w0))
  check(n[0]['sent_bytes'] - n0 == sum(len(p) for p in extra), "NTRIP sent_bytes delta %d" % (n[0]['sent_bytes'] - n0))
else:
  check(False, "sessions after extra packets")

ws.close()
time.sleep(1)
l = sessions()
check(len(l) == 1 and 'websocket' not in l[0], "the WebSocket session is gone: %d sessions" % len(l))
ntrip.close()
source.close()

print()
sys.exit(err)
