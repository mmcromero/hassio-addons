FROM ghcr.io/home-assistant/base@sha256:8e3822370cf2603e433940e1e05dab4dd4913175beb5313a20626b13b8fbf1d5

RUN apk add --no-cache python3

WORKDIR /app
COPY app/ /app/
COPY run.sh /run.sh
RUN chmod 0755 /run.sh

CMD ["/run.sh"]
