# 954: verificação de recuperação DEV (12/12/2026)

- API original, main `a05e64bbc58a15314b42cfa9314f1d415535b05b`, executada com TestClient e SQLite descartável, sem configuração real ou rede externa: liveness, readiness, health e build-info retornaram HTTP 200. SHA de build conferido.
- Controle negativo injetou falha na sonda do banco: `/health` passou a 503 enquanto `/api/runtime/readiness` continuou 200. Na promoção exigir as duas rotas e prova PostgreSQL; readiness isolada não prova o banco.
- Ensaio separado Debian WSL2/PostgreSQL 15 por socket privado: dump, restauração de 2 linhas, preservação da origem, rejeição de dump corrompido e rollback reproduzidos. Não é teste integrado API–PostgreSQL.
- Banco operacional não alterado. O backup DEV existente é um registro de 03/10, sem restauração comprovada nem aceite de corte. Não promover esse backup. Próximo gate: snapshot atual verificado, restauração isolada, migrações, API contra PostgreSQL, autenticação e rollback. Túnel e GitLab não foram alterados.
