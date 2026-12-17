# Fábrica de Ideias - Minha Evolução

Aplicativo pessoal para Home Assistant. A versão 0.2.0, disponibilizada para homologação móvel, oferece rotinas guiadas A/B/C para glúteos, quadril e coxas, início, retomada e conclusão de sessões, registro de séries e cargas, histórico corporal e preferências.

O banco SQLite permanece exclusivamente em `/data/minha-evolucao.db`. O código público não contém medidas pessoais, dados reais de treino, backups ou credenciais. A área web usa apenas Home Assistant Ingress na porta interna 8099, sem portas externas e sem acesso administrativo ao host.

A revisão 0.2.0 passou no build OCI offline da Forja para linux/amd64 e linux/arm64; o Dockerfile executa 33 testes automatizados antes de montar o runtime. **Isso não substitui a homologação da interface no Android**, especialmente navegação inferior, rolagem, teclado, registro de séries e persistência.

O scan Trivy não foi executado; não declarar a imagem livre de vulnerabilidades. Nutrição permanece módulo futuro.
