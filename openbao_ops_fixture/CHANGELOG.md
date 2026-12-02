# 0.1.0-test.3
- Corrige caminho absoluto do audit declarativo compartilhado exclusivamente pelo par de Rafts descartáveis, conforme teste local test.3 aprovado; origem e destino continuam isolados. Acrescenta diagnóstico de unseal por etapa e leitura cgroup swap.
- test.2: CMS e roundtrip Google Drive PASS, restore FAIL UNSEAL_TIMEOUT. Causa suspeita, não confirmada. Reexecutar somente gate de backup.

# 0.1.0-test.2
- Ensaio de snapshot cifrado externo e recuperação isolada; sem alteração da test.3.

# 0.1.0-test.1
- Ensaio de rede interna, TLS/cert auth e carga moderada.
