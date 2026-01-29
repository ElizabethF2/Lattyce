import sys, thread, Queue, msvcrt, lattycelib

def input_worker(q):
  while True:
    q.put(msvcrt.getch())

in_q = Queue.Queue()
thread.start_new_thread(input_worker, (in_q,))

shell = lattycelib.shell()

if len(sys.argv[1:]) > 0:
  cmd = ' '.join(sys.argv[1:]) + ';exit $?\n'
  r = shell.update(cmd)
  sys.stdout.write(r['stdout'])
  sys.stderr.write(r['stderr'])

while True:
  inp = ''
  while True:
    try: inp += in_q.get_nowait()
    except Queue.Empty: break
  r = shell.update(inp)
  if 'return_code' in r:
    exit(r['return_code'])
  sys.stdout.write(r['stdout'])
  sys.stderr.write(r['stderr'])
