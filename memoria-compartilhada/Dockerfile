# The upstream image is the already-proven LiveSync CLI version.
FROM ghcr.io/vrtmrz/livesync-cli:1.0.57-sha-7b90236-cli@sha256:9830f3cb71fa60b30dcd04031da72f5d926d91b0ece2e576055b5079f8c114f8
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv util-linux openssl && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 10001 memoria && useradd -M -u 10001 -g 10001 -s /usr/sbin/nologin memoria \
    && python3 -m venv /opt/memoria
COPY requirements.txt /opt/memoria/requirements.txt
RUN /opt/memoria/bin/pip install --no-cache-dir -r /opt/memoria/requirements.txt
COPY server.py delegated_mtls.py wiki.py wiki_publisher.py wiki_operator.py wiki_project.py wiki_ipc.py /opt/memoria/
COPY test_server.py test_delegated_mtls.py test_wiki.py test_wiki_publisher.py test_wiki_reader.py test_wiki_operator.py test_wiki_project.py /opt/memoria/
RUN cd /opt/memoria && WIKI_REQUIRE_BOUND_SOCKET=1 MEMORIA_REQUIRE_TLS_FIXTURE=1 /opt/memoria/bin/python -m unittest -q && rm test_server.py test_delegated_mtls.py test_wiki.py test_wiki_publisher.py test_wiki_reader.py test_wiki_operator.py test_wiki_project.py
COPY run.sh /opt/memoria/run.sh
RUN chmod 755 /opt/memoria/run.sh
ENTRYPOINT ["/opt/memoria/run.sh"]
