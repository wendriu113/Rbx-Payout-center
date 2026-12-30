# Roblox Payout Counter

## Estado atual

- Painel individual em `painel.bat` e comandos de terminal em `iniciar.bat`. Consulte o [README](README.md) para instalação e uso.
- Cada abertura do painel exige confirmação da conta. A seleção de perfis é independente por aba.
- Consulta direta à API com até 100 itens por página, novidades a cada 5 minutos e revisão a cada 30 minutos ou sob demanda.
- SQLite por conta e transação. O histórico parcial continua sinalizado. O destaque de grupo é opcional e configurado localmente.
- Visão geral, pagamentos, histórico, contas e configurações. Exportação de PDF por grupo e CSV por horário.

## Manutenção

- Removidas capturas de desenvolvimento e cópias compiladas do Python. Dados, relatórios, fontes e licenças preservados.
- Revisão de pendências e ordem dos grupos compartilhadas entre terminal e painel. PDF gerado em memória.
- Verificados integridade e totais do SQLite em leitura, exportações, consulta offline e tratamento de limite da API.
- Navegação, filtros, recarga e isolamento de duas contas testados em navegador com sessões simuladas e banco temporário.

## Revisão de código

- Corrigidos retomada de carga parcial, falha temporária, validação de datas e conflito entre cargas da mesma conta. O painel volta a tentar leituras locais que falharam.
- Sessões encerradas limpam os cookies. O estado da aba inclui apenas campos selecionados.
- O índice consultas_por_conta foi confirmado com EXPLAIN QUERY PLAN em banco temporário.
- Nove testes de regressão passaram. Conferidos também sintaxe Python e JavaScript, SQLite em leitura, CLI offline, navegação, filtros, recuperação de HTTP 503 e downloads. Autenticação online simulada.

- Instalação automática — painel.bat e iniciar.bat chamam preparar.bat. Em cópia temporária, testados criação da .venv, instalação, inicialização sem índice de pacotes, consulta offline e reinstalação de requests.
- Limpeza final — 21 ícones sem uso e estilos redundantes removidos. Atalhos testados offline sem Playwright e sem gerar cache na raiz. Nove testes passaram. O teste visual usou Playwright antes de removê-lo da .venv.
