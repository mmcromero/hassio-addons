"""Restricted native HTTP transport. No OpenAI credentials, no mapped host ports."""
import os
import re
import stat
import subprocess
from ssh_start import HOME, arguments

PORT = 8791

def read_token(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or
                info.st_nlink != 1 or info.st_mode & 0o077 or not 43 <= info.st_size <= 44):
            raise ValueError("Unprotected Universal HTTP credential")
        token = stream.read(45).decode("ascii").rstrip("\n")
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            raise ValueError("Invalid Universal HTTP credential")
        return token

def profile(host, token, admin=False):
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise ValueError("Invalid Universal HTTP credential")
    cmd = ["/sbin/su-exec", "10001:10001", *arguments(host+"/32", HOME/".ssh", "admin" if admin else "restricted"),
           "--enable-http", "--disable-stdio", "--http-port", str(PORT)]
    env = {"HOME": str(HOME), "USER": "sshmcp", "PATH": "/usr/local/bin:/usr/bin:/bin:/sbin",
           "MCP_SSH_HTTP_TOKEN": token}
    return cmd, env

def launch_http(host, token, admin=False):
    cmd, env = profile(host, token, admin)
    return subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, start_new_session=True)
