# API — Minha Evolução 0.1.0

Base: /api/v1. Formato JSON UTF-8. Persistência SQLite.

A API é privada e deve ser acessada pela sessão autenticada do Home Assistant/Ingress ou pelo proxy HA-MCP após a instalação. Não publicar a porta do App.

## Convenções

- Datas no formato AAAA-MM-DD.
- Horários no formato HH:MM.
- Medidas numéricas; campos opcionais podem ser omitidos ou enviados como null.
- Erros no formato error.code e error.message.
- Corpo JSON máximo de 64 KiB.
- Escritas da API exigem Content-Type application/json; Origin/Referer, quando enviados, devem corresponder à mesma origem. Formulários HTML validam Origin/Referer.
- Chamadas via Supervisor exigem peer 172.30.32.2 e X-Ingress-Path válido; o servidor aceita o prefixo presente ou já removido pelo proxy.
- Listas retornam até 100 registros nesta versão.

## Endpoints

| Método | Caminho | Operação |
|---|---|---|
| GET | /health | Versão e estado da API |
| GET | /dashboard | Perfil, última avaliação, próxima sessão e histórico recente |
| GET | /profile | Ler perfil |
| PUT | /profile | Atualizar apelido, idade e altura |
| GET | /measurements | Listar avaliações |
| POST | /measurements | Criar avaliação parcial |
| GET | /workouts | Listar sessões |
| POST | /workouts | Planejar sessão |
| PATCH | /workouts/{id} | Atualizar data, título, estado ou observações |
| GET | /workouts/{id}/sets | Listar séries |
| POST | /workouts/{id}/sets | Registrar série |
| GET | /training-preferences | Ler frequência, dias e horário |
| PUT | /training-preferences | Atualizar preferências |

## Avaliação corporal

POST /measurements aceita measured_on, weight_kg, bust_cm, waist_cm, abdomen_cm, hips_cm, thigh_right_cm, thigh_left_cm, shoulders_cm e notes.

É obrigatório informar pelo menos uma medida. A resposta inclui waist_hip_ratio somente quando cintura e quadril estão disponíveis.

## Sessões

POST /workouts aceita scheduled_for, title e notes. Estados válidos: planned, completed, skipped e rescheduled. Ao marcar uma sessão como concluída, a API registra completed_at.

## Séries

POST /workouts/{id}/sets aceita exercise_name, set_number, reps, resistance, resistance_unit, rpe e notes. Unidades: kg, lb, elástico, peso corporal ou outro. RPE entre 0 e 10. A combinação sessão/exercício/número da série é única.

## Preferências

PUT /training-preferences aceita sessions_per_week, days e preferred_time. Dias usam 0 para segunda até 6 para domingo. A lista pode ficar vazia até a usuária escolher os dias. Salvar preferências não cria sessões nem envia notificações.

## Erros esperados

400 para entrada inválida ou avaliação vazia; 403 para origem fora do Ingress; 404 para rota ou sessão inexistente; 409 para série duplicada; 413 para corpo acima do limite; 500 para falha interna sem expor SQL ou caminhos locais.

## Homologação MCP pendente

Após a instalação, testar pelo proxy HA-MCP uma leitura do painel e uma escrita sintética seguida de leitura. Não usar dados pessoais no primeiro teste.
