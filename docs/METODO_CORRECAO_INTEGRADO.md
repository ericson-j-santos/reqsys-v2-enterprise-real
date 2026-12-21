# Método de correção integrado

Método operacional canônico para correções neste repositório. Reutiliza agentes,
filas e frentes existentes; não cria agente, fila, demanda nem solução
concorrente. Complementa `AGENTS.md` e o gate
`scripts/agent_increment_gate.py`.

**Especificar antes de executar, executar antes de avançar, validar antes de
concluir.**

## Especificação obrigatória (INC-01)

Toda pendência nomeia, nesta ordem: **defeito, próxima ação, próximo item,
passo, incremento**. A especificação técnica completa contém defeito,
esperado × observado, evidência, causa-raiz separando **confirmada** de
**hipótese**, impacto Pareto, local da alteração, critério de aceite, testes,
validação, responsável, continuidade e bloqueio. Placeholder não conta.
Especificação incompleta bloqueia a execução e nomeia o campo faltante
(fail-closed).

## Fluxo

1. **Revalidar o estado real.** Reler main/head/PR/run na fonte e recarregar a
   página antes de afirmar rodando, falhou ou verde. Relatório colado de outra
   IA é alegação até conferir.
2. **Reconciliar sem duplicar (INC-02).** Buscar por chave canônica,
   `event_id` ou `idempotency_key` antes de criar issue, TODO ou PR. Achou:
   atualizar e reler o registro existente; replay sem escrita nova é o correto.
   Correção vai na frente existente, nunca numa terceira solução concorrente.
3. **Menor incremento seguro.** Branch/PR existentes, mudança reversível, custo
   adicional R$ 0,00, sem segredo em Git/log/chat e teste de regressão do
   defeito exato. Nunca afrouxar gate, gramática ou orçamento de segurança para
   o check passar.
4. **Telemetria por fase.** Passo longo emite progresso sanitizado com flush
   visível: início, heartbeat, fim/falha, duração, orçamento e restante. Erro
   nomeia fase e causa. Separar prompt, geração, load e fila antes de ajustar
   prompt, modelo ou timeout; timeout escondido em sub-chamada é defeito de
   observabilidade. Microchamadas compartilham o orçamento total da fase, com
   folga entre partes.
5. **Builder ≠ Validator.** Quem implementa não aceita o próprio incremento. A
   validação independente confere critério de aceite, casos negativos e
   invariantes de segurança, não a narrativa do Builder.
6. **Prova no destino.** Aceite é readback no destino: dado relido, mensagem
   recebida com recibo, objeto instalado, SHA idêntico nos probes ou replay sem
   duplicidade. CI verde, commit, merge e fila são passos, não aceite. Sem
   recibo fresco, execução governada falha fechada.

## Gates

- Merge, deploy, produção, gasto e irreversível só com autorização nomeada
  para aquela ação; autorização não se amplia por inferência nem se pede de
  novo dentro do mesmo escopo.
- Card expirado não significa executado: verificar o efeito real antes de
  repetir.
- Identidade sem autorização explícita recebe 403 sem token; default que
  concede acesso funcional não é fail-closed.
- Runtime ambíguo (cardinalidade/identidade não provada) bloqueia sem mutação
  e nomeia contagens; self-heal só inicia candidato único provado.
- Normalização determinística pode remover forma (fence, branco, comentário);
  AST e casos de validação continuam autoridade.
- Fixture SQLite em memória sem `StaticPool` dá banco vazio por thread;
  conferir o padrão já presente no repo antes de inventar setup.

## Anti-padrões

Página defasada como estado; ajuste marginal sem telemetria da fase; terceira
solução/PR/agente concorrente; CI verde tratado como aceite operacional;
afrouxar validação para passar; esconder erro de sub-chamada sob a fase
errada; devolver passo manual sem esgotar a rota automática segura.

## Checklist

```text
[ ] Estado real relido (main/head/PR/run), página recarregada
[ ] Defeito + evidência + causa (confirmada × hipótese) nomeados
[ ] Próxima ação / próximo item / passo / incremento escritos
[ ] Critério de aceite antes de implementar
[ ] Busca exata feita: sem issue/TODO/PR duplicado (INC-02)
[ ] Menor correção na frente existente; custo R$ 0; sem segredo
[ ] Teste de regressão do defeito exato adicionado
[ ] Telemetria por fase visível no log; erro nomeado por causa
[ ] Builder ≠ Validator; validação independente feita
[ ] Prova no destino (readback/recibo/SHA/replay), não só CI verde
[ ] Merge/deploy/gasto só com autorização nomeada
[ ] Relatório: resultado, prova, risco residual, pendência, próxima ação
```

Arquivos canônicos relacionados: `AGENTS.md`, `docs/00_INDICE_CANONICO.md`,
`scripts/agent_increment_gate.py`.
