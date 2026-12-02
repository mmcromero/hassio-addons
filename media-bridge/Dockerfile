FROM python:3.13-alpine@sha256:9ef1a599f863231c3d91e941389bfdc4a2d6070557243d54df1a4e57015b960e

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY service.py entrypoint.py test_service.py /app/
COPY web/ /app/web/

RUN python3 -m py_compile service.py entrypoint.py test_service.py \
    && python3 -m unittest -v

EXPOSE 8090

ENTRYPOINT ["python3", "-u", "/app/entrypoint.py"]
