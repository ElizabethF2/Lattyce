import os, androidhelper, thread, subprocess, base64, traceback, pty, socket, threading, cStringIO

# WiFi Options
USE_WIFI = False
WIFI_PORT = 7691

LATTYCE_UUID = '55a48cab-6433-44ed-9c06-ca8e548248e1'
logo = """
  \   \  /   /
   \   \/   /
     LATTYCE
   /   /\   \
  /   /  \   \

"""


class ThreadSafeStream(object):
  def __init__(self):
    self.lock = threading.Lock()
    self.stream = cStringIO.StringIO()
    self.closed = False
  def put(self, i):
    with self.lock:
      self.stream.write(i)
  def dump(self):
    with self.lock:
      self.stream.seek(0)
      b = self.stream.read()
      self.stream = cStringIO.StringIO()
      return b

class ThreadSafeQueue(object):
  def __init__(self):
    self.lock = threading.Lock()
    self.q = []
    self.closed = False
  def put(self, i):
    with self.lock:
      self.q.append(i)
  def dump(self):
    with self.lock:
      b = self.q
      self.q = []
      return b

def pty_output_worker(p, q):
  while True:
    try:
      q.put(os.read(p, 1))
    except OSError:
      break


def tcp_output_worker(sock, q):
  while True:
    try:
      q.put(sock.recv(1024))
    except socket.error as ex:
      q.closed = True
      break

def udp_output_worker(sock, addr, q):
  while True:
    try:
      d, a = sock.recvfrom(1024)
      if a == addr:
        q.put(d)
    except socket.error as ex:
      q.closed = True
      break

def read_until_delim(conn):
  r = cStringIO.StringIO()
  while True:
    if not USE_WIFI:
      c = base64.b64decode(ad.bluetoothReadBinary(1, connID=conn).result)
    else:
      c = conn.recv(1)
    if c == '|':
      break
    r.write(c)
  r.seek(0)
  return r.read()

def read_with_length(conn):
  l = int(read_until_delim(conn))
  r = cStringIO.StringIO()
  while r.tell() < l:
    if not USE_WIFI:
      r.write(base64.b64decode(ad.bluetoothReadBinary(l-r.tell(), connID=conn).result))
    else:
      r.write(conn.recv(l-r.tell()))
  r.seek(0)
  return r.read()

print logo
ad = androidhelper.Android()
if not USE_WIFI:
  print 'Starting Bluetooth...'
  ad.toggleBluetoothState(True)
  print 'Waiting for connection...'
  r = ad.bluetoothAccept(uuid=LATTYCE_UUID)
  if r.error is not None:
    print r.error
    print 'Make sure Bluetooth is on.'
    raw_input()
    exit()
  conn = r.result
  print 'Connected with connID = ' + conn
else:
  print 'Waiting for connection...'
  sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
  sock.bind(('',WIFI_PORT))
  sock.listen(1)
  conn, client_address = sock.accept()
  print 'Connected from ' + str(client_address)

resource_id = 0
resource_dict = {}

# Request handling loop
while True:
  try: act = read_until_delim(conn)
  except (socket.error, TypeError) as ex: break
  res = 'E|14|Invalid Action'

  try:

    if act == 'random':
      length = int(read_until_delim(conn))
      buf = os.urandom(length)
      res = 'O|' + str(len(buf)) + '|' + buf

    if act == 'vibrate':
      duration = int(read_until_delim(conn))
      ad.vibrate(duration)
      res = 'O|'

    if act == 'get_clipboard':
      clipboard = ad.getClipboard().result
      res = 'O|' + str(len(clipboard)) + '|' + clipboard

    if act == 'set_clipboard':
      clipboard = read_with_length(conn)
      ad.setClipboard(clipboard)
      res = 'O|'

    if act == 'shell_start':
      ipm, ips = pty.openpty()
      opm, ops = pty.openpty()
      epm, eps = pty.openpty()
      proc = subprocess.Popen(['sh','-i'], stdin=ips, stdout=ops, stderr=eps)
      out_q, err_q = ThreadSafeStream(), ThreadSafeStream()
      thread.start_new_thread(pty_output_worker, (opm, out_q))
      thread.start_new_thread(pty_output_worker, (epm, err_q))
      resource_id += 1
      resource_dict[str(resource_id)] = {
                                         'proc':proc,
                                         'out_q':out_q,
                                         'err_q':err_q,
                                         'ipm': ipm,
                                         'ptys': [ipm, ips, opm, ops, epm, eps]
                                        }
      res = 'O|' + str(resource_id) + '|'

    if act == 'shell_update':
      id = read_until_delim(conn)
      inp = read_with_length(conn)
      proc = resource_dict[id]['proc']
      return_code = proc.poll()
      if return_code is None:
        res = 'R|'
        if len(inp) > 0:
          os.write(resource_dict[id]['ipm'], inp)
      else:
        res = 'S|' + str(return_code) + '|'
      stdout = resource_dict[id]['out_q'].dump()
      stderr = resource_dict[id]['err_q'].dump()
      if return_code is not None:
        for p in resource_dict[id]['ptys']:
          os.close(p)
        del resource_dict[id]
      res += str(len(stdout))+'|'+stdout + str(len(stderr))+'|'+stderr

    if act == 'tcp_connect':
      addr = read_until_delim(conn)
      port = int(read_until_delim(conn))
      sock = socket.socket(socket.AF_INET6 if ':' in addr else socket.AF_INET, socket.SOCK_STREAM)
      sock.connect((addr,port))
      out_q = ThreadSafeStream()
      thread.start_new_thread(tcp_output_worker, (sock, out_q))
      resource_id += 1
      resource_dict[str(resource_id)] = {'sock':sock, 'out_q':out_q}
      res = 'O|' + str(resource_id) + '|'

    if act == 'udp_connect':
      addr = read_until_delim(conn)
      port = int(read_until_delim(conn))
      sock = socket.socket(socket.AF_INET6 if ':' in addr else socket.AF_INET, socket.SOCK_DGRAM)
      out_q = ThreadSafeQueue()
      thread.start_new_thread(udp_output_worker, (sock, (addr, port), out_q))
      resource_id += 1
      resource_dict[str(resource_id)] = {'sock':sock, 'out_q':out_q, 'addr':(addr,port)}
      res = 'O|' + str(resource_id) + '|'

    if act == 'tcp_udp_update':
      ninps_tcp = int(read_until_delim(conn))
      for _ in xrange(ninps_tcp):
        id = read_until_delim(conn)
        inp = read_with_length(conn)
        try:
          resource_dict[id]['sock'].sendall(inp)
        except socket.error as ex:
          # Server closed a socket while client was sending data
          resource_dict[id]['out_q'].closed = True
        except KeyError as ex:
          pass
      ninps_udp = int(read_until_delim(conn))
      for _ in xrange(ninps_udp):
        id = read_until_delim(conn)
        ninps2 = int(read_until_delim(conn))
        inps = []
        for _ in xrange(ninps2):
          inps.append(read_with_length(conn))
        try:
          addr = resource_dict[id]['addr']
          for inp in inps:
            # Socket auto-binds on first send
            resource_dict[id]['sock'].sendto(inp, addr)
        except socket.error as ex:
          # Server closed a socket while client was sending data
          resource_dict[id]['out_q'].closed = True
        except KeyError as ex:
          pass
      outs_tcp, outs_udp = [], []
      closed = []
      for id in resource_dict:
        if 'sock' in resource_dict[id]:
          if not resource_dict[id]['out_q'].closed:
            buf = resource_dict[id]['out_q'].dump()
            if len(buf) > 0:
              if type(buf) == str: # TCP
                outs_tcp.append((id,buf))
              else: # UDP
                outs_udp.append((id,buf))
          else:
            closed.append(id)
      r = cStringIO.StringIO()
      r.write(str(len(outs_tcp))+'|')
      for id, out in outs_tcp:
        r.write(id+'|'+str(len(out))+'|'+out)
      r.write(str(len(outs_udp))+'|')
      for id, out in outs_udp:
        r.write(id+'|'+str(len(out))+'|')
        for o in out:
          r.write(str(len(o))+'|'+o)
      r.seek(0)
      res = 'O|' + r.read() + '|'.join([str(len(closed))] + closed) + '|'

    if act == 'tcp_udp_close':
      id = read_until_delim(conn)
      resource_dict[id]['sock'].close()
      del resource_dict[id]
      res = 'O|'

    if act == 'tcp_udp_close_all':
      for id in resource_dict.keys():
        if 'sock' in resource_dict[id]:
          resource_dict[id]['sock'].close()
          resource_dict[id]['out_q'].closed = True
      res = 'O|'

    # API Reference: http://www.qpython.org/en/guide_androidhelpers.html

  except Exception as ex:
    es = str(ex)
    res = 'E|'+str(len(es))+'|'+es
    print traceback.format_exc()

  if not USE_WIFI:
    ad.bluetoothWriteBinary(base64.b64encode(res), connID=conn)
  else:
    conn.sendall(res)

print 'Shutting down...'
if not USE_WIFI:
  ad.toggleBluetoothState(False)
