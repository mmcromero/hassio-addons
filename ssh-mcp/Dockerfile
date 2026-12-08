FROM golang:1.26.11-alpine AS builder
RUN CGO_ENABLED=0 GOBIN=/out GOPROXY=https://proxy.golang.org GOSUMDB=sum.golang.org go install github.com/n0madic/ssh-mcp@v0.0.0-20260817162029-abd195efc633

FROM ghcr.io/openai/tunnel-client:v0.0.22 AS tunnel

FROM alpine:3.24
RUN apk add --no-cache ca-certificates openssh-client python3 su-exec && \
    addgroup -g 10001 sshmcp && adduser -D -H -u 10001 -G sshmcp sshmcp
COPY --from=builder /out/ssh-mcp /usr/local/bin/ssh-mcp
COPY --from=tunnel /usr/bin/tunnel-client /usr/local/bin/tunnel-client
COPY ssh_start.py smoke.py run.py admin_access.py test_admin_access.py /opt/ssh-mcp/
COPY LICENSE-ssh-mcp LICENSE-tunnel-client /usr/share/licenses/ssh-mcp/
RUN python3 -m py_compile /opt/ssh-mcp/*.py && \
    cd /opt/ssh-mcp && \
    timeout 60 python3 -m unittest -v test_admin_access && \
    timeout 60 python3 smoke.py
ENTRYPOINT ["/usr/bin/python3", "/opt/ssh-mcp/run.py"]
