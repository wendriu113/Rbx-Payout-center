# Roblox Payout Counter

Programa local para Windows que acompanha pagamentos de grupos do Roblox. Mostra no painel ou no terminal quantos Robux cada grupo pagou, quanto ainda está pendente e quando o programa detectou cada mudança.

**Para começar**, dê dois cliques em `painel.bat` para abrir o painel ou em `iniciar.bat` para usar somente o terminal. Se for a primeira vez neste computador, siga a [instalação](#instalação).

## Painel local

1. Abra `painel.bat`. O endereço é [127.0.0.1:8765](http://127.0.0.1:8765). Toda abertura ou recarga começa sem uma conta selecionada. Para consultar o histórico offline, use `.\iniciar.bat --salvos`.
2. Para iniciar a sincronização, encerre com **Ctrl+C** qualquer monitor antigo da mesma conta. Para usar outras contas na mesma aba, escolha **Contas Roblox → Adicionar conta** após conectar a primeira.
3. Na janela **Conectar conta Roblox**, preencha **Cookie .ROBLOSECURITY** e clique em **Conectar com Roblox**. Confira o perfil e clique em **Confirmar**. Use o ícone de olho para conferir o valor se necessário. Não salve o cookie no gerenciador de senhas.
4. O monitor de cada perfil conectado roda enquanto o terminal permanecer aberto. Fechar a aba não encerra os monitores. Ao reiniciar o painel, reconecte as contas para retomar as consultas online.

A visão geral mostra subtotais se o histórico estiver incompleto. A pesquisa filtra a tabela de grupos. O PDF contém o resumo dos grupos da conta inteira e o CSV mostra as atualizações por horário e grupo. Em **Pagamentos**, os filtros recalculam os valores de todos os resultados, inclusive das páginas seguintes. A descrição é genérica porque o banco guarda apenas pagamentos de grupo. Em **Histórico**, os horários correspondem às verificações concluídas após a carga inicial.

**Desconectado** indica que a tela mostra os últimos dados salvos no SQLite. Clique em **Conectar e atualizar**, informe a sessão na janela de conexão do painel e confirme o perfil. A conexão inicia uma consulta. Com a conta conectada, **Atualizar agora** busca novidades e revisa as pendências sem esperar o próximo ciclo. Confira **Última consulta** para saber quando a leitura terminou. O painel também detecta novas gravações do monitor de terminal, mas não controla esse processo.

Cada aba mostra apenas as contas validadas e confirmadas nela. O programa é para uso individual neste PC. Quem tiver acesso aos arquivos locais ainda pode ler o SQLite. O arquivo `dados/perfis.json` guarda dados de identificação, avatar, apelido e perfis ocultos. Remover um perfil preserva os pagamentos. Ao reconectá-lo, o histórico volta a aparecer.

## Funcionalidades

- Filtra pagamentos de grupos, incluindo *Community Payout* e *Group Payout*.
- Autentica as consultas online pelo cookie da própria conta, sem abrir navegador.
- Separa os valores recebidos e pendentes por ID de grupo. Para fixar um grupo no topo, coloque apenas seu ID numérico em `dados/grupo_destaque.txt` e reinicie o programa. Sem essa preferência, a lista começa pelos maiores valores recebidos.
- Consulta até 100 itens por página e verifica novidades a cada 5 minutos.
- Salva os pagamentos em SQLite por conta e identificador da transação (`idHash`), evitando duplicatas.
- Gera um PDF com os ícones e valores por grupo e um CSV com as atualizações por horário local.
- Permite consultar os dados salvos mesmo sem internet.

## Comandos

No terminal PowerShell do VS Code, abra a pasta do projeto e escolha um comando.

| Comando | O que faz |
| --- | --- |
| `.\painel.bat` | Abre o painel local e permite conectar perfis. |
| `.\iniciar.bat` | Verifica novidades a cada 5 minutos e revisa pendências a cada 30 minutos. |
| `.\iniciar.bat --salvos` | Mostra os valores salvos e as últimas 8 verificações da conta mais recente, sem internet nem cookie. |
| `.\iniciar.bat --validar` | Confirma a sessão e o acesso à primeira página sem gravar pagamentos ou alterar o banco. |
| `.\iniciar.bat --uma-vez` | Faz uma única verificação, sem iniciar o monitor contínuo. |
| `.\iniciar.bat --pendentes` | Busca novidades e confere os pagamentos até a pendência mais antiga. |

Mantenha o computador ligado e o terminal aberto para receber atualizações automáticas. Pressione **Ctrl+C** para encerrar o monitor antes de iniciar outra consulta online.

## Instalação

Use Windows com [Python 3.11 ou mais recente da série 3](https://www.python.org/downloads/windows/). O projeto foi testado com Python 3.14.7.

Com internet na primeira execução, dê dois cliques em `painel.bat` ou `iniciar.bat`. Ambos chamam `preparar.bat`, que cria a pasta `.venv` se necessário e instala as dependências de `requirements.txt` só nesse ambiente.

Nas próximas execuções, os pacotes compatíveis são reutilizados. Se faltar algum, o instalador tenta baixá-lo novamente. Com as dependências já instaladas, `iniciar.bat --salvos` funciona offline.

## Sessão local

Cada execução online exige um cookie `.ROBLOSECURITY` válido da sua própria conta. Em painel.bat, o formulário envia o valor ao processo Python local apenas para autenticação. A aplicação limpa o campo após o envio e mantém a sessão em memória. Use apenas o endereço local indicado acima. Em iniciar.bat, o valor fica visível no terminal. Não compartilhe a tela. O programa confirma a identidade com o Roblox antes de consultar os pagamentos.

O monitor usa requests para consultar diretamente a API do Roblox e reutiliza conexões, sem navegador ou Playwright. Os ícones usam uma sessão separada, sem credenciais. A sessão fica na memória durante a execução. Ao encerrar o monitor ou se a sessão expirar, será preciso informar o cookie novamente. O programa não importa perfis do Brave e não grava o cookie no SQLite, nos relatórios ou em arquivos de configuração.

O cookie dá acesso à conta. Não o envie por chat e não o inclua em comandos, capturas de tela ou arquivos. Consulte as [orientações de segurança do Roblox](https://en.help.roblox.com/hc/pt-br/articles/203313380-Mantenha-sua-conta-segura).

## Como as atualizações funcionam

Na primeira consulta de uma conta, o programa percorre o histórico disponível e respeita as pausas indicadas pelo Roblox. Essa carga inicial forma a base de comparação e fica fora da contagem de novidades.

Depois, cada verificação começa pela página mais recente. O programa avança até encontrar registros conhecidos anteriores ao horário de referência. Assim, consegue buscar mais de 100 pagamentos novos e distinguir transações feitas no mesmo instante.

**Pendências antigas** são revisadas no primeiro ciclo com histórico salvo e depois no primeiro ciclo após 30 minutos da última revisão concluída por conta. O monitor avança até passar pela pendência mais antiga. Se o Roblox recusar uma página, a revisão fica incompleta e o monitor tenta buscar as novidades separadamente.

**Histórico incompleto** indica que os valores são parciais. O Roblox pode limitar o acesso às transações antigas. O programa também exibe o aviso por precaução quando a carga inicial termina em 9.900 ou 10.000 registros. Uma verificação bem-sucedida de novos pagamentos preserva esse aviso.

## Onde encontrar cada parte do código

| Arquivo | Responsabilidade |
| --- | --- |
| `main.py` | Consulta o Roblox, percorre as páginas e coordena as atualizações do monitor. |
| `banco.py` | Mantém o histórico no SQLite e calcula os totais por conta e grupo. |
| `painel.py` | Serve o painel local, controla os perfis por aba e executa os monitores. |
| `icones.py` e `relatorio.py` | Baixam imagens públicas dos grupos e montam o PDF. |
| `interface/index.html` e `interface/*.css` | Definem a estrutura, o tema e o layout das telas. |
| `interface/painel.js` | Controla a navegação e busca as atualizações no servidor local. |
| `interface/contas.js` | Gerencia conexão, edição e seleção de perfis. |
| `interface/dados.js` | Exibe os indicadores e as tabelas, aplica filtros e inicia downloads. |

## Arquivos e resultados

| Arquivo local | Conteúdo |
| --- | --- |
| `dados/grupos.pdf` | Ícone, nome, ID, quantidade de pagamentos e Robux recebidos e pendentes por grupo. |
| `dados/atualizacoes.csv` | Data e hora local de cada verificação, grupo, novos pagamentos e mudanças de status. |
| `dados/pagamentos.sqlite3` | Pagamentos individuais, grupos, consultas e histórico de mudanças. |
| `dados/perfis.json` | Identificação, apelidos e avatares dos perfis locais. |
| `dados/icones/<ID>.png` | Imagem de cada grupo quando disponível. |

O horário no CSV indica quando terminou cada verificação após a carga inicial. A data original do pagamento fica no banco. Quando não há novidades, a linha da verificação fica com o grupo em branco e os valores zerados.

**Liberados** são Robux que passaram de pendentes para recebidos. **Reabertos** fizeram o caminho inverso. Essas mudanças atualizam o saldo de cada categoria sem aumentar a quantidade de pagamentos.

Para preservar o histórico, faça uma cópia de `dados/pagamentos.sqlite3` com o monitor encerrado. Mantenha a pasta `dados` privada. Quem tiver acesso aos arquivos locais poderá ler os resultados anteriores.

## Testes de regressão

No PowerShell, execute `.\.venv\Scripts\python.exe -B -m unittest discover -v` na raiz do projeto. O arquivo `test_monitor.py` usa um banco temporário e respostas simuladas. Os testes não precisam da sua sessão do Roblox.

A cobertura inclui retomada da primeira importação, concorrência, pagamentos duplicados, mudanças de status, validação de datas, isolamento entre abas e limpeza de sessão.

