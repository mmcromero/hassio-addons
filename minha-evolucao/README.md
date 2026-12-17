# Fábrica de Ideias - Minha Evolução

Aplicativo pessoal para Home Assistant. A versão 0.1.0 reúne perfil, avaliações corporais e registro de treinos. A arquitetura permite adicionar Nutrição como módulo futuro.

O código-fonte e os dados pessoais permanecem separados: o repositório de desenvolvimento não contém medidas reais, registros de treino, backups ou credenciais. O banco de dados é persistido exclusivamente em `/data/minha-evolucao.db`.

**Estado da entrega:** o build OCI multiarch da revisão de código foi aprovado na Forja para linux/amd64 e linux/arm64, com 25 testes executados no estágio de teste do Dockerfile. O pacote público do Home Assistant não declara `image:`; portanto, a primeira instalação executará o Dockerfile no Supervisor ARM64. O build e a homologação reais no Home Assistant ainda precisam ser observados.

O scan Trivy da imagem final não foi executado. Isso não equivale a declarar a imagem livre de vulnerabilidades. O Home Assistant Ingress permanece como única entrada web; não há portas externas nem acesso administrativo ao host.
