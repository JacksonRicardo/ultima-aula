# Última aula presencial

Sistema para organizar as inscrições da última aula presencial e realizar dois sorteios ao vivo entre os participantes confirmados. A interface é em português, com identidade visual do Senac e Senac Labs e layouts para computador e celular.

## Funcionalidades

### Importação de participantes

- Importação de nomes e CPFs por planilha Excel `.xlsx`, com as colunas **Nome** (ou **Nome completo**) e **CPF**.
- A base importada pode ter mais de 45 pessoas e não ocupa vagas de inscrição.
- Validação dos dados com indicação das linhas que precisam de correção. Planilhas com erros são recusadas por inteiro.
- Reimportação sem duplicar pessoas, preservando as inscrições e os resultados existentes.

### Inscrição por CPF

- Inscrição pública **somente com o CPF**, sem criar conta, com o nome preenchido a partir da base importada.
- Validação do CPF e bloqueio de inscrições duplicadas ou de pessoas fora da base.
- Limite de **45 participantes**, com número de inscrição e contador de vagas disponíveis.

### Painel do organizador

- Acesso com usuário e senha para gerenciar o evento.
- Lista de inscritos com busca por nome e CPF mascarado nas telas.
- Exclusão de participantes após confirmação, liberando a vaga para nova inscrição. Para excluir um ganhador, é necessário reiniciar os sorteios antes.
- Exportação de todos os inscritos em **Excel e PDF**, incluindo número da inscrição, nome, CPF completo, data do cadastro e resultados atuais dos sorteios.

### Sorteios e apresentação ao vivo

- **Dois sorteios com ganhadores distintos**, disponíveis a partir de **dois inscritos confirmados**.
- Apenas os inscritos confirmados participam. O primeiro ganhador fica fora do segundo sorteio.
- Apresentação em tela cheia com animação de nomes, fogos de artifício, música e controles de volume e silêncio.
- Revelação de um ganhador por vez, com o botão **Preparar 2º sorteio** para avançar e os controles **01** e **02** para rever os resultados.
- Resultados salvos com data, hora e organizador, preservados ao atualizar a página.
- Painel **Participantes** integrado ao sorteador, com cadastro por CPF, busca e exclusão sem sair da apresentação.
- Interface adaptada para computador e celular, com respeito à preferência de movimento reduzido do dispositivo.

### Reinício dos dados do evento

Cada ação tem sua própria confirmação:

- **Reiniciar sorteios**: apaga os dois resultados e permite uma nova rodada, mantendo os inscritos.
- **Reiniciar inscrições e confirmações**: apaga as inscrições e os resultados dos sorteios, liberando as 45 vagas e mantendo a base importada.
- **Limpar base importada**: apaga os nomes e CPFs importados, mantendo as inscrições confirmadas e os resultados dos sorteios.

Cancelar a confirmação mantém os dados. A conta do organizador é preservada em todas as ações.

## Telas do sistema

As capturas abaixo usam dados fictícios. Clique em uma imagem para abri-la em tamanho original.

### Inscrição e painel do organizador

| Inscrição pública por CPF | Painel e importação da base |
| --- | --- |
| [![Página pública com formulário de inscrição por CPF e contador de vagas](docs/imagens/inscricao-desktop.png)](docs/imagens/inscricao-desktop.png) | [![Painel do organizador com indicadores, importação de nomes e CPFs, lista e exportações](docs/imagens/painel-importacao-desktop.png)](docs/imagens/painel-importacao-desktop.png) |

### Sorteador ao vivo

| Entrada do sorteador | Revelação do ganhador |
| --- | --- |
| [![Entrada da apresentação com o botão Entrar no sorteador](docs/imagens/entrada-sorteador-desktop.png)](docs/imagens/entrada-sorteador-desktop.png) | [![Primeiro ganhador em destaque com fogos e botão para preparar o segundo sorteio](docs/imagens/sorteio-ganhador-desktop.png)](docs/imagens/sorteio-ganhador-desktop.png) |

### Gestão e confirmações

| Participantes dentro do sorteador | Confirmação de limpeza da base |
| --- | --- |
| [![Painel lateral com cadastro por CPF, busca e lista de participantes confirmados](docs/imagens/participantes-sorteador-desktop.png)](docs/imagens/participantes-sorteador-desktop.png) | [![Pop-up de limpeza da base com descrição dos dados removidos e mantidos](docs/imagens/confirmacao-base-desktop.png)](docs/imagens/confirmacao-base-desktop.png) |

### Versão para celular

| Inscrição pública | Confirmação de limpeza |
| --- | --- |
| [<img src="docs/imagens/inscricao-celular.png" alt="Página de inscrição por CPF adaptada ao celular" width="230">](docs/imagens/inscricao-celular.png) | [<img src="docs/imagens/confirmacao-base-celular.png" alt="Confirmação de limpeza da base adaptada ao celular" width="230">](docs/imagens/confirmacao-base-celular.png) |

---

Desenvolvido com dedicação por Jackson Ricardo.
