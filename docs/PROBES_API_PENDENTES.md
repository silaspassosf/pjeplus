# Probes & Testes Pendentes — Migração API-First (PJePlus)

Documento de controle da campanha de migração de fluxos DOM → API REST (`pje-comum-api` / `pje-gigs-api`), mantendo fallback automático para DOM (e desligável via `PJE_API_FLUXOS=0`).

---

## 1. Já mapeado, validado ao vivo e ligado (API-First)

| Fluxo / Recurso | Endpoints validados | Onde está ligado | Validado em |
|---|---|---|---|
| **BNDT — Inclusão** | `GET .../debitostrabalhistas/adimplentes?polo=PASSIVO` + `POST .../partes/{idParte}/debitostrabalhistas` (`{"idSituacao": 1}`) | `Fix/variaveis.py`, `Fix/extracao.py` (`bndt`), `Mandado/regras.py` | `test_bndt_fluxo.py` + probe real |
| **Modelos de Documentos** | `GET /modelosdocumentos/pastas/raiz` + `POST /modelosdocumentos/modelos/{id}/corpo?substituirVariaveis=true&idProcesso={id}` | `atos/api_fluxos.py` (cache por sessão, 907 modelos) | Processo `4124729` |
| **`anex_` (HTML sem assinatura)** | `GET .../minuta/A/parametros`, `POST .../minuta/A/metadados`, `PUT .../minuta/{id}` | `atos/wrappers_anex.py` (`make_juntada_wrapper`, incl. `anex_carta` c/ substituição de `--`) | Processo `4124729` (`1.81s–3.10s`) |
| **`ato_` (sem assinatura / sem CKEditor custom)** | CLS-API + `GET/POST .../minuta/M/*` + `PUT .../minuta/{id}` + `GET/POST .../documentos/{id}/intimacoes/` + `POST /lancadormovimentos/{id}` | `atos/judicial_fluxo.py` (`ato_judicial`), `atos/api_fluxos.py` | Processo `4124729` (`1.81s–2.83s`, mov `50071`) |
| **Sigilo e Visibilidade em lote** | `POST .../documentos/0/sigilo`, `PATCH .../documentos/0/sigilo`, `POST .../documentos/0/sigilo/0/visibilidadesigilo` | `atos/api_fluxos.py`, `atos/judicial_fluxo.py` (`atribuir_visibilidade_autor`), `Mandado/apoio_fluxos.py` (Argos Etapa 1.5), `Mandado/anexos_argos.py` (Argos Etapas 2/2.1) | Processo `4124729` (`1.13s` ciclo completo) |
| **`pec_` (protótipo `pec_ord_api`)** | `GET /tiposexpediente/`, `GET /expedientesdocumento/{cod}`, `GET /comunicacoesprocessuais/{id}/destinatarios`, `GET /expedientesmeioexpedicao/...`, `GET /expedientesmateria/...`, `POST /comunicacoesprocessuais` (`204`) | `atos/api_fluxos.py` (ainda não ligado na factory oficial) | Processo `4124729` (`2.58s`, HTTP `204`) |

---

## 2. Probes e testes que ainda faltam

### A. Mandado Argos
- [ ] **Etapa 0 — Fechar Expediente (prazo 30) via API**
  - **O que falta:** capturar o `POST`/`PUT` disparado ao clicar em **"Fechar Expedientes"** no modal de Expedientes (`Mandado/entrada_api.py::fechar_intimacao`).
  - **Como testar:** rodar `ContextProbe` em um processo da fila de Mandados que tenha 1 expediente aberto com prazo 30 (a leitura já é API — falta só a mutação de fechamento).
- [ ] **Teste integrado das Etapas 1.5 + 2 + 2.1 em processo Argos real**
  - **O que falta:** executar `retirar_sigilo_fluxo_argos` e `tratar_anexos_argos` em um processo com certidão de devolução + anexos INFOJUD reais para confirmar que o caminho `[API]` completa sem cair no fallback DOM.
- [ ] **BNDT Inclusão em processo Argos real (1 reclamada, sem bloqueio)**
  - **O que falta:** validar o `POST .../partes/{idParte}/debitostrabalhistas` (`idSituacao: 1`) ao vivo em um processo elegível (ex.: 1 empresa adimplente) e confirmar que aparece incluída no `GET .../debitostrabalhistas`.

### B. `pec_` (`make_comunicacao_wrapper`)
- [ ] **Criação de expediente PEC do zero (processo SEM minuta PEC prévia)**
  - **O que falta:** testar `pec_ord_api` em um processo sem nenhuma minuta temporária em `GET /comunicacoesprocessuais/minutas/` para confirmar o caminho `8b` (`POST /minuta/P/metadados` → `PUT /minuta/{id}` → `POST /comunicacoesprocessuais`).
- [ ] **Probe de Endereços / Correios / `checar_sp` / `remover_endereco_invalido`**
  - **O que já temos:** `GET /pessoas/{id}/enderecos` (`200 OK`) e `GET /expedientesmeioexpedicao/{idTipoDest}/{cod}` (`200 OK`).
  - **O que falta:** capturar o payload exato de `POST /comunicacoesprocessuais` quando o meio é **Correios** (com `endereco` selecionado), quando há **múltiplos destinatários** no mesmo `expedientes[]`, e o endpoint de **exclusão/cadastro de endereço** quando `remover_endereco_invalido=True` ou destinatário sem endereço.
- [ ] **Troca condicional de modelo (`trocar_modelo=True`, `modelo_troca_correios='ar-ord'`)**
  - **O que falta:** portar a regra de decisão (Domicílio Eletrônico vs Correios) para função pura sobre o JSON de `destinatarios` + `expedientesmeioexpedicao`, escolhendo `modelo_nome` antes de buscar o corpo do modelo.
- [ ] **Coleta/injeção de conteúdo (`link_ato`, `conteudo_formatado`) sem DOM**
  - **O que falta:** substituir a coleta da timeline/DOM por leitura via `PjeApiClient.timeline()` + injeção no HTML via `substituir_termos_html()` (eliminando o CKEditor em `pec_decisao`, `pec_bloqueio`, `pec_idpj`, etc.).

### C. `anex_` (`make_juntada_wrapper`)
- [ ] **Probe de Upload de PDF binário anexo (`anex_devcp`, `anex_sisbconsulta`, `anex_bloqneg`, `anex_parcial`)**
  - **O que falta:** abrir a tela de juntada pelo botão da toolbar (não direto por `/anexar`) e capturar o `POST` multipart de upload de arquivo PDF anexo + vinculação à minuta `A` (`anexos[]`).
- [ ] **Wrappers com `conteudo_builder` customizado (`advdelete`, `anex_poupa`, `anex_retifidpj`)**
  - **O que falta:** adaptar os builders para retornarem `(marcador, html)` além do callback CKEditor, permitindo rodar via `anexar_documento_api`.

### D. `ato_` (`make_ato_wrapper`)
- [ ] **Ato com `gigs` acoplado**
  - **O que falta:** plugar `criar_gigs` (via API `pje-gigs-api`) após `ato_judicial_api` para liberar também wrappers que passam `gigs=(...)`.
- [ ] **Wrappers com `inserir_conteudo` customizado (ex.: `ato_bloq` com relatório SISBAJUD)**
  - **O que falta:** permitir `html_builder` na factory `make_ato_wrapper` para injetar o relatório no HTML da minuta `M` sem abrir CKEditor.
- [ ] **Ato com `Assinar=True` (híbrido API + UI)**
  - **O que falta:** avaliar se vale criar a minuta + intimações + movimento via API (1.8s) e abrir a URL `/tarefa/{idTarefa}/minutar` apenas para clicar em **Assinar** (PJeOffice).

### E. Argos Nova — Expedição Direta 100% API (`Script/modules/argos/argos.js`)
- [ ] **Probe completo da expedição + assinatura PJeOffice no `/argos`**
  - **O que já está pronto:** modal próprio de revisão no `/detalhe` (`_abrirModalRevisaoArgos`) já pré-preenchido via API + finalização 100% API sem F5 (`_finalizarDetalheViaApi`).
  - **Já capturado no Probe (02/12):**
    1. `POST /pje-argos-api/api/reaproveitamentos?incluirTarefasProprioProcesso=true` (`200`) — payload `{ numeroProcesso, valorExecucao, exequente: { nome, numeroCpj, pessoaFisica }, executados: [{ numeroCpj, pessoaFisica, nome, tipoPolo }], conveniosSelecionados, apenasImoveisEmNomeDosExecutados, desbloquearValoresExcedentes, inserirRe... }`
    2. `POST /pje-argos-api/api/integracao-pje` (`200`) — payload `{ numeroProcesso, tipoExportacao: "CRIACAO_ORDEM", deveCriarDocumentosNoPJe: true, documentosSigilosos: true, deveCriarAtividadesGigs: false, novaOrdem: { ... } }` → retorna `{ id, numeroProcesso, codigoTipoExportacao, documentoPrincipalPreAssinatura }`
    3. `GET /pje-comum-api/api/parametros/PARAMETRO_CODIGO_SEGURANCA_PJEOFFICE` (`200`)
    4. `POST /pje-seguranca/api/pjeoffice/token` (`200`, UUID 36 chars) — exige assinatura via **PJeOffice local** (`127.0.0.1:8800`).
  - **O que ainda falta capturar:**
    1. Os campos finais do JSON `novaOrdem` após `inserirRe...` (truncados no resumo do Probe).
    2. A chamada pós-assinatura do PJeOffice até aparecer a snackbar `"ordem de pesquisa(s) criada com sucesso"`.
  - **Onde ligar:** preencher `ARGOS_EXPEDIR_API` em `Script/modules/argos/argos.js` + chamada PJeOffice local (`127.0.0.1:8800`), rodar `py tools/build_pjeactions_bundle.py` e publicar.

---

## 3. Como executar novos probes

- Usar `ContextProbe` (listener `driver.page.context.on("response", ...)`) + driver headless de `f.py` (`criar_driver_vt(headless=True)` + `_logar_como_pw_visivel(driver)`), **sempre sem assinar** (`Assinar=False`, `assinar='nao'`, `temporario=True`).
- Para desligar a camada API-first temporariamente em qualquer execução: `PJE_API_FLUXOS=0`.
