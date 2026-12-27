FROM python:3.13-slim
LABEL io.hass.type="addon" io.hass.version="0.1.0-dev.13" io.hass.arch="aarch64" io.hass.name="Fábrica de Ideias - Check-in UmDoisLab"
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
COPY card.py checkin.py issuance.py public_issuance.py universal_private.py server.py index.html app.js style.css icon.png logo.png ./
COPY ds/ ./ds/
COPY map/ ./map/
COPY tests/ ./tests/
COPY config.yaml ./
RUN python -m unittest discover -s tests -q && rm -rf tests config.yaml
ENV HA_INGRESS=1 WALLET_MODE=simulado PYTHONUNBUFFERED=1
EXPOSE 8099 8100 8101
CMD ["python", "server.py"]
