import lattycelib

print 'Current clipboard:\n'
print lattycelib.get_clipboard()

print ''
print 'Please enter new clipboard contents below or leave blank to leave it unchanged:'
inp = raw_input('> ')
if len(inp) > 0:
  lattycelib.set_clipboard(inp)
  raw_input('Done!')
