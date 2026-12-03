# Validação — 02/12/2026

Atualização: base importada e inscrição por CPF.

- `manage.py test`: 46 testes aprovados, incluindo importação acima de 45 pessoas sem ocupar vagas, reimportação sem duplicação, recuperação de zeros em CPF numérico, rejeição integral de arquivos inválidos e nomes conflitantes, cadastro somente com CPF da base e nome obtido da planilha.
- Dois botões independentes para limpeza: inscrições e resultados mantendo a base, ou base importada mantendo inscrições e resultados. Confirmação por pop-up, sem campo de digitação. Acesso restrito, POST, CSRF e rejeição de ações com a versão antiga verificados. Confirmações públicas antigas não reaparecem depois da limpeza.
- `tools/qa_concurrency.py`: 60 confirmações concorrentes a partir da base, exatamente 45 inscrições e 15 bloqueadas. Oito pedidos de sorteio simultâneos preservaram um resultado.
- `tools/qa_management.py`: upload XLSX pelo painel no Chrome, cadastro só por CPF no sorteador e na página pública, nome correto na revelação, cancelamento dos dois pop-ups, limpeza independente de cada grupo e nova importação. Painel verificado em 1440 e 390 px, sem transbordamento ou erros JavaScript.
- `tools/qa_browser.py`: cadastro por CPF, duplicidade, login, sorteios, limite de vagas, exportações e telas de computador/celular aprovados.
- `manage.py check` e `manage.py makemigrations --check --dry-run`: sem problemas e sem migrações pendentes.
- Migração `0003_rosterperson` aplicada. O arquivo fornecido `Sorteio.xlsx` foi importado: 2.571 pessoas válidas, sem duplicidades. Comparação com o backup confirmou que as 3 inscrições e os 2 resultados anteriores foram preservados integralmente.
- Novas evidências fictícias: `artifacts/importacao-base-desktop.png` e `artifacts/importacao-base-celular.png`. Os roteiros usam bancos temporários; a importação real foi executada separadamente, após backup consistente em `backups/`.
- Bloco compacto com os dois botões: `artifacts/reiniciar-botoes-desktop.png` e `artifacts/reiniciar-botoes-celular.png`.
- Pop-up personalizado com as cores do sistema, fundo desfocado, descrição da ação e destaque para os dados mantidos. Confirmar, cancelar, fechar, Escape e clique no fundo verificados; cancelar não envia a limpeza. Foco inicial em Cancelar e retorno ao botão de origem conferidos. Layout validado em 1440, 390 e 320 px. Evidências: `artifacts/confirmacao-base-desktop.png`, `artifacts/confirmacao-base-390.png`, `artifacts/confirmacao-base-320.png` e `artifacts/confirmacao-inscricoes-desktop.png`.

## Verificações anteriores — 26/11/2026

Ambiente: Windows, Python 3.14.3, Django 5.2.19, SQLite e Google Chrome instalado.

- `manage.py check`: sem problemas.
- `manage.py makemigrations --check --dry-run`: sem migrações pendentes.
- `manage.py test`: 30 testes aprovados, incluindo bloqueio com zero ou um inscrito, dois ganhadores distintos a partir de dois inscritos, acesso restrito à apresentação e API, CSRF, cadastro integrado, exclusão com liberação de vaga/CPF, reinício preservando inscritos e rejeição de pedidos de rodadas antigas.
- `tools/qa_concurrency.py`: 60 cadastros em 12 threads; exatamente 45 inscritos, 15 bloqueados e vagas numeradas de 1 a 45, sem repetição.
- Mesmo ensaio: oito pedidos simultâneos para o primeiro sorteio preservaram um único resultado. O segundo sorteio escolheu outra pessoa.
- `tools/qa_browser.py`: cadastro público, confirmação, CPF duplicado, login do organizador, busca por nome, bloqueio com um inscrito, dois sorteios com apenas dois inscritos e encerramento das inscrições ao preencher as 45 vagas verificados no Chrome.
- A rota `/organizador/sorteios/` agora mostra somente a entrada visual do sorteador: logos, título, animações e botão **Entrar no sorteador**. Os cartões dos dois sorteios, regras e contagem foram removidos. A entrada e o acesso à apresentação foram conferidos em 1920×1080, 1440×900, 1280×720, 1024×600, 844×390, 390×844 e 320×568, com os elementos principais visíveis e sem rolagem.
- Telas verificadas em 1440 px e 390 px, sem transbordamento horizontal da página e sem erros JavaScript. A tabela do painel tem rolagem própria no celular.
- PDF de exemplo com os 45 nomes e CPFs conferidos por extração de texto, incluindo paginação. Excel conferido nos testes automatizados, incluindo texto em nomes que poderiam ser interpretados como fórmulas.
- `tools/qa_live_draw.py`: entrada em tela cheia, áudio gerado e medido no navegador, volume e silêncio, animação de suspense, fogos desenhados no canvas e som de vitória. Com apenas dois inscritos, foram revelados dois ganhadores distintos, sempre um por vez. Um pedido rejeitado devolveu a tela à espera; uma resposta perdida após salvar o sorteio foi recuperada sem refazer o resultado.
- Apresentação verificada em 1920×1080, 1440×900, 1366×768, 1280×720, 1024×600, 844×390, 390×844 e 320×700, no modo normal e em tela cheia. A contagem de inscritos foi removida da apresentação. A tela se ajusta à altura disponível, sem rolagem horizontal ou vertical, mantendo nome, logos e controles dentro da área visível. Nome de 150 caracteres conferido sem sobreposição. Também foi conferida a entrada com movimento reduzido e sem suporte a tela cheia e áudio. Nenhum erro JavaScript.
- A animação alterna nomes dos participantes aptos em vez de números. A captura das mudanças de texto no navegador confirmou a alternância e a exclusão do primeiro ganhador na animação do segundo sorteio. Os textos auxiliares de instrução após os botões foram removidos nos estados prontos para sortear e com resultado.
- `tools/qa_management.py`: cadastro, busca por nome com e sem acentos, exclusão e início do sorteio na mesma tela. O botão de início ativa a apresentação e revela o ganhador. Foram conferidos cancelamento de confirmações, reinício mantendo participantes, exclusão de ex-ganhador após reinício, novo cadastro na vaga liberada e nova rodada com dois ganhadores diferentes.
- Mesmo roteiro: uma aba antiga não conseguiu iniciar o segundo sorteio após reiniciar a rodada; um reinício durante o suspense cancelou a revelação antiga; uma confirmação antiga de reinício não apagou um novo resultado. Exclusão pelo painel e lista integrada no celular conferidas. Nenhum erro JavaScript.
- A migração `0002_drawstate` foi aplicada: adiciona o identificador da rodada para impedir ações desatualizadas e não altera inscrições nem resultados existentes.

Evidências locais, geradas somente com dados fictícios:

- `artifacts/inscricao-desktop.png` e `artifacts/inscricao-celular.png`.
- `artifacts/painel-desktop.png` e `artifacts/painel-celular.png`.
- `artifacts/sorteios-desktop.png` e `artifacts/sorteios-celular.png`.
- `artifacts/sorteios-dois-inscritos.png`.
- `artifacts/entrada-sorteador-1440.png`, `artifacts/entrada-sorteador-390.png` e `artifacts/entrada-sorteador-844.png`.
- `artifacts/exemplo-participantes.pdf` e `artifacts/exemplo-participantes.xlsx`.
- `artifacts/ao-vivo-entrada.png`, `artifacts/ao-vivo-espera.png` e `artifacts/ao-vivo-suspense.png`.
- `artifacts/ao-vivo-primeiro-sorteado.png` e `artifacts/ao-vivo-segundo-sorteado.png`.
- `artifacts/ao-vivo-nomes-segundo-sorteio.png` e `artifacts/ao-vivo-nomes-longos.png`.
- `artifacts/ao-vivo-1920.png`, `artifacts/ao-vivo-1280.png`, `artifacts/ao-vivo-390.png` e `artifacts/ao-vivo-nome-longo.png`.
- `artifacts/gestao-participantes-integrada.png`, `artifacts/gestao-confirmar-reinicio.png` e `artifacts/gestao-participantes-celular.png`.

Os roteiros de verificação usam bancos temporários separados, com participantes e credenciais fictícios, sem alterar os dados do evento. O script `iniciar.ps1` solicita a criação do organizador na primeira execução.

Esta verificação cobre a execução local. Hospedagem pública, proxy HTTPS e acesso simultâneo por dispositivos externos dependem do ambiente de implantação e não foram verificados.
