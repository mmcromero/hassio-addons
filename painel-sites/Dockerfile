FROM python:3.13-alpine
RUN apk add --no-cache openssl tzdata
ENV TZ=America/Sao_Paulo PYTHONDONTWRITEBYTECODE=1
WORKDIR /opt/painel
COPY painel.py fontes.py test_painel.py ./
COPY tela ./tela
RUN python -B -m unittest -q test_painel && rm test_painel.py
ENTRYPOINT ["python","-B","-u","/opt/painel/painel.py"]
