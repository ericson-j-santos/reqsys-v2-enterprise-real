# Admissão de notificações Teams antes dos efeitos externos

## Falha e escopo

O workflow_run 39956696535 (job 120424198297) enviou uma mensagem de triagem concluída após um upstream Ollama skipped, sem evidência material. O consumidor também resolvia locator e configurava credenciais antes de identificar remediação sem reruns.

Este hotfix mantém o comportamento de entrega existente apenas para eventos materiais admitidos. Não muda destinatários, credenciais, permissões, fallback, cron do locator, gates ou tratamento do runtime.

## Critérios de aceite

1. O job notify-teams não inicia para upstream skipped, cancelled ou neutral.
2. Preparação/admissão precede todo uso de locator e secrets de entrega; env do job não contém secret.
3. No-op de remediação registra reason=no_material_remediation sem criar payload de entrega.
4. Evidência ausente, versão incorreta, conclusão desconhecida, contador inválido ou efeito não comprovado falha fechado antes do envio.
5. Triagem com evidência OK, DEGRADED ou BLOCKED continua notificável; motivo real preservado.
6. Commits main e notificações manuais continuam usando preparação e entrega canônica, sem alteração de destinatário.
7. Preparação baixa evidência uma única vez; entrega usa o payload já preparado, sem reclassificar após ler credenciais.
8. Os testes executam o Python real embutido da preparação com fixtures sintéticas, incluindo skipped sem chamada de rede e remediação no-op sem payload.
9. Guardrails de redirect sem Authorization, fallback, locator e resultado estrito permanecem intactos.

## Validação e limites

Regressão nativa em tests/test_teams_notification_admission.py, contrato Teams existente e invariantes do locator. Executar no Pre-PR e no workflow Teams Commit Notification Contract para o HEAD exato.

Nenhum teste deve enviar mensagem, ler secret, acessar host, iniciar Docker ou comprovar ACK humano. Publicação ainda depende da janela de bootstrap explicitamente autorizada, devido ao consumidor legado na main. O gate conjunto 39962211237, reference OPS-GAP-TEAMS-NATIVE-CI-BOOTSTRAP, admite este hotfix com a substituição nativa PostgreSQL necessária para validar a PR sem Docker. O gate anterior 39960114802 cobria apenas Teams e não foi reutilizado para ampliar escopo. A decisão de gate não substitui a autorização específica de manutenção, o READY_FOR_PR, os checks nem a revisão.

## Fora de escopo e rollback

Este componente não implementa a migração PostgreSQL/CI, descrita em especificação complementar do mesmo incremento atômico. Recuperação de host, novas credenciais, publicação de produto, alteração de observabilidade e desligamento permanente de notificações permanecem fora do escopo. Reverter somente estes arquivos e restaurar qualquer estado operacional de manutenção separadamente registrado; não reenviar eventos antigos sem classificação e deduplicação.

## Incremento de continuidade #3063 — 22/12/2026

A falha de transporte HTTP 503 no produtor PR CI Remediation (run 51093538526) deixou o relatório ausente. O consumidor 51093621146 rejeitou evidência inválida/ausente; o vínculo histórico exato permanece hipótese. Este incremento, autorizado para integração revisável pelo titular, reutiliza a admissão existente; não altera a decisão de bootstrap histórica nem autoriza operação física, publicação do produto, merge ou envio.

### Critérios de aceite adicionais

10. HTTP/URLError/timeout capturável produz relatório terminal sanitizado com identidade numérica do run produtor, status transport_failed, código de erro, método, status HTTP e efeitos não verificados; contagem de reruns desconhecida é null. Processo sai com erro 2, sem repetir requisições ou supor operação concluída.
11. O relatório é persistido atomicamente e relido; falha de armazenamento continua falha. No consumidor, identidade divergente ou status novo inválido rejeita antes de locator, segredos e envio. Falha de transporte produz source_execution_failed, nunca no_material_remediation nem evento material.
12. Relatório v1 legado sem os novos campos preserva o contrato anterior; relatório novo concluído e vinculado mantém os caminhos no-op/material. Log registra somente IDs numéricos de origem/consumidor, sem expor payload/segredo.
13. Testes reproduzem HTTP 503 na leitura GET da issue após efeito parcial simulado, falha POST parcial, erro de conexão, sucesso e identidade divergente. Executar testes do produtor e consumidor no Pre-PR e preservar todos os testes do contrato Teams.
14. Correção de origem não certifica a entrega. Locator DEV vigente, recepção real por identidade independente e replay sem duplicidade permanecem critérios operacionais separados. Falha abrupta do processo ou upload ainda pode impedir evidência, sem desbloqueio artificial.

Risco residual: a falha de transporte pode ter ocorrido após efeitos externos; o recibo não autoriza repetir a mutação. Reverter apenas a alteração de origem/admissão após avaliação de compatibilidade, sem desligar controles.
