FROM golang:1.26.11-alpine AS builder
# Pinned module verified by Go checksum service. Change only HTTP bind inside the
# isolated add-on namespace; Supervisor publishes no ports. StdIO is unchanged.
RUN set -eux; version=v0.0.0-20260817162029-abd195efc633; \
    GOPROXY=https://proxy.golang.org GOSUMDB=sum.golang.org go mod download github.com/n0madic/ssh-mcp@$version; \
    cp -a "$(go env GOMODCACHE)/github.com/n0madic/ssh-mcp@$version" /src; chmod -R u+w /src; \
    cd /src; test "$(grep -Ec 'HTTPHost:[[:space:]]*"localhost",' internal/config/config.go)" = 1; \
    sed -i 's/HTTPHost:[[:space:]]*"localhost",/HTTPHost: "0.0.0.0",/' internal/config/config.go; \
    mkdir -p /out; CGO_ENABLED=0 GOPROXY=https://proxy.golang.org GOSUMDB=sum.golang.org go build -trimpath -o /out/ssh-mcp .

FROM alpine:3.24
RUN apk add --no-cache ca-certificates openssh-client python3 su-exec && \
    addgroup -g 10001 sshmcp && adduser -D -H -u 10001 -G sshmcp sshmcp
COPY --from=builder /out/ssh-mcp /usr/local/bin/ssh-mcp
COPY ssh_start.py run.py admin_access.py owner_window.py listener.py panel.py universal_http.py \
     test_admin_access.py test_owner_window.py test_universal_http.py test_independent_runtime.py smoke_http.py /opt/ssh-mcp/
COPY painel /opt/ssh-mcp/painel
COPY LICENSE-ssh-mcp /usr/share/licenses/ssh-mcp/
RUN python3 -m py_compile /opt/ssh-mcp/*.py && \
    cd /opt/ssh-mcp && \
    timeout 60 python3 -m unittest -v test_universal_http test_independent_runtime test_admin_access test_owner_window && \
    timeout 60 python3 smoke_http.py
ENTRYPOINT ["/usr/bin/python3", "/opt/ssh-mcp/run.py"]


