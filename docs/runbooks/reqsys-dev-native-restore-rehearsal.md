# Ensaio de backup e reversão do ReqSys DEV sem Docker

## Evidência de 12/12/2026

Base de referência: `a05e64bbc58a15314b42cfa9314f1d415535b05b`. Runtime DEV observado: `97a8348e856292bece8b161217a92ffab2fb17da`. O [gate de versão](https://github.com/ericson-j-santos/reqsys-v2-enterprise-real/actions/runs/48990006907/job/150682141883) deve continuar bloqueando a divergência; a main não equivale a uma release aprovada.

No Debian/WSL2, o ensaio nativo PostgreSQL 15 executou em diretório descartável como usuário sem privilégios, com socket Unix privado e sem escuta TCP. Verificou SHA-256 do backup, restauração das duas linhas sintéticas, rejeição de arquivo inválido, isolamento da base original e restauração de dados igual ao estado inicial em uma terceira base. O cluster temporário foi encerrado. Os 18 testes do classificador de convergência existente também passaram no SHA de referência.

O ensaio não acessa o banco do DEV, não testa migrações do produto, não atesta a reversão do aplicativo, não reutiliza dados reais e não publica aplicativo ou localizador. O script precisa de PostgreSQL 15 instalado em Debian e deve rodar como usuário não root; não instala nada.

## Antes de trocar a versão em operação

1. Registrar aprovação explícita do SHA da release DEV e validar a rota nativa e o runner, sem reaproveitar label do perfil Docker. A PR #3141 trata do contrato de prontidão; não é evidência de publicação física.
2. Inventariar o banco DEV real sem ler segredos, gerar backup protegido e testar a restauração em alvo isolado autorizado. Validar versão, esquema, extensões, integridade e migrações da release, com saídas sanitizadas.
3. Construir API e frontend do SHA aprovado, provisionar candidato paralelo sem exposição pública, sem envio ao Teams e sem gravar na base ativa. Validar prontidão, assets, autenticação, versão e reversão da aplicação antes do corte.
4. Com autorização de corte, alternar a origem de modo reversível, sem mudar os gates. Reler o SHA e o localizador externamente e repetir a validação real. Em falha, reverter a aplicação e o banco conforme plano aprovado, sem sobrescrever dados novos inadvertidamente.
