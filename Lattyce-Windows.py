import bluetooth, thread, BaseHTTPServer, time, threading, json, traceback, base64, SocketServer, struct, socket, win_inet_pton, cStringIO, thread

REST_PORT = 7689
SOCKS_PORT = 7690

# Increase to improve performance & battery life at the cost of speed
# Can be >= 0, set to None to disable throttling
INPUT_WORKER_THROTTLING = 0.001

# WiFi Options
USE_WIFI = False
LATTYCE_ADDR = ('192.168.1.156',7691)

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
    # with self.lock:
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

class LattyceServerConnectionError(Exception): pass
class LattyceInvalidRequest(Exception): pass
class LattyceServerError(Exception): pass
class LattyceConnectionClosed(Exception): pass

class LattyceClient(object):
  LATTYCE_UUID = '55a48cab-6433-44ed-9c06-ca8e548248e1'

  def __init__(self):
    if not USE_WIFI:
      service_matches = bluetooth.find_service(uuid = self.LATTYCE_UUID, address = None)
      if len(service_matches) < 1:
        raise LattyceServerConnectionError()
      self.port = service_matches[0]['port']
      self.name = service_matches[0]['name']
      self.host = service_matches[0]['host']
      self.sock = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
      self.sock.connect((self.host, self.port))
    else:
      self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
      self.sock.connect(LATTYCE_ADDR)
    self.lock = threading.Lock()

  def read_until_delim(self):
    r = cStringIO.StringIO()
    while True:
      c = self.sock.recv(1)
      if c == '|':
        break
      r.write(c)
    r.seek(0)
    return r.read()

  def read_with_length(self):
    l = int(self.read_until_delim())
    r = cStringIO.StringIO()
    while r.tell() < l:
      r.write(self.sock.recv(l-r.tell()))
    r.seek(0)
    return r.read()

  def read_status_code(self):
    code = self.read_until_delim()
    if code == 'E':
      msg = self.read_with_length()
      raise LattyceServerError(msg)
    return code

  def random(self, length):
    with self.lock:
      req = 'random|'+str(length)+'|'
      self.sock.send(req)
      self.read_status_code()
      return self.read_with_length()

  def get_clipboard(self):
    with self.lock:
      req = 'get_clipboard|'
      self.sock.send(req)
      self.read_status_code()
      return self.read_with_length()

  def set_clipboard(self, clipboard):
    with self.lock:
      req = 'set_clipboard|'+str(len(clipboard))+'|'+clipboard
      self.sock.send(req)
      self.read_status_code()

  def vibrate(self, duration):
    with self.lock:
      req = 'vibrate|'+str(duration)+'|'
      self.sock.send(req)
      self.read_status_code()

  def shell_start(self):
    with self.lock:
      req = 'shell_start|'
      self.sock.send(req)
      self.read_status_code()
      return self.read_until_delim()

  def shell_update(self, id, inp):
    with self.lock:
      req = 'shell_update|'+str(id)+'|' + str(len(inp)) + '|' + inp
      self.sock.send(req)
      status = self.read_status_code()
      res = {}
      if status == 'S':
        res['return_code'] = int(self.read_until_delim())
      res['stdout'] = self.read_with_length()
      res['stderr'] = self.read_with_length()
      return res

  def tcp_connect(self, addr, port):
    with self.lock:
      req = 'tcp_connect|'+addr+'|'+str(port)+'|'
      self.sock.send(req)
      self.read_status_code()
      return self.read_until_delim()

  def udp_connect(self, addr, port):
    with self.lock:
      req = 'udp_connect|'+addr+'|'+str(port)+'|'
      self.sock.send(req)
      self.read_status_code()
      return self.read_until_delim()

  def tcp_udp_update(self, inps_tcp, inps_udp):
    with self.lock:
      req = cStringIO.StringIO()
      req.write('tcp_udp_update|'+str(len(inps_tcp))+'|')
      for id, inp in inps_tcp:
        req.write(id+'|'+str(len(inp))+'|'+inp)
      req.write(str(len(inps_udp))+'|')
      for id, inp in inps_udp:
        req.write(id+'|'+str(len(inp))+'|')
        for i in inp:
          req.write(str(len(i))+'|'+i)
      req.seek(0)
      self.sock.send(req.read())
      self.read_status_code()
      nouts_tcp = int(self.read_until_delim())
      outs_tcp = []
      for _ in xrange(nouts_tcp):
        id = self.read_until_delim()
        out = self.read_with_length()
        outs_tcp.append((id, out))
      nouts_udp = int(self.read_until_delim())
      outs_udp = []
      for _ in xrange(nouts_udp):
        id = self.read_until_delim()
        out = []
        nouts_udp2 = int(self.read_until_delim())
        for _ in xrange(nouts_udp2):
          out.append(self.read_with_length())
        outs_udp.append((id,out))
      nclosed = int(self.read_until_delim())
      closed = []
      for _ in xrange(nclosed):
        closed.append(self.read_until_delim())
      return outs_tcp, outs_udp, closed

  def tcp_udp_close(self, id):
    with self.lock:
      req = 'tcp_udp_close|'+id+'|'
      self.sock.send(req)
      self.read_status_code()

  def tcp_udp_close_all(self):
    with self.lock:
      req = 'tcp_udp_close_all|'
      self.sock.send(req)
      self.read_status_code()

class RestHandler(BaseHTTPServer.BaseHTTPRequestHandler):
  def send_json(s, data, code=200):
    s.send_response(code)
    s.send_header('Content-type', 'application/json')
    s.end_headers()
    s.wfile.write(json.dumps(data))

  def handle_request(self, verb):
    spath = self.path.split('/')
    try:
      if verb == 'GET' and spath[1] == 'random':
        length = int(spath[2])
        buf = self.server.client.random(length)
        self.send_json({'buffer':base64.b64encode(buf)})

      if verb == 'PUT' and spath[1] == 'vibrate':
        duration = int(spath[2])
        self.server.client.vibrate(duration)
        self.send_json({})

      if verb == 'GET' and spath[1] == 'clipboard':
        clipboard = self.server.client.get_clipboard()
        self.send_json({'clipboard':base64.b64encode(clipboard)})

      if verb == 'POST' and spath[1] == 'clipboard':
        l = int(self.headers['Content-Length'])
        clipboard = self.rfile.read(l)
        self.server.client.set_clipboard(clipboard)
        self.send_json({})

      if verb == 'PUT' and spath[1] == 'shell_start':
        id = self.server.client.shell_start()
        self.send_json({'resource_id':id})

      if verb == 'PUT' and spath[1] == 'shell_update':
        id = spath[2]
        inp = base64.b64decode(self.headers.get('inp'))
        r = self.server.client.shell_update(id, inp)
        self.send_json(r)

      if verb == 'PUT' and spath[1] == 'tcp_udp_close_all':
        self.server.client.tcp_udp_close_all()
        self.send_json({})

    except Exception as ex:
      self.send_json({
                      'error':str(ex),
                      'traceback': traceback.format_exc()
                     }, code=500)

  def do_GET(self): self.handle_request('GET')
  def do_PUT(self): self.handle_request('PUT')
  def do_POST(self): self.handle_request('POST')

class RestServer(BaseHTTPServer.HTTPServer):
  def __init__(self, client_address, handler, client):
    self.client = client
    BaseHTTPServer.HTTPServer.__init__(self, client_address, handler)

class SocksHandler(SocketServer.BaseRequestHandler):
    def input_worker(self, q):
      while True:
        try: b = self.request.recv(1024)
        except socket.error: break
        q.put(b)
        if INPUT_WORKER_THROTTLING is not None:
          time.sleep(INPUT_WORKER_THROTTLING)

    # Theoretically compliment with RFC 1928
    def handle(self):
      ID, server = None, None
      try:
        # Get version and authentication methods
        version, nmeth = struct.unpack('BB', self.request.recv(2))
        meths = []
        for _ in xrange(nmeth):
          meths.append(struct.unpack('B', self.request.recv(1))[0])
        if version != 5 or 0 not in meths:
          self.request.send('\x05\xFF')
          raise Exception('Incompatible Client')

        # Select no authentication
        self.request.send('\x05\x00')

        # Get the request
        version, cmd, rsv, atyp = struct.unpack('BBBB', self.request.recv(4))
        if atyp == 1: # IPV4
          dst_addr = socket.inet_ntop(socket.AF_INET, self.request.recv(4))
        if atyp == 3: # FQDN
          l = struct.unpack('B', self.request.recv(1))[0]
          dst_addr = self.request.recv(l)
        if atyp == 4: # IPV6
          dst_addr = socket.inet_ntop(socket.AF_INET6, self.request.recv(16))
        dst_port = struct.unpack('!H', self.request.recv(2))[0]

        if cmd == 1: # CONNECT
          try:
            ID = self.server.client.tcp_connect(dst_addr, dst_port)
          except LattyceServerError as ex:
            print str(ex)
            self.request.send(struct.pack('BBxB6x', 5, 1, 1)) # Server Error
            raise ex
          self.request.send(struct.pack('BBxB6x', 5, 0, 1)) # Everything's cool
          self.server.connections[ID] = {
                                         'in_q': ThreadSafeStream(),
                                         'sock': self.request,
                                         'closed': False
                                        }
          th = threading.Thread(target=self.input_worker, args=(self.server.connections[ID]['in_q'],))
          th.daemon = True
          th.start()
          while not self.server.connections[ID]['closed']:
            time.sleep(1)

        if cmd == 2: # BIND
          self.request.send(struct.pack('BBxB6x', 5, 7, 1))
          raise Exception('BIND: Not supported... yet!')

        if cmd == 3: # UDP ASSOCIATE
          try:
            server = RelayServer(('localhost', 0), RelayHandler, self.server.connections, self.server.client)
            th = threading.Thread(target=server.serve_forever_silent_fail)
            th.daemon = True
            th.start()
          except Exception as ex:
            print str(ex)
            self.request.send(struct.pack('BBxB6x', 5, 1, 1)) # Server Error
            raise ex
          port = server.socket.getsockname()[1]
          self.request.send(struct.pack('!BBxBBBBBH', 5, 0, 1, 127,0,0,1, port)) # Everything's cool

          # Wait for client to close connection
          while True:
            try: self.request.recv(1)
            except socket.error: break

      finally:
        self.request.close()
        if ID is not None:
          self.server.client.tcp_udp_close(ID)
          del self.server.connections[ID]
        if server is not None:
          server.server_close()

class SocksServer(SocketServer.ThreadingMixIn, SocketServer.TCPServer):
  def __init__(self, server_address, handler, connections, client):
    self.connections = connections
    self.client = client
    SocketServer.TCPServer.__init__(self, server_address, handler)

class RelayHandler(SocketServer.BaseRequestHandler):
  def handle(self):
    data = self.request[0]
    frag, atyp = struct.unpack('xxBB', data[:4])
    data = data[4:]
    if frag != 0:
      return

    if atyp == 1: # IPV4
      dst_addr = socket.inet_ntop(socket.AF_INET, data[:4])
      data = data[4:]
    if atyp == 3: # FQDN
      l = struct.unpack('B', data[:1])[0]
      dst_addr = data[1:1+l]
      data = data[1+l:]
    if atyp == 4: # IPV6
      dst_addr = socket.inet_ntop(socket.AF_INET6, data = data[:16])
      data = data[16:]

    dst_port = struct.unpack('!H', data[:2])[0]
    data = data[2:]

    with self.server.init_lock:
      if self.server.id is None:
        self.server.id = self.server.client.udp_connect(dst_addr, dst_port)
        self.server.connections[self.server.id] = {
                                                   'in_q': ThreadSafeQueue(),
                                                   'src': self.client_address,
                                                   'sock': self.server.socket
                                                  }
    self.server.connections[self.server.id]['in_q'].put(data)

class RelayServer(SocketServer.ThreadingMixIn, SocketServer.UDPServer):
  def serve_forever_silent_fail(self):
    try:
      self.serve_forever()
    except:
      pass

  def __init__(self, server_address, handler, connections, client):
    self.connections = connections
    self.client = client
    self.id = None
    self.init_lock = threading.Lock()
    SocketServer.UDPServer.__init__(self, server_address, handler)

def network_update_worker(connections, client):
  dbg_lock = threading.Lock()
  while True:
    if len(connections) > 0:
      inps_tcp, inps_udp = [], []
      for id in connections.keys():
        try:
          inp = connections[id]['in_q'].dump()
        except KeyError:
          continue
        if len(inp) > 0:
          if type(inp) == str:
            inps_tcp.append((id,inp))
          else:
            inps_udp.append((id,inp))
      outs_tcp, outs_udp, closed = client.tcp_udp_update(inps_tcp, inps_udp)
      for id, out in outs_tcp:
        try:
          connections[id]['sock'].sendall(out)
        except socket.error:
          # Client closed a socket while server was sending data
          connections[id]['closed'] = True
      for id in closed:
        connections[id]['closed'] = True
      for id, out in outs_udp:
        try:
          for o in out:
            connections[id]['sock'].sendto(o, connections[id]['src'])
        except socket.error:
          # Client closed a socket while server was sending data
          connections[id]['closed'] = True
      for id in closed:
        connections[id]['closed'] = True
    else:
      time.sleep(1)

if __name__ == '__main__':
  print logo
  print 'Connecting to Lattyce...'
  client = LattyceClient()
  print 'Setting up networking backend...'
  connections = {}
  th = threading.Thread(target=network_update_worker, args=(connections, client))
  th.daemon = True
  th.start()
  print 'Starting SOCKS server...'
  socks_server = SocksServer(('localhost', SOCKS_PORT), SocksHandler, connections, client)
  sock_th = threading.Thread(target=socks_server.serve_forever)
  sock_th.daemon = True
  sock_th.start()
  print 'Starting REST server...'
  httpd = RestServer(('localhost', REST_PORT), RestHandler, client)
  rest_th = threading.Thread(target=httpd.serve_forever)
  rest_th.daemon = True
  rest_th.start()
  try:
    while True:
      time.sleep(60)
  except KeyboardInterrupt:
    pass
  socks_server.server_close()
  relay_server.server_close()
  httpd.server_close()
