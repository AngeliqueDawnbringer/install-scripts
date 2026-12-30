"""Offline AF_UNIX client. Sends only locally authenticated request selectors."""
import argparse,socket,json,re,os,stat,struct
from pathlib import Path
from allocator import SOCKET,canonical,identity
READY=False
SOCKET_PIN=None
PARENT_PIN=None
SERVER_PEER=None
def socket_metadata(path,parent_pin,socket_pin):
 p=Path(path);d=p.parent
 if not (p.is_absolute() and p.resolve(strict=True)==p and d.resolve(strict=True)==d):raise ValueError('socket path')
 parent=d.lstat();leaf=p.lstat()
 if not (stat.S_ISDIR(parent.st_mode) and identity(parent)==parent_pin and parent.st_uid==0 and stat.S_IMODE(parent.st_mode)==0o750 and stat.S_ISSOCK(leaf.st_mode) and identity(leaf)==socket_pin and leaf.st_uid==0 and stat.S_IMODE(leaf.st_mode)==0o660):raise ValueError('socket custody')
 return identity(parent),identity(leaf)
def server_peer(sock,expected):
 _,uid,gid=struct.unpack('3i',sock.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
 if (uid,gid)!=expected:raise ValueError('server identity')
def main():
 p=argparse.ArgumentParser();p.add_argument('action',choices=['allocate','reserve','consume','complete','quarantine']);p.add_argument('ticket',nargs='?');g=p.add_mutually_exclusive_group();g.add_argument('--verbose',action='store_true');g.add_argument('--debug',action='store_true');a=p.parse_args()
 if (a.action=='allocate' and a.ticket is not None) or (a.action!='allocate' and not (a.ticket and re.fullmatch('[a-f0-9]{64}',a.ticket))):p.error('allocate takes no ticket; other operations require cached trusted ticket digest')
 request={'action':a.action}|({'ticket':a.ticket} if a.ticket else {})
 if not (READY and SOCKET_PIN is not None and PARENT_PIN is not None and SERVER_PEER is not None):print('Fixture allocator HOLD: CLIENT_COMMISSIONING_REQUIRED');return 1
 try:
  before=socket_metadata(SOCKET,PARENT_PIN,SOCKET_PIN)
  with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
   s.settimeout(10);s.connect(SOCKET);server_peer(s,SERVER_PEER)
   if socket_metadata(SOCKET,PARENT_PIN,SOCKET_PIN)!=before:raise ValueError('socket changed')
   s.sendall(canonical(request)+b'\n');raw=bytearray()
   while len(raw)<=16384 and not raw.endswith(b'\n'):
    b=s.recv(16385-len(raw))
    if not b:break
    raw.extend(b)
   if not raw.endswith(b'\n') or len(raw)>16384:raise ValueError()
   v=json.loads(raw)
   server_peer(s,SERVER_PEER)
   if socket_metadata(SOCKET,PARENT_PIN,SOCKET_PIN)!=before:raise ValueError('socket changed')
  if v.get('status')!='ok':
   reason=v.get('reason','UNKNOWN');print('Fixture allocator HOLD: '+(reason if type(reason) is str and re.fullmatch('[A-Z_]{1,80}',reason) else 'UNKNOWN'))
   return 1
  if a.verbose or a.debug:print('Fixture allocator: local offline request completed; execution authority is separate.',file=__import__('sys').stderr)
  print(canonical(v).decode());return 0
 except Exception as exc:
  print('Fixture allocator HOLD: LOCAL_SOCKET_OR_READER'+(' ['+type(exc).__name__+']' if a.debug else ''));return 1
if __name__=='__main__':raise SystemExit(main())
