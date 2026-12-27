FROM python:3.13-alpine
RUN apk add --no-cache openssh-client
WORKDIR /opt/ssh-raspberry
COPY server.py panel.py remote_guard.py authorized_key.py test_service.py ./
COPY painel ./painel
RUN python -B -m unittest -q test_service && rm test_service.py
ENTRYPOINT ["python","-I","-B","-c","import sys;sys.path.insert(0,'/opt/ssh-raspberry');from server import main;main()"]
