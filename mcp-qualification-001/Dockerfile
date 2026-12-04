FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /opt/mcp-qualification
COPY requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements.txt && python -m pip check
COPY tests ./tests
RUN find tests -maxdepth 1 -type f -print
RUN python -m pytest --collect-only -q tests
RUN python -m pytest -q -p no:cacheprovider tests
COPY run.sh /usr/local/bin/run-mcp-qualification
RUN chmod 0555 /usr/local/bin/run-mcp-qualification
ENTRYPOINT ["/usr/local/bin/run-mcp-qualification"]
