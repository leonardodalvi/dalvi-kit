# dalvi-kit

Minhas skills para agentes de código, reunidas num plugin só.

As skills seguem o padrão aberto [Agent Skills](https://agentskills.io), então
o mesmo repositório serve o Claude Code e outros harnesses.

## Instalação

Escolha uma forma por harness. Instalar de duas formas no mesmo harness
duplica as skills.

### Claude Code

```
/plugin marketplace add leonardodalvi/dalvi-kit
/plugin install dalvi-kit@leonardodalvi
```

### Codex

```bash
codex plugin marketplace add leonardodalvi/dalvi-kit
codex plugin add dalvi-kit@leonardodalvi
```

### GitHub Copilot (CLI e VS Code)

```bash
copilot plugin marketplace add leonardodalvi/dalvi-kit
copilot plugin install dalvi-kit@leonardodalvi
```

No VS Code, também dá para rodar **Chat: Install Plugin From Source** com
`https://github.com/leonardodalvi/dalvi-kit`.

### Gemini CLI

```bash
gemini skills install https://github.com/leonardodalvi/dalvi-kit.git --path plugins/dalvi-kit/skills
```

### Cursor, OpenCode, Windsurf, Amp e outros

```bash
npx skills@latest add leonardodalvi/dalvi-kit -a <agente>
```

Sem `-a`, o instalador pergunta para quais agentes instalar. Essa forma copia
os arquivos e não se atualiza sozinha: rode `npx skills@latest update`.

## Skills

| Skill | Como aciona | O que faz |
| --- | --- | --- |
| `grill-me` | Só você (no Claude Code, `/dalvi-kit:grill-me`) | Entrevista em rodadas que transforma uma ideia solta em decisões tomadas por você |
| `grilling` | O agente aciona sozinho, ou o `grill-me` chama | O método da entrevista: árvore de decisões, fronteira, rodadas com resposta recomendada (no Claude Code, pela caixa de perguntas, com a recomendação como primeira opção), confirmação antes de agir |
| `web-design-guidelines` | O agente aciona sozinho quando você pede revisão de UI, acessibilidade ou UX | Revisa código de interface contra as Web Interface Guidelines da Vercel e aponta cada problema em `arquivo:linha` |
| `playwright-cli` | O agente aciona sozinho quando precisa usar um navegador ou rodar testes Playwright | Abre e controla um navegador pelo `playwright-cli` (navegar, clicar, preencher, capturar tela, gravar vídeo, simular requisições) e roda, depura e gera testes Playwright |
| `prod-data-guard` | O agente aciona sozinho quando vai ler ou alterar dado de produção (banco, API REST, carga em massa) | Explora só a estrutura, sem imprimir valor de campo. Para alterar, faz ensaio sem gravar, pede confirmação digitada, aplica, confere linha a linha contra a fonte e apaga os temporários com dado pessoal |
| `session-closeout` | O agente aciona só quando você pede, com essas palavras, para encerrar a sessão ("encerra a sessão", "wrap up") | Registra os procedimentos e as soluções achadas depois de um erro, anexa uma entrada ao log do dia, reescreve o estado e commita só os arquivos que a sessão tocou, sem levar junto o trabalho de outras sessões |
| `meeting-minutes` | O agente aciona sozinho quando há transcrição ou gravação de reunião para virar ata (`.vtt`, export do Teams, texto de gravador) | Transforma a transcrição em diálogo legível e escreve a ata com as decisões (e quem decidiu) e as ações (responsável, prazo, critério de aceite). Grava a ata no lugar que a regra de privacidade do projeto define e encaminha cada decisão e cada ação ao destino do projeto, pedindo confirmação antes de criar item ou mandar mensagem num sistema externo |
| `scrub-before-send` | O agente aciona sozinho quando um `.docx`, `.pptx`, `.xlsx` ou `.pdf` vai sair (para cliente, publicação, e-mail), sobretudo quando foi feito a partir do arquivo de outro cliente | Inspeciona o arquivo sem alterá-lo e relata o que ele carrega fora da tela: metadados e autor, modelo vinculado, comentários, revisões, slides ocultos, anotações, texto alternativo, cabeçalhos, campos com caminho local e os termos proibidos, inclusive quando estão partidos em trechos. Depois do seu aval, limpa uma cópia, varre de novo, confere a integridade e entrega o caminho |
| `ingest-book` | O agente aciona sozinho quando você entrega um livro (PDF, EPUB, DOCX, HTML, Markdown; MOBI/AZW3 sem DRM) e pede para registrá-lo nas notas ou na base de conhecimento | Confere se o livro já está registrado (ISBN ou título e autor, qualquer edição) e para se estiver. Extrai o texto por capítulo, fora do projeto. Leitores em paralelo, guiados por um brief comum, tiram conceitos, frameworks, procedimentos e heurísticas com capítulo e página. Monta um plano (criar, enriquecer, linkar, propor, descartar) e só escreve depois do seu aval: uma nota-hub do livro e notas atômicas de conceito, com os links conferidos por script |
| `security-audit` | O agente aciona sozinho em auditoria de segurança, busca de vulnerabilidades ou pen test do código; numa pergunta curta sobre um arquivo, pode responder sem ela. No Claude Code, a revisão do diff da branch continua com o `/security-review` embutido; para usar a da Cloudflare, peça a skill pelo nome | Em pergunta ou revisão focada, orienta sem gravar arquivo. Na auditoria completa, um script divide o código em unidades, um subagente só de leitura revisa cada uma, outro confere os achados e um relatório único junta tudo. A auditoria em seis fases, com reprodução em sandbox, fica para quando você pede. Também revisa um diff ou PR, confere as dependências e rascunha o modelo de ameaças (`THREAT-MODEL.md`) |

O `playwright-cli` precisa do programa instalado: `npm install -g @playwright/cli@latest`,
ou um Playwright local no projeto (`npx playwright cli`). No Claude Code, a skill
declara `allowed-tools`, que libera os comandos `playwright-cli` e
`npx playwright` sem pedir confirmação enquanto ela está ativa.

As regras do `web-design-guidelines` ficam numa cópia fixa dentro da skill
(`references/command.md`), em vez de serem baixadas a cada revisão. Para
atualizar, baixe de novo o `command.md` do
[vercel-labs/web-interface-guidelines](https://github.com/vercel-labs/web-interface-guidelines)
e troque o commit citado no `SKILL.md` e em `THIRD_PARTY_NOTICES.md`.

O `prod-data-guard` traz o método, não as regras de cada lugar. Quais sistemas
são somente leitura, quem confirma uma alteração e com que palavra, e onde
podem ficar os arquivos temporários ficam no `CLAUDE.md` ou no `AGENTS.md` do
projeto, e a skill manda procurar ali. Sem regra no projeto, ela pede a
confirmação a quem fez o pedido.

O `session-closeout` também traz só o método. Onde ficam os procedimentos, o
log do dia e o arquivo de estado, o formato da mensagem de commit, os trailers
proibidos e se pode dar push ficam no `CLAUDE.md` ou no `AGENTS.md` do projeto.
Sem regra no projeto, ela não cria pastas de registro no repositório: deixa uma
nota de passagem na pasta temporária do sistema e faz um commit local, sem push.
Arquivo que outra sessão também alterou entra só com as linhas desta sessão; o
que já existia sem estar no git, como o log do dia começado por outra sessão,
fica fora do commit, e ela avisa.

O `meeting-minutes` também traz só o método. Onde ficam as atas, quais reuniões
são privadas (conversa a dois, reunião que discute pessoa identificada) e o que
não pode sair da pasta delas, e para onde vão as decisões e as ações ficam no
`CLAUDE.md` ou no `AGENTS.md` do projeto. A reunião é classificada inteira: se
uma parte dela é privada, a ata toda vai para a pasta privada, e o conteúdo não
sai de lá sem o seu aval, item por item. Sem regra no projeto, se a reunião
tem dado pessoal, ela pergunta onde gravar antes de escrever qualquer arquivo.
O conversor `scripts/transcript_to_dialogue.py` precisa de Python 3, sem
dependências; sem Python, o agente faz a mesma limpeza lendo o arquivo.

O `scrub-before-send` também traz só o método. A lista de termos que não podem
sair (clientes anteriores, números de proposta, padrão de ID interno) e a pasta
dos arquivos para cliente ficam no `CLAUDE.md` ou no `AGENTS.md` do projeto, ou
vêm do seu pedido. Sem lista, ela propõe candidatos a partir do que achou e
pergunta. O original nunca é alterado, e nada muda antes do seu aval. Antes de
confiar num resultado zero, o script planta cada termo e confere que o acha. O
`scripts/scrub.py` precisa de Python 3 e não tem dependências para `.docx`,
`.pptx` e `.xlsx`. Para limpar `.pdf`, precisa do `pypdf`; sem ele, a inspeção
é mais fraca, e o caminho é limpar o documento de origem e exportar o PDF de
novo. Na planilha, abas ocultas, nomes definidos, vínculos externos e caches de
tabela dinâmica são relatados, mas não removidos, porque as fórmulas dependem
deles.

O `ingest-book` também traz só o método. Onde ficam a nota-hub, as notas de
conceito e o registro de livros, o frontmatter, o idioma das notas, os caminhos
privados que nunca recebem link, o registro de procedimentos e o formato do
commit ficam no `CLAUDE.md` ou no `AGENTS.md` do projeto. Sem regra de destino,
ela pergunta antes de escrever. O conteúdo vem só do arquivo, nunca do que o
modelo lembra do livro, e o texto extraído fica numa pasta temporária, apagada
no fim. As notas destilam, não recontam: juntas, ficam em até um terço das palavras
do livro, com mais espaço para as notas de procedimento densas. Livro com DRM ou senha é recusado; PDF escaneado para e pede OCR. O
`scripts/extract_book.py` precisa de Python 3: EPUB, DOCX, HTML e texto saem só
com a biblioteca padrão; PDF usa o PyMuPDF (`pip install pymupdf`), o `pypdf` ou
o `pdftotext` do poppler, o que houver; MOBI e AZW3 passam pelo `ebook-convert`
do calibre. PDF em duas colunas, de origem digital ou escaneado com OCR, sai
lido coluna a coluna e sem os cabeçalhos correntes (PyMuPDF ou `pdftotext`); o
`info` acusa `columns: 2` e, pelo fólio dos cabeçalhos, a diferença entre a
página do PDF e a impressa, que o `--page-offset` leva aos marcadores
`[p. N]`. O `scripts/check_wikilinks.py` não tem dependências e acusa link
sem destino e link para caminho ignorado pelo git. Os leitores rodam em
subagentes; num harness sem eles, a leitura é sequencial, um relatório por vez.

Na auditoria completa, o `security-audit` grava os arquivos (relatório,
achados em JSON e a linha de base para a próxima auditoria) numa pasta fora do
repositório auditado, por padrão `~/security-audit-skill/<repo>/run-<N>`. Para
gravar em outro lugar, diga a pasta no pedido. Os scripts precisam de Node.js
18 ou mais novo e de git, e a auditoria completa, de um harness com subagentes.
Antes de começar, a skill mostra quantos agentes vai usar e pede o seu aval: o
custo cresce com o código (a Cloudflare mediu de US$ 17 a US$ 51 por
auditoria). A auditoria por unidades e a revisão de diff só leem o código. A de
seis fases executa código do repositório apenas numa sandbox do sistema
operacional, sem rede. A checagem de dependências manda nomes e versões de
pacotes públicos para a base OSV, e só com o seu aval. Para código em que você
não confia, a Cloudflare recomenda rodar o agente num contêiner descartável; o
kit de contêiner dela fica no repositório original. Trate o relatório como
confidencial: a skill manda não copiar o valor de segredos, mas num teste deste
kit o relatório trouxe os que estavam escritos no código.
A auditoria completa custa bem mais que uma revisão comum: no teste do kit, no
perfil quick e num repositório de 11 arquivos, foram 15 subagentes, 26 minutos
e cerca de US$ 10. No Windows, as CLIs dos validadores não rodam, porque o Node
não tem ali `O_NOFOLLOW` e `O_NONBLOCK`. No teste, o agente validou pelas
funções que elas exportam.

## Estrutura

```
.claude-plugin/marketplace.json    o marketplace "leonardodalvi"
plugins/dalvi-kit/
  .claude-plugin/plugin.json       o plugin e a versão
  skills/<nome>/SKILL.md           uma pasta por skill
  skills/<nome>/agents/openai.yaml nome e regra de acionamento no Codex
```

## Adicionar uma skill

1. Crie `plugins/dalvi-kit/skills/<nome>/SKILL.md` com `name` e `description`
   no frontmatter. O `name` é igual ao nome da pasta.
2. Crie `agents/openai.yaml` ao lado, com `interface.display_name` e
   `interface.short_description`.
3. Se só você deve acionar a skill, marque nos dois arquivos:
   `disable-model-invocation: true` no `SKILL.md` (Claude Code) e
   `policy.allow_implicit_invocation: false` no `openai.yaml` (Codex).
4. Se ela chamar outra skill do kit, use o nome puro, que vale em qualquer
   harness: `Call the Skill tool with "<nome>"`. Pode acrescentar que, no
   Claude Code, ela aparece como `dalvi-kit:<nome>`.
5. Suba a `version` em `plugins/dalvi-kit/.claude-plugin/plugin.json`.
6. Valide: `claude plugin validate .` e `claude plugin validate ./plugins/dalvi-kit`.
7. Faça commit e push. No Claude Code de cada máquina:
   `claude plugin marketplace update leonardodalvi` e depois
   `claude plugin update dalvi-kit@leonardodalvi`.

## Créditos

- `grill-me` e `grilling` vêm de
  [mattpocock/skills](https://github.com/mattpocock/skills), sob licença MIT.
- `web-design-guidelines` vem de
  [vercel-labs/agent-skills](https://github.com/vercel-labs/agent-skills), e as
  regras, de
  [vercel-labs/web-interface-guidelines](https://github.com/vercel-labs/web-interface-guidelines),
  ambos sob licença MIT.
- `playwright-cli` vem de
  [microsoft/playwright-cli](https://github.com/microsoft/playwright-cli), sob
  licença Apache 2.0, com o texto da licença dentro da pasta da skill.
- `prod-data-guard` foi escrita para este kit. As consultas de PostgreSQL em
  `references/exploration-recipes.md` adaptam a skill `schema-exploration` de
  [timescale/pg-aiguide](https://github.com/timescale/pg-aiguide), sob licença
  Apache 2.0, com a licença e o `NOTICE` dentro da pasta da skill.
- `session-closeout` foi escrita para este kit, a partir da skill `handoff` de
  [mattpocock/skills](https://github.com/mattpocock/skills), sob licença MIT,
  com inspiração na `retro` do mesmo repositório. Da `wrap-up` de
  [rohitg00/pro-workflow](https://github.com/rohitg00/pro-workflow), que não
  declara licença, vieram só ideias, sem texto copiado.
- `meeting-minutes` adapta a skill `meeting-minutes` de
  [github/awesome-copilot](https://github.com/github/awesome-copilot), sob
  licença MIT. A leitura de transcrição, a regra de privacidade antes de
  escrever e o encaminhamento com confirmação foram acrescentados para este kit.
- `scrub-before-send` foi escrita para este kit, com um script próprio que usa
  só a biblioteca padrão do Python. Das skills `docx`, `pptx` e `pdf` da
  Anthropic, sob licença Apache 2.0, vieram só ideias; nenhum código foi
  copiado.
- `ingest-book` foi escrita para este kit, com scripts próprios. O método de leitores em paralelo com um brief comum veio do uso no vault do autor.
- `security-audit` vem de
  [cloudflare/security-audit-skill](https://github.com/cloudflare/security-audit-skill),
  sob licença MIT, sem alteração e com o texto da licença dentro da pasta da
  skill.

Os avisos de copyright e as licenças estão em
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
