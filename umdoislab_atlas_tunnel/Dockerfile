FROM python:3.13-slim-bookworm AS download
ARG TARGETARCH
COPY fetch_client.py /fetch_client.py
RUN ["python", "/fetch_client.py"]

FROM python:3.13-slim-bookworm
COPY --from=download /out/ /usr/local/lib/umdoislab-atlas/
COPY run.py /usr/local/lib/umdoislab-atlas/run.py
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "/usr/local/lib/umdoislab-atlas/run.py"]
