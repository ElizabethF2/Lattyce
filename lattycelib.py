import requests, base64

REST_PORT = 7689
SERVER_URL = 'http://localhost:'+str(REST_PORT)

class ServerError(Exception): pass

def check_response(r):
  if 'error' in r:
    ex = ServerError(r['error'])
    ex.traceback = r['traceback']
    raise ex

def random(length=10):
  r = requests.get(SERVER_URL+'/random/'+str(length)).json()
  check_response(r)
  return base64.b64decode(r['buffer'])

def vibrate(duration=300):
  r = requests.put(SERVER_URL+'/vibrate/'+str(duration)).json()
  check_response(r)

def get_clipboard():
  r = requests.get(SERVER_URL+'/clipboard').json()
  check_response(r)
  return base64.b64decode(r['clipboard'])

def set_clipboard(clipboard):
  r = requests.post(SERVER_URL+'/clipboard', data = clipboard).json()
  check_response(r)

def tcp_udp_close_all():
  r = requests.put(SERVER_URL+'/tcp_udp_close_all').json()
  check_response(r)

class shell(object):
  def __init__(self):
    r = requests.put(SERVER_URL+'/shell_start').json()
    check_response(r)
    self.resource_id = r['resource_id']
    self.return_code = None

  def update(self, inp=''):
    if self.return_code is None:
      headers = {'inp':base64.b64encode(inp)}
      r = requests.put(SERVER_URL+'/shell_update/'+str(self.resource_id), headers=headers).json()
      check_response(r)
      if 'return_code' in r:
        self.return_code = r['return_code']
      return r
    else:
      return {'return_code': self.return_code}
