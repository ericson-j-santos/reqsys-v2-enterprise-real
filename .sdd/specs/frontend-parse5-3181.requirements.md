# ReqSys #3181 — Dependência de testes do frontend
A atualização via jsdom deve impedir a volta de parse5 vulnerável (GHSA-wp8c-jm64-5g84).
## Critérios de aceite
- Aceitar 8.1.1 e rejeitar 8.0.1 inclusive em dependência aninhada.
- Bloquear parse5 ausente, versão ilegível ou arquivo de versões ausente ou ilegível.
- Executar testes de regressão, compilação e npm audit --audit-level=high na mesma revisão, com validação independente.
