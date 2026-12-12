# Ensaio integrado API + PostgreSQL 15 no 954

12/12/2026, Debian WSL2, sem Docker no ensaio. Backend ReqSys do SHA a05e64bbc58a15314b42cfa9314f1d415535b05b. Dependências da requirements.txt em diretório temporário, wheels de PyPI, sem instalação global.

O cluster descartável usou socket Unix privado, sem TCP. Uma linha do dump sintético foi restaurada, a API original retornou 200 em liveness, readiness, health e build-info, e uma consulta via engine da própria API confirmou o conteúdo restaurado. Fonte sintética preservada; cluster encerrado. Não comprova backups reais, frontend, autenticação nem publicabilidade.

Execute o script com REQSYS_BACKEND e REQSYS_MODULES apontando para a cópia imutável do backend e para as dependências isoladas. Não forneça credenciais ou configurações reais. O original e o túnel não foram alterados. A evidência anterior aponta um backup DEV de 03/10 não validado para corte; o diagnóstico da origem histórica aponta o runtime legado. A porta 5432 ocupada no Windows não prova que o banco correto esteja pronto. Antes de expor: obter backup recente da fonte DEV autorizada, identificar a instância, restaurar em destino separado, comparar e provar acesso mínimo/rollback.
