FROM python:3.12-slim

ARG BUILD_ARCH
ARG BUILD_VERSION

LABEL \
  io.hass.type="app" \
  io.hass.arch="${BUILD_ARCH}" \
  io.hass.version="${BUILD_VERSION}"

WORKDIR /app
COPY server.py /app/server.py
COPY run.sh /app/run.sh
RUN chmod 0755 /app/run.sh \
 && python3 -m py_compile /app/server.py

EXPOSE 8099
CMD ["/app/run.sh"]
