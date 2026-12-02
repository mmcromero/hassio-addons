# 0.1.0-test.2
- Usa GHCR oficial com o mesmo digest ARM64 após timeout TLS no Docker Hub; sem alteração funcional.

# 0.1.0-test.1
- Primeira candidata ARM64 OpenBao 2.7.3; base oficial pinada pelo digest do manifest ARM64.
- Serviço persistente selado/não inicializado; TLS loopback; QA sintética isolada com fail closed.
- Sem credenciais reais, rede pública ou dependência de serviço na Forja.
