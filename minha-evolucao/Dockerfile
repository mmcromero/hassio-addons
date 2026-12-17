FROM python:3.13.18-alpine3.25@sha256:45931069a444ca8586114b55e61868fea391bef37b12e01c456863a313b55e84 AS test

WORKDIR /src
COPY app/ /src/app/
COPY tests/ /src/tests/
RUN python -m unittest discover -s /src/tests -v

FROM python:3.13.18-alpine3.25@sha256:45931069a444ca8586114b55e61868fea391bef37b12e01c456863a313b55e84 AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8099 \
    MINHA_EVOLUCAO_DATA_DIR=/data

RUN addgroup -S -g 10001 minhaevolucao \
    && adduser -S -D -H -u 10001 -G minhaevolucao -s /sbin/nologin minhaevolucao \
    && rm -rf /usr/local/lib/python3.13/ensurepip \
              /usr/local/lib/python3.13/site-packages/pip* \
              /usr/local/lib/python3.13/site-packages/setuptools* \
              /usr/local/lib/python3.13/site-packages/wheel* \
    && rm -f /usr/local/bin/pip* /usr/local/bin/easy_install*

WORKDIR /app
COPY --from=test --chown=root:root /src/app/ /app/
RUN chmod 0755 /app \
    && chmod -R a+rX /app

EXPOSE 8099
CMD ["python", "/app/server.py"]
