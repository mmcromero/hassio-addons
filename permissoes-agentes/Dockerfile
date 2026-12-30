FROM python:3.13-alpine
WORKDIR /opt/permissoes
COPY servidor.py test_servidor.py ./
RUN python -B -m unittest -q test_servidor && rm test_servidor.py
ENTRYPOINT ["python","-I","-B","/opt/permissoes/servidor.py"]
