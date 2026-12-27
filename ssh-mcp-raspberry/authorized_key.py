"""Render a forced-key line for the installed Advanced SSH account. Public key only."""
import base64,re,sys
KEY=re.compile(r"ssh-ed25519 ([A-Za-z0-9+/=]+)(?: [^\r\n\x00]*)?\Z")
def line(public):
    m=KEY.fullmatch(public.strip())
    if not m:raise ValueError("invalid service public key")
    data=base64.b64decode(m.group(1),validate=True)
    if len(data)!=51 or data[:19]!=b"\0\0\0\x0bssh-ed25519\0\0\0\x20":raise ValueError("invalid service key wire")
    command='test "$SSH_ORIGINAL_COMMAND" = rpi-guard-v1 && exec sudo -n /usr/bin/python3 -I -B /data/ssh-mcp-raspberry-guard/remote_guard.py --forced-channel'
    return 'restrict,command="'+command.replace('\\','\\\\').replace('"','\\"')+'" ssh-ed25519 '+m.group(1)+' ha-ssh-mcp-raspberry'
if __name__=="__main__":print(line(sys.stdin.read()))
