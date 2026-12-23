# ReqSys #3181 — Dependência de testes do frontend
A atualização via jsdom deve impedir a volta de parse5 vulnerável (GHSA-wp8c-jm64-5g84).
## Critérios de aceite
- Aceitar 8.1.1 e rejeitar 8.0.1 inclusive em dependência aninhada.
- Bloquear parse5 ausente, versão ilegível ou arquivo de versões ausente ou ilegível.
- Executar testes de regressão, compilação e npm audit --audit-level=high na mesma revisão, com validação independente.

## Reconciliação TODO-22
O contrato frontend-parse5-ghsa-wp8c-jm64-5g84 detalha o alerta original. A auditoria adicional exige verificar axios 1.23.0, glob 14.0.6 e minimatch 11.0.10 com instalação limpa, testes e auditoria sem ocorrências. Candidato de referência fdf1b60b. Validar a compatibilidade das versões transitivas na suíte do frontend.
