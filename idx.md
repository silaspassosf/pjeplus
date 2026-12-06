# PJePlus — Índice de Navegação Precisa (IDX)

Atualizado: 2026-11-20 (campanha de limpeza e simplificação Playwright ativa)

> **PROCESSO DE LIMPEZA E CENTRALIZAÇÃO CONCLUÍDO NA BRANCH `refactor/pw-limpeza` (pronto para revisão e merge em `main`):**
> - **Branch de trabalho desta campanha:** `refactor/pw-limpeza` (base `main` preservada intacta em `657cb84`).
> - **Foco exclusivo:** grafo vivo de `pw.py` (`pw.py`, `x.py`, `Play/pjeplay/`, `Fix/`, `atos/`, `SISB/`, `bianca/`, `Mandado/`, `Prazo/`, `PEC/`, `Peticao/`, `api/`), 100% Playwright nativo (`Fix/espera.py`, `Play/pjeplay/nativo.py`, `Page`/`Locator`).
> - **Resultado consolidado:** **77.436L → 61.658L (-15.778 linhas / -20,4%)** | comentários `#` **4.484 → <360 (-92%, preservando só workarounds/diretivas)** | **100% dos módulos de negócio com 0 padrões Selenium (`LIMPO`)** | ratchet atualizado para **114 arquivos migrados garantidos** (`909 → 661`, `-248` padrões).
> - **Validação final executada:** `py_compile` 100% (0 SyntaxWarning) + `py tools/check_pw.py` (APROVADO) + `py tools/check_imports.py` (55/55 OK) + smoke real `"X" | py pw.py` (`EXIT=88` OK) + `py -m pytest tests -q` (zero regressões frente ao baseline, +10 testes novos: motor geral + fluxo Prazo 7 etapas).
> - **Andamento das ondas (Etapas 0–4 + Centralização Fases A–F):**
>   - [x] **Etapa 0 — Baseline verde:** zeradas as 3 regressões prévias do `tools/check_pw.py` (`atos/anexos_sigilo.py`, `SISB/processamento/minutas_campos.py`, `tests/test_atualizacao_rapida.py`).
>   - [x] **Etapa 1 — Poda AST-verificada de comentários/docstrings e simplificação inicial (Lotes 1–10):** `Fix/entrada_campos.py` (-44%), `pw.py`, `x.py` (-26%), `api/`, `Fix/`, `Prazo/`, `Mandado/`, `PEC/`, `Peticao/`, `bianca/`, `SISB/`, `atos/`, `Play/pjeplay/`.
>   - [x] **Etapa 2 — Simplificação estrutural e migração Playwright nativa (Lotes 2.1–2.5):** `SISB/` 100% migrado (**239 → 0, 21 arquivos `[MIGRADO!]`**); `atos/comunicacao.py` decomposto em helpers coesos.
>   - [x] **Etapa 3 — Motor Playwright e auditoria de shims:** `Play/pjeplay/nativo.py` e `Play/pjeplay/api_resiliencia.py` zerados; P9 confirmada (0 chamadores externos de `Fix.selenium_base`); 12 shims sem chamadores em `Fix/` mapeados.
>   - [x] **Etapa 4 — Ratchet:** `tools/pw_baseline.json` atualizado para 114 arquivos migrados garantidos.
>   - [x] **Fase A — Centralização API + Calendário:** criado `Fix/calendario.py` (usado por `PEC`, `SISB`, `x.py`); unificado `PjeApiClient` + `buscar_todas_paginas` + helpers/resolvers em `Fix/variaveis.py` (`api/variaveis_*.py` reduzidos a re-exports finos, -831L).
>   - [x] **Fase B — Eliminação de espelhos duplicados em `SISB/`:** `SISB/relatorios_integracao.py`, `SISB/ordens_execucao.py`, `SISB/processamento_campos_reus.py` e `SISB/processamento_relatorios.py` delegando para `SISB/processamento/*` (-557L).
>   - [x] **Fase C — Achados de `TRADUCAO_MONOLITO_GIGS.md`:** `SEL_EDITOR_CONTEUDO` (3 condições) e `SEL_SOBRESTAMENTO_PRAZO_BTN` (escopado em `pje-motivos-sobrestamento`) centralizados em `Fix/seletores_catalogo.py`; `data-label` prioritário + raw strings em `Prazo/loop_orquestrador.py`.
>   - [x] **Fase D — Motor Geral Parametrizável (`Fix/motor_fluxo.py`):** criado `FluxoSpec` + `executar_fluxo_lote` + `abrir_detalhe_processo` (com 5 testes unitários em `tests/test_motor_fluxo.py`) e adotado em **P2B** (`Prazo/p2b_gateway.py`), **PEC** (`PEC/runtime_pec.py`) e **Mandado** (`Mandado/entrada_api.py`).
>   - [x] **Fase E — Deduplicação `bianca/` → `Fix/`:** `bianca/selenium_utils.py` (733L → 52L, -674L) delegando para os helpers Playwright nativos canônicos de `Fix/`.
>   - [x] **Fase F — Simplificação do fluxo `Prazo` pré-P2B (7 etapas com barreiras Playwright):** `Prazo/loop_orquestrador.py` unifica Prazos vencidos (`painel/global/14` → fases Liquidação+Execução → lista 100 → livres + `xs1`) e Cumprimento de providências (`painel/global/6` → lista 100 → livres + `xs1`) em `_executar_painel_livres_xs1()` com barreiras explícitas (`URL`, spinners, backdrop, paginação e modal); `Prazo/loop_lote.py` e `Prazo/loop_execucao_final.py` reduzidos a re-exports finos (**-1.199L** líquidos, +5 testes em `tests/test_prazo_fluxo.py`).

> **LEITURA OBRIGATÓRIA PARA IA:** Este arquivo é o filtro de escopo primário e inegociável. Antes de qualquer Grep, Glob ou Agent de exploração, consulte este índice. Se o índice não cobrir o termo buscado, a busca é permitida — mas o índice deve ser atualizado ao final. Buscas genéricas sem consulta prévia a este índice são proibidas.

> **REGRAS ALWAYS-ON DE ARQUITETURA (vigem para qualquer agente):**
> 1. `.agents/rules/anti-selenium.md` — Playwright é a única via; proibido reintroduzir Selenium.
> 2. `.agents/rules/comparacao-historica.md` — branch de trabalho sempre `main`; em caso de dúvida/falha, compare com `968047a^`. A comparação é diagnóstica, não modo de restauração. Não consulte branches anteriores.
> 3. `gigs-plugin.js` e outras fontes legadas só podem ser consultadas se o prompt as mencionar expressamente. (`LEGADO.md` foi removido em 2026-10-23 — conhecimento destilado em `docs/HISTORICO_LEGADO.md`; conteúdo integral recuperável via git.)
> 4. **Referência de correção: tag `pre-refac`** (commit `37cc8c9c`; ler com `git show pre-refac:<caminho>`) **e a arquitetura real dos submotores `Script/autoactions/*.js`** (ex.: `despacho_engine.js` para conclusão/minuta). Consultar só quando o prompt pedir. O `<pre-refac>:atos/*` é Selenium (`Fix.selenium_base`, `WebDriver`): usar como referência de comportamento/seletor, não copiar verbatim nem usar para decisões de arquitetura — a arquitetura vigente é a dos submotores + `Fix/`.

---

## 0.1 Quick Reference Card — Acesso Direto (Sem Busca)

> **GARANTIA DE NO-SEARCH:** Se a tarefa corresponde a uma linha desta tabela, vá diretamente ao arquivo/função indicados. **Proibido usar grep/search antes de consultar esta tabela.**

### Executor & Motor

| Tarefa | Arquivo | Função/Símbolo |
|---|---|---|
| Rodar o projeto | `pw.py` | `main()` — `py pw.py` |
| Orquestrador de sessão | `x.py` | `main()` — loop driver + fluxos |
| Criar e logar driver | `x.py` | `criar_e_logar_driver(driver_type)` |
| Driver headless (login via janela visível) | `x.py` | `_criar_driver_headless_com_login_visivel()` |
| Selecionar ambiente + fluxo (menus / env) | `x.py` | `selecionar_ambiente_e_fluxo()` |
| Executar fluxo único com retry de API | `x.py` | `_executar_um_fluxo(driver, fluxo, driver_type)` |
| Wrapper de fluxo com log+tempo | `x.py` | `_executar_fluxo(nome, fn, driver)` |
| Normalizar resultado de fluxo | `x.py` | `normalizar_resultado(resultado)` |
| Mapa fluxo → handler | `x.py` | `FLOW_HANDLERS` (dict A–H, L772) |
| Tipo de driver (enum) | `x.py` | `DriverType` — PC_VISIBLE, PC_HEADLESS, VT_VISIBLE, VT_HEADLESS |
| Captura stdout → arquivo + console | `x.py` | `TeeOutput` |
| Logging por sessão (arquivo + erro.md) | `x.py` | `configurar_logging(driver_type, debug)` |
| Purgar progresso antigo | `Fix/monitoramento_progresso_unificado.py` | `limpar_progresso_antigos` |
| Limpar cache/temporários/logs/progresso | `limp.py` | `main()` — `py limp.py [--dias N] [--dry-run] [--sem-progresso]` |
| Backend Playwright | `play/pjeplay/` | `pjeplay.iniciar()` |

### Driver & Sessão

| Tarefa | Arquivo | Função/Símbolo |
|---|---|---|
| Criar driver (PC/VT/headless) | `Fix/core.py` | `criar_driver_PC`, `criar_driver_VT`, `criar_driver_notebook` |
| Login (CPF/auto/manual) | `Fix/sessao.py` | `login_cpf`, `login_automatico`, `login_manual` (F3: canônico; `Fix.utils` re-exporta) |
| Finalizar driver | `Fix/core.py` | `finalizar_driver` |
| Cookies sessão | `Fix/sessao.py` | `salvar_cookies_sessao`, `carregar_cookies_sessao`, `verificar_e_aplicar_cookies` (F3: cópia divergente do core removida) |
| Validar conexão | `Fix/browser_suporte.py` | `validar_conexao_driver` |
| Trocar/fechar abas | `Fix/browser_suporte.py` | `trocar_para_nova_aba`, `forcar_fechamento_abas_extras` |
| Resetar driver | `x.py` | `resetar_driver()` |

### Interação com DOM

| Tarefa | Arquivo | Função/Símbolo |
|---|---|---|
| **Catálogo de Seletores (Ações Semânticas)** | `Fix/seletores_catalogo.py` | `buscar_elemento_por_acao`, `clicar_por_acao`, `obter_catalogo` |
| **Clicar (caso geral)** | `Fix/browser_suporte.py` | `click_headless_safe(driver, seletor)` |
| Clicar em elemento já encontrado | `Fix/core.py` | `safe_click_no_scroll(driver, el)` |
| Clicar com retry | `Fix/core.py` | `safe_click(driver, seletor)` |
| Esperar presença de elemento | `Fix/core.py` | `esperar_elemento(driver, seletor)` |
| **Aguardar Angular renderizar** | `Fix/core.py` | `aguardar_renderizacao_nativa(driver, sel)` |
| Preencher campo Angular Material | `Fix/core.py` | `preencher_campo(driver, sel, valor)` |
| Selecionar opção (mat-select) | `Fix/core.py` | `selecionar_opcao(driver, sel, valor)` |
| Scroll seguro (headless) | `Fix/browser_suporte.py` | `scroll_to_element_safe` |
| Retry genérico | `Fix/core.py` | `com_retry(fn, log=True)` |
| Busca inteligente de seletor | `Fix/core.py` | `buscar_seletor_robusto`, `encontrar_elemento_inteligente` |

### API REST PJe

| Tarefa | Arquivo | Função/Símbolo |
|---|---|---|
| Cliente API principal | `Fix/variaveis.py` | `PjeApiClient` |
| Ponte Selenium→requests | `Fix/variaveis.py` | `session_from_driver` |
| GIGS com fase | `Fix/variaveis.py` | `obter_gigs_com_fase` |
| Texto de documento | `Fix/variaveis.py` | `obter_texto_documento` |
| Domicílio eletrônico | `Fix/variaveis.py` | `obter_domicilio_eletronico_parte`, `verificar_domicilio_eletronico_partes` |
| BNDT (API) | `Fix/variaveis.py` | `verificar_bndt` |
| Timeline/documentos | `Fix/variaveis.py` | `PjeApiClient` (métodos) |
| Buscador de padrões de petições (pós-Vistos + fuzzy) | `Peticao/buscador_padroes/` | `executar_busca_padroes`, `py -m Peticao.buscador_padroes` (usa `/pje-pesquisatextual-api/api/documentos/` + `/modelosdocumentos/pastas/raiz`) |

### Extração & Dados

| Tarefa | Arquivo | Função/Símbolo |
|---|---|---|
| Extrair PDF | `Fix/extracao.py` | `extrair_pdf` |
| Extrair documento HTML/PDF | `Fix/extracao.py` | `extrair_documento`, `extrair_direto` |
| Extrair dados do processo | `Fix/extracao.py` | `extrair_dados_processo` |
| Criar GIGS/comentário | `Fix/extracao.py` | `criar_gigs`, `criar_comentario` |
| BNDT (DOM) | `Fix/extracao.py` | `bndt` |
| Indexar processos | `Fix/extracao.py` | `indexar_processos`, `indexar_e_processar_lista` |

### CKEditor & Clipboard

| Tarefa | Arquivo | Função/Símbolo |
|---|---|---|
| Inserir HTML no editor | `Fix/utils.py` | `inserir_html_editor` |
| Coletar conteúdo formatado | `Fix/utils.py` | `coletar_conteudo_formatado_documento` |
| Clipboard interno | `Fix/utils.py` | `obter_ultimo_conteudo_clipboard`, `salvar_conteudo_clipboard` |

### Logging & Diagnóstico

| Tarefa | Arquivo | Função/Símbolo |
|---|---|---|
| Logger estruturado | `Fix/diagnostico_runtime.py` | `PJELogger`, `log_start`, `log_sucesso`, `log_erro` |
| **Log de erro estruturado & sanitização** | `Fix/diagnostico_runtime.py` | `log_erro_estruturado`, `sanitizar_dados_sensiveis` |
| Debug interativo | `Fix/diagnostico_runtime.py` | `DebugInterativo`, `get_debug_interativo` |
| Medir tempo (decorator) | `Fix/core.py` | `medir_tempo` — ativar com `PJEPLUS_TIME=1` |

### Entry Points de Negócio (chamados por `x.py`)

| Fluxo | Arquivo | Função |
|---|---|---|
| Mandado | `Mandado/entrada_api.py` | `processar_mandados_devolvidos_api` |
| Prazo | `Prazo/loop_orquestrador.py` | `loop_prazo` |
| P2B (GIGS sem prazo) | `Prazo/p2b_gateway.py` | `processar_gigs_sem_prazo_p2b` |
| PEC | `PEC/orquestrador.py` | `executar_fluxo_novo_simplificado` |
| Triagem | `bianca/triagem_engine.py` | `run_triagem` |
| Petição | `Peticao/runtime_pet.py` | `run_pet` |
| SISBAJUD | `SISB/core.py` | `iniciar_sisbajud` |
| DOM (Domicílio Eletrônico) | `bianca/dom_engine.py` | `run_dom_api` ← entry point real (não `run_dom`) |
| Atualização Rápida (PJe-Calc) | `Fix/atualizacao_rapida.py` | `executar_atualizacao_rapida` (motor JS: `Fix/atualizacao_rapida.js`; fluxo K em `x.py`; `somente_busca=True` só abre e confere o CNJ) |
| Teste isolado da Atualização Rápida | `f.py` | `teste_ar_atualizacao` — `py f.py ar` (só busca); `--executar` atualiza de verdade |
| Gap cálculo antigo (>3 meses) teimosinha | `SISB/core.py` | `_atualizar_calculo_antigo` — roda a Atualização Rápida e repuxa o valor via API no ponto `calculo_antigo` das duas minutas |
| Abrir cadastro de minuta (sem reload da SPA) | `SISB/core.py` | `_abrir_cadastro_minuta` — reaproveita página já pronta; renavegar destruía o contexto |
| Porta de prontidão do cadastro (OIDC/"Carregando") | `SISB/core.py` | `_aguardar_cadastro_renderizado` — exige sair de "Carregando", campo utilizável e URL estável (evita "falhar primeiro e dar certo no retry") |
| Juntada: limpeza de abas e editor vazio | `atos/anexos/anexos_juntador_base.py` + `anexos_juntador_helpers.py` | `wrapper_juntada_com_navegacao` passa `fechar_aba_apos=False` ao wrapper interno (não fechar o `/detalhe`); `substituir_marcador_por_conteudo` espera o CKEditor ficar utilizável e retenta 1x |
| Preencher campos da minuta (retry de contexto) | `SISB/processamento/minutas_campos.py` | `_executar_campos_resiliente` — retenta 1x em "Execution context was destroyed"; `_snapshot_cadastro` + `window.__pjeplusCamposLog` dizem o passo exato da falha |

### Atos Judiciais & Comunicação

| Tarefa | Arquivo | Função/Símbolo |
|---|---|---|
| Ato judicial (motor) | `atos/judicial_fluxo.py` | `fluxo_cls`, `ato_judicial`, `make_ato_wrapper` |
| **Inserir modelo no editor (guarda anti-corrida)** | `atos/judicial_modelos.py` | `inserir_modelo_no_editor` |
| 45+ atos prontos | `atos/wrappers_ato.py` | `ato_bloq`, `ato_pesqliq`, `ato_prev`, `ato_ccs`… |
| Comunicação judicial | `atos/comunicacao.py` | `comunicacao_judicial`, `make_comunicacao_wrapper` |
| 19+ wrappers PEC | `atos/wrappers_pec.py` | `pec_ord`, `pec_sum`, `pec_bloqueio`… |
| Movimentar processo | `atos/movimentos_fluxo.py` | `mov`, `mov_simples`, `movimentar_inteligente` |
| Navegar entre tarefas | `atos/movimentos_navegacao.py` | `navegar_para_tarefa` |

### Scripts JS & PJeTools (pastas `scripts/` e `Script/`)

| Tarefa | Arquivo |
|---|---|
| Cliente API REST PJe (JS) | `scripts/pjeapi.js` |
| Auditor de triagem | `scripts/aud_triagem_buckets_iife.js` |
| Probe de painel/API | `scripts/probe_painel_api_iife.js` |
| Gerar bookmarklets | `scripts/gerar_bookmarklets.py` |
| **PJeTools Orquestrador TM** | `Script/pjetools.user.js` |
| **Suite1 — Orquestrador enxuto TM** | `Script/suite1.user.js` (só Alvará + Argos + hcalc; painel próprio de 3 botões) |
| ↳ Armadilha do Suite1: pool de `@require` | Redeclarado no header (TM ignora `@require` aninhado). `alv.user.js` É exigido (único definidor de `window.PjeAlvara`) e deve vir DEPOIS de todo `Script/alvara/*`; `Script/hcalc.user.js` NÃO é exigido (boot replicado). |
| **Motor de Ações Automatizadas (AutoActions)** | `Script/autoactions/autoactions.js` (`window.PjeAutoActions`) |
| ↳ Submotor GIGS (criar/concluir atividade) | `Script/autoactions/gigs_engine.js` |
| ↳ Submotor Despacho (conclusão/minuta/modelo) | `Script/autoactions/despacho_engine.js` |
| ↳ Submotor Anexar (certidão/editor/assinatura) | `Script/autoactions/anexar_engine.js` |
| **Elaboração de Alvará (Orquestrador TM)** | `alv.user.js` / `alv.js` |
| ↳ Módulos de Alvará (extração, estado, minuta) | `Script/alvara/` (`minuta.js`, `overlay.js`, `extracao.js`) |

---

## 0. Árvore de Decisão de Escopo

Para qualquer tarefa, responda em sequência para encontrar os arquivos exatos:

```
TAREFA: "preciso fazer X"

Q1: X envolve driver/login/sessão?
  → SIM: Fix/core.py (driver factory), Fix/sessao.py (login_cpf/cookies), Fix/browser_suporte.py (validação)
  → NÃO: continue

Q2: X envolve API REST do PJe (GIGS, timeline, documentos, partes)?
  → SIM: Fix/variaveis.py (PjeApiClient + todas as funções de API)
  → NÃO: continue

Q3: X envolve extração de PDF/HTML, GIGS, BNDT, indexação de processos?
  → SIM: Fix/extracao.py
  → NÃO: continue

Q4: X envolve CKEditor, coleta de conteúdo, clipboard, recovery de driver?
  → SIM: Fix/utils.py
  → NÃO: continue

Q5: X envolve logger, debug interativo, medir_tempo?
  → SIM: Fix/diagnostico_runtime.py (logger), Fix/core.py (medir_tempo)
  → NÃO: continue

Q6: X envolve progresso/checkpoint/retomada de execução?
  → SIM: Fix/monitoramento_progresso_unificado.py
  → NÃO: continue

Q7: X envolve click/espera/preenchimento em modais PJe?
  → SIM: Fix/core.py (safe_click, esperar_elemento, preencher_campo, aguardar_renderizacao_nativa, click_headless_safe)
  → NÃO: continue

Q8: X é um fluxo de negócio específico?
  → Mandado (Argos/Outros): Mandado/entrada_api.py → Mandado/fluxo_argos.py → Mandado/apoio_fluxos.py → Mandado/regras.py
  → Prazo (ciclo1+2+3): Prazo/loop_orquestrador.py → Prazo/loop_lote.py → Prazo/loop_execucao_final.py
  → P2B (GIGS sem prazo): Prazo/p2b_gateway.py → Prazo/p2b_regras_execucao.py → Prazo/p2b_documentos.py
  → PEC (comunicações/cartas): PEC/runtime_pec.py → PEC/regras_execucao.py → atos/comunicacao*.py
  → Triagem: bianca/triagem_engine.py (runner)
  → Petição: Peticao/runtime_pet.py
  → SISBAJUD: SISB/core.py
  → NÃO: continue

Q9: X é um ato judicial (conclusão, minutar, assinar)?
  → SIM: atos/judicial_fluxo.py (implementação real), atos/judicial_navegacao.py (navegação)
  → NÃO: continue

Q10: X é uma comunicação judicial (PEC, expedição)?
  → SIM: atos/comunicacao.py (orquestrador), atos/comunicacao_preenchimento.py, atos/comunicacao_destinatarios.py
  → NÃO: continue

Q11: X é um movimento processual (navegar entre tarefas)?
  → SIM: atos/movimentos_fluxo.py, atos/movimentos_navegacao.py
  → NÃO: continue

Q12: X é um wrapper/instância concreta de ato ou comunicação?
  → Ato: atos/wrappers_ato.py (45+ atos via make_ato_wrapper)
  → Comunicação: atos/wrappers_pec.py (19+ wrappers via make_comunicacao_wrapper)
  → Movimento: atos/wrappers_mov.py (mov_arquivar, mov_exec, mov_aud, mov_prazo)
  → NÃO: continue

Q13: X envolve anexos/juntada de documentos?
  → SIM: PEC/anexos/anexos_juntador_base.py, PEC/anexos/anexos_wrappers.py
  → NÃO: buscar termo específico na Seção 5 (Índice de Palavras-Chave)
```

---

## 0.5 Fluxo Prioritário — `pw.py` + `scripts/`

> **Prioridade máxima para agentes IA:** Qualquer tarefa que envolva o executor ou scripts JS auxiliares deve começar aqui antes de qualquer outro módulo.

### Executor Principal (`pw.py`)

`pw.py` é o **ponto de entrada real** do PJePlus — não `x.py` diretamente.

```
pw.py
  → inicializa pjeplay (backend Playwright) ou Selenium baseline
  → Fix/monitoramento_progresso_unificado.py: limpar_progresso_antigos()
  → x.py: main()  ← orquestrador de fluxos de negócio
  → play/medicao: gravar relatório em play/medicoes/
```

| Flag | Comportamento |
|---|---|
| `py pw.py` | Playwright nativo ligado (padrão) |
| `py pw.py --selenium` | Baseline Selenium para comparação |
| `py pw.py --trace` | Gera `play/medicoes/<rotulo>.zip` com trace navegável |
| `py pw.py --sem-nativo` | Playwright sem helpers nativos |
| `py pw.py --comparar a.json b.json` | Compara dois relatórios de medição |
| `py pw.py --atualizacao-rapida <CNJ> [--calculo N] [--data dd/mm/aaaa]` | Atualização Rápida do PJe-Calc (fluxo K): data atual automática, sem confirmação; `--calculo` escolhe entre vários cálculos |

**Regra P9 (crítica para PW):** imports de funções de interação DEVEM vir de `Fix.core`, nunca de `Fix.selenium_base` — `pjeplay.nativo.aplicar()` substitui as funções em `Fix.core` via `setattr`; a cópia em `Fix.selenium_base` permanece congelada.

**Backend Playwright:** `play/pjeplay/` — implementa superfície WebDriver sobre Playwright, registrado em `sys.modules` no lugar do `selenium`. Entrada: `py pw.py`. Verificação: `py play/smoke.py --projeto`.

### Pasta `scripts/` — Scripts Auxiliares

| Arquivo | Tipo | Papel |
|---|---|---|
| `pjeapi.js` | JS (30 KB) | Cliente da API REST PJe — endpoints, fetch, autenticação |
| `aud_triagem_buckets_iife.js` | JS IIFE | Auditor de triagem — classifica processos em buckets |
| `probe_painel_api_iife.js` | JS IIFE | Probe do painel API — mapeia seletores e endpoints durante navegação |
| `gerar_bookmarklets.py` | Python | Gerador de bookmarklets — lê fontes JS e compila `.txt` minificados |
| `pjeplus_profile_functions.ps1` | PowerShell | Funções de perfil — helpers de sessão/driver para scripts PS |
| `migrate_selectores_frios.py` | Python | Migrador de seletores frios — move entradas de `seletores_frios.json` |
| `check_try.py` | Python | Checker de try/except — detecta padrões `return False` silenciosos |
| `bookmarklet_dom_filtros.txt` | Bookmarklet | Filtros DOM — aplica filtros no painel do PJe |

**Regra para scripts JS:** scripts IIFE em `scripts/` são executados no DevTools ou via `driver.execute_script()`. Nunca embutir seu conteúdo em f-string Python — usar `carregar_js()` de `Fix/scripts/__init__.py`.

### Orquestrador de Sessão (`x.py`) — Internals

```
x.py: main()
  → selecionar_ambiente_e_fluxo()        ← menus ou PJEPLUS_DRIVER/PJEPLUS_FLUXO (env)
  → configurar_logging(driver_type, debug)
  → criar_e_logar_driver(driver_type)
      → [headless] _criar_driver_headless_com_login_visivel()
          → Tentativa 1: cookies existentes → headless direto
          → Tentativa 2: janela VISÍVEL aberta → login manual (meu-painel | quadro-avisos)
                       → salva cookies → fecha janela → cria driver headless
      → [visível] criar_driver_pc/vt + login_manual
  → loop while fluxo:
      → _executar_um_fluxo(driver, fluxo, driver_type)
          → FLOW_HANDLERS[fluxo](driver)      ← handler específico abaixo
          → retry automático se tempo < 2s (sessão API morta)
      → _resetar_para_painel(driver)
      → _menu_proximo_fluxo()               ← None automático em CI (env var | !stdin.isatty)
```

**FLOW_HANDLERS (`x.py` L772):**

| Letra | Função em `x.py` | Entry point real |
|---|---|---|
| A | `executar_bloco_completo` | Mandado + Prazo + P2B + PEC em sequência |
| B | `executar_mandado` | `Mandado/entrada_api.py::processar_mandados_devolvidos_api` |
| C | `executar_prazo` | `Prazo/loop_orquestrador.py::loop_prazo` + P2B |
| D | `executar_p2b` | `Prazo/p2b_gateway.py::processar_gigs_sem_prazo_p2b` |
| E | `executar_pec` | `PEC/orquestrador.py::executar_fluxo_novo_simplificado` |
| F | `executar_triagem` | `bianca/triagem_engine.py::run_triagem` |
| G | `executar_pet` | `Peticao/runtime_pet.py::run_pet` |
| H | `executar_domicilio_eletronico` | `bianca/dom_engine.py::run_dom_api` |
| K | `executar_atualizacao_rapida_fluxo` | `Fix/atualizacao_rapida.py::executar_atualizacao_rapida` (data atual automática; `PJEPLUS_AR_PROCESSO`/`_CALCULO`/`_DATA`) |

**Modo não-interativo (CI/headless automático):**
```
PJEPLUS_DRIVER=PC_HEADLESS PJEPLUS_FLUXO=A py pw.py
```
Valores válidos para `PJEPLUS_DRIVER`: `PC_VISIBLE`, `PC_HEADLESS`, `VT_VISIBLE`, `VT_HEADLESS`
Valores válidos para `PJEPLUS_FLUXO`: `A` a `H`, `I`, `J`, `K` (ver tabela acima)

**Backend Playwright (`play/pjeplay/`):**

| Arquivo | Papel |
|---|---|
| `__init__.py` | `iniciar()` — troca selenium + aplica helpers nativos via `setattr` |
| `compat.py` | `instalar()` — substitui `sys.modules['selenium']` |
| `launcher.py` | `criar_driver_PC/VT/notebook/sisb` — instancia `PWDriver` |
| `driver.py` | `PWDriver` — superfície WebDriver sobre Playwright |
| `nativo.py` | `aplicar()` — substitui helpers `Fix/` por versões Playwright nativas |
| `waits.py` | `WebDriverWait` compatível com `PWDriver` |
| `api_resiliencia.py` | `instalar_resiliencia()` — retry automático em falhas de rede |
| `medicao.py` | `sessao()`, `etapa()`, `salvar()` — relatório de tempo por backend |
| `headless.py` | `ativar_para_driver()` — camada headless (clipboard virtual, recovery headless); ativada só via `launcher.criar_driver` quando `headless=True` |

---

## 1. Mapa de Domínios Funcionais (Cross-Cutting)

Arquivos agrupados pelo QUE fazem, independente de ONDE estão:

### Driver & Sessão
| Função | Arquivo | Nota |
|---|---|---|
| Criar driver Firefox (PC/VT, visible/headless) | `Fix/core.py` | `criar_driver_PC`, `criar_driver_VT`, `criar_driver_notebook`, `criar_driver_sisb_*` |
| Login (CPF, automático, manual) | `Fix/sessao.py` | `login_cpf`, `login_automatico`, `login_manual` (F3: canônico) |
| Finalizar driver | `Fix/core.py` | `finalizar_driver` |
| Cookies (salvar/carregar) | `Fix/sessao.py` | `salvar_cookies_sessao`, `carregar_cookies_sessao` (F3: canônico) |
| Validação de conexão | `Fix/browser_suporte.py` | `validar_conexao_driver`, `is_browsing_context_discarded_error` |
| Otimizações (iniciar/finalizar) | `Fix/browser_suporte.py` | `inicializar_otimizacoes`, `finalizar_otimizacoes` |
| Abas (trocar, fechar, aguardar) | `Fix/browser_suporte.py` | `trocar_para_nova_aba`, `forcar_fechamento_abas_extras` |
| Resetar driver entre módulos | `x.py` | `resetar_driver()` |

### Interação Selenium (Click, Wait, Preenchimento)
| Função | Arquivo | Nota |
|---|---|---|
| Clique headless-safe | `Fix/browser_suporte.py` | `click_headless_safe` — usar em vez de `.click()` |
| Clique em elemento já encontrado | `Fix/core.py` | `safe_click_no_scroll` |
| Clique com retry e fallback | `Fix/core.py` | `safe_click` |
| Esperar elemento presente | `Fix/core.py` | `esperar_elemento` |
| Aguardar renderização Angular | `Fix/core.py` | `aguardar_renderizacao_nativa` — usar em vez de `time.sleep` |
| Preencher campo Angular Material | `Fix/core.py` | `preencher_campo` |
| Selecionar opção (mat-select) | `Fix/core.py` | `selecionar_opcao` |
| Retry genérico | `Fix/core.py` | `com_retry` — usar `log=True`; se importado direto de `Fix.selenium_base.retry_logic`, o parâmetro é `log_enabled=True` |
| Busca inteligente de seletor | `Fix/core.py` | `buscar_seletor_robusto`, `encontrar_elemento_inteligente` |
| JS base | `Fix/core.py` | `js_base` |
| Scroll seguro (headless) | `Fix/browser_suporte.py` | `scroll_to_element_safe` |
| Limpar overlays (headless) | `Fix/browser_suporte.py` | `limpar_overlays_headless` |

### API REST PJe
| Função | Arquivo | Nota |
|---|---|---|
| PjeApiClient (classe principal) | `Fix/variaveis.py` | Timeline, documentos, partes, cálculos, perícias, GIGS, BNDT, domicílio eletrônico |
| session_from_driver | `Fix/variaveis.py` | Ponte Selenium → requests.Session |
| GIGS com fase | `Fix/variaveis.py` | `obter_gigs_com_fase` |
| Documentos (conteúdo, chave, peça) | `Fix/variaveis.py` | `obter_texto_documento`, `obter_codigo_validacao_documento` |
| Domicílio eletrônico | `Fix/variaveis.py` | `obter_domicilio_eletronico_parte`, `verificar_domicilio_eletronico_partes` |
| BNDT | `Fix/variaveis.py` | `verificar_bndt`, `processar_com_verificacao_bndt` |
| URL de detalhe | `Fix/variaveis.py` | `url_processo_detalhe` |

### Extração de Dados
| Função | Arquivo | Nota |
|---|---|---|
| Extrair PDF (pdfplumber) | `Fix/extracao.py` | `extrair_pdf` |
| Extrair documento (HTML/PDF) | `Fix/extracao.py` | `extrair_documento`, `extrair_direto` |
| Extrair dados do processo | `Fix/extracao.py` | `extrair_dados_processo` |
| Criar/remover GIGS/comentário/lembrete | `Fix/extracao.py` | `criar_gigs`, `criar_comentario`, `criar_lembrete_posit`, `remover_lembrete_posit` |
| BNDT (operações) | `Fix/extracao.py` | `bndt` — abrir, selecionar operação, gravar |
| Indexar processos em lista | `Fix/extracao.py` | `indexar_processos`, `indexar_e_processar_lista` |
| Destinatários (cache) | `Fix/extracao.py` | `extrair_destinatarios_decisao`, `salvar_destinatarios_cache` |
| Análise Argos | `Fix/extracao.py` | `analise_argos`, `tratar_anexos_argos` |

### Editor CKEditor
| Função | Arquivo | Nota |
|---|---|---|
| Inserir HTML no editor | `Fix/utils.py` | `inserir_html_editor` |
| Inserir texto no editor | `Fix/utils.py` | `inserir_texto_editor` |
| Coletar conteúdo formatado | `Fix/utils.py` | `coletar_conteudo_formatado_documento` |
| Coletar link de ato na timeline | `Fix/utils.py` | `coletar_link_ato_timeline` |
| Clipboard interno | `Fix/utils.py` | `obter_ultimo_conteudo_clipboard`, `salvar_conteudo_clipboard` |
| Substituir marcador por conteúdo | `PEC/anexos/anexos_juntador_helpers.py` | `substituir_marcador_por_conteudo` |

### Progresso & Checkpoint
| Função | Arquivo | Nota |
|---|---|---|
| Progresso unificado (todos os módulos) | `Fix/monitoramento_progresso_unificado.py` | `ProgressoUnificado`, `carregar_progresso_unificado`, `marcar_processo_executado_unificado` |
| Progresso PEC | `PEC/runtime_pec.py` | `carregar_progresso_pec`, `marcar_processo_executado_pec` |
| Progresso P2B | `Prazo/p2b_regras_execucao.py` | `carregar_progresso_p2b`, `marcar_processo_executado_p2b` |
| Progresso Petição | `Peticao/runtime_pet.py` | `carregar_progresso_pet`, `marcar_processo_executado_pet` |

### Logging & Diagnóstico
| Função | Arquivo | Nota |
|---|---|---|
| Logger estruturado | `Fix/diagnostico_runtime.py` | `PJELogger`, `log_start`, `log_item`, `log_sucesso`, `log_erro`, `log_fim` |
| Debug interativo | `Fix/diagnostico_runtime.py` | `DebugInterativo`, `get_debug_interativo`, `on_erro_critico` |
| Medir tempo (decorator) | `Fix/core.py` | `medir_tempo`, ativar com `PJEPLUS_TIME=1` |
| Logger do módulo Fix | `Fix/log.py` | SHIM → `diagnostico_runtime.py` |
| Erro.md (handler de erro) | `x.py` | Configurado em `configurar_logging()` |

### Formatação & Texto
| Função | Arquivo | Nota |
|---|---|---|
| Remover acentos | `Fix/utils.py` | `remover_acentos` |
| Normalizar texto | `Fix/utils.py` | `normalizar_texto` (filtro por categoria — preserva `º`/`ª`) |
| Normalizar p/ match (ascii) | `Fix/core.py` | `_norm` (NFD→ascii descarta `º`/`ª`; canônica das cópias apoio_fluxos/PEC — NÃO trocar por `normalizar_texto`) |
| Executar JS compatível (PW/Selenium) | `Fix/core.py` | `_executar_js` (fallback `page.evaluate`; única cópia desde a F2) |
| Formatar moeda (R$) | `Fix/utils.py` | `formatar_moeda_brasileira` |
| Formatar data (dd/mm/aaaa) | `Fix/utils.py` | `formatar_data_brasileira` |
| Normalizar CPF/CNPJ | `Fix/utils.py` | `normalizar_cpf_cnpj` |

---

## 2. Índice de Palavras-Chave (Keyword → Arquivo)

Busque pela palavra-chave que descreve sua tarefa:

| Palavra-chave | Arquivo(s) exato(s) |
|---|---|
| `abrir_tarefa`, `abrir_tarefa_processo` | `atos/judicial_navegacao.py` |
| `aguardar_renderizacao_nativa` | `Fix/core.py` (real), `Fix/diagnostico_runtime.py` (lazy re-export) |
| `anex_carta`, `anexar`, `anexos` | `PEC/anexos/anexos_wrappers.py`, `PEC/anexos/anexos_juntador_base.py` |
| `aplicar_filtro_100`, `filtro_fase` | `Fix/core.py` |
| `argos`, `processar_argos` | `Mandado/fluxo_argos.py`, `Fix/extracao.py` (`analise_argos`) |
| `assinatura`, `assinar` | `atos/comunicacao_finalizacao.py` (`salvar_minuta_final`) |
| `ato_judicial`, `make_ato_wrapper`, `fluxo_cls` | `atos/judicial_fluxo.py` (IMPLEMENTAÇÃO REAL), `atos/judicial.py` (FACHADA) |
| `ato_bloq`, `ato_pesqliq`, `ato_prev`, `ato_*` | `atos/wrappers_ato.py` (45+ instâncias) |
| `bloqueio`, `bloq`, `sisbajud` | `SISB/core.py`, `atos/wrappers_ato.py` (`ato_bloq`), `Mandado/apoio_fluxos.py` (`lembrete_bloq`) |
| `bndt` | `Fix/extracao.py` (DOM), `Fix/variaveis.py` (API) |
| `buscar_documentos_sequenciais` | `Fix/core.py` |
| `buscar_seletor_robusto` | `Fix/core.py` |
| `carta`, `ecarta`, `carta_execucao` | `PEC/carta_execucao.py`, `PEC/runtime_pec.py` (formatar_dados_ecarta) |
| `ciclo1`, `ciclo2`, `ciclo3`, `loop_prazo` | `Prazo/loop_orquestrador.py`, `Prazo/loop_lote.py`, `Prazo/loop_execucao_final.py` |
| `ckeditor`, `editor`, `inserir_html` | `Fix/utils.py` |
| `click_headless_safe`, `safe_click` | `Fix/browser_suporte.py` (`click_headless_safe`), `Fix/core.py` (`safe_click`) |
| `clipboard` | `Fix/utils.py` (`obter_ultimo_conteudo_clipboard`), `PEC/anexos/anexos_configuracao.py` |
| `com_retry` | `Fix/core.py` |
| `comunicacao_judicial`, `make_comunicacao_wrapper` | `atos/comunicacao.py` (IMPLEMENTAÇÃO REAL) |
| `alterar_meio_expedicao`, `endereco_tipo`, `meios de expedicao` | `atos/comunicacao_finalizacao.py` (`alterar_meio_expedicao`), `atos/comunicacao.py` |
| `conclusao`, `conclusao_ao_magistrado` | `atos/judicial_navegacao.py` (`navegar_para_conclusao`), `atos/judicial_modelos.py` (`escolher_tipo_conclusao`) |
| `cookies`, `sessao` | `Fix/sessao.py` (`salvar_cookies_sessao`, `carregar_cookies_sessao`) |
| `criar_driver` | `Fix/core.py` (`criar_driver_PC`, `criar_driver_VT`, etc.) |
| `destinatarios`, `selecionar_destinatarios` | `atos/comunicacao_destinatarios.py` |
| `domicilio_eletronico` | `Fix/variaveis.py` (`obter_domicilio_eletronico_parte`, `verificar_domicilio_eletronico_partes`) |
| `esperar_elemento`, `wait_for_clickable` | `Fix/core.py` |
| `extrair_documento`, `extrair_pdf` | `Fix/extracao.py` |
| `fechar_abas_extras` | `Fix/browser_suporte.py` (`forcar_fechamento_abas_extras`) |
| `finalizar_driver` | `Fix/core.py` |
| `gigs`, `criar_gigs`, `atividades_gigs` | `Fix/extracao.py` (criação DOM), `Fix/variaveis.py` (consulta API) |
| `headless`, `is_headless_mode` | `Fix/browser_suporte.py` |
| `idpj` | `atos/judicial_helpers.py` |
| `indexar`, `indexar_processos` | `Fix/extracao.py` |
| `juntada`, `juntar`, `wrapper_juntada` | `PEC/anexos/anexos_juntador_base.py` |
| `abrir_interface_anexacao`, `menu anexar`, `hamburguer` | `PEC/anexos/anexos_juntador_helpers.py` (`_abrir_interface_anexacao` — clique no menu hambúrguer → "Anexar Documentos" → troca de aba) |
| `login`, `login_cpf`, `login_manual` | `Fix/sessao.py` |
| `link_ato_validacao`, `link de validacao`, `obter_chave_ultimo_despacho_decisao_sentenca` | `atos/comunicacao_coleta.py::executar_coleta_conteudo` (chama a API e salva no clipboard interno) → `Fix/variaveis.py::obter_chave_ultimo_despacho_decisao_sentenca` (seleciona o Sentença/Decisão/Despacho mais recente via API, filtra edital/concomitância) → `Fix/utils.py::inserir_link_ato`/`inserir_link_ato_validacao` (lê o clipboard e cola no modelo, link + conteúdo condensado junto). ⚠️ NÃO CONFUNDIR com `Andrei/helpers.py::obter_chave_ultimo_despacho_decisao_sentenca` — mesmo nome, porém cópia standalone isolada usada apenas pelo módulo Petição (`Andrei/`), nunca chamada pelo fluxo PEC/comunicação |
| `condensar_conteudo_documento`, `conteudo_formatado`, `transcricao` | `Fix/variaveis.py::condensar_conteudo_documento` (formata texto já lido via API no padrão "Transcrição do(a) X (ID Y): "..."", igual ao botão Copiar do maispje — `maispje/PJe-Atual/gigs-plugin.js::copiarDocumentoProcesso`, linha ~10602) — salvo no clipboard com `tipo_conteudo="conteudo_formatado"`, consumido por `Fix/utils.py::inserir_conteudo_formatado` |
| `mandado`, `mandados_devolvidos` | `Mandado/entrada_api.py` |
| `medir_tempo`, `tempo_execucao` | `Fix/core.py` (decorator `medir_tempo`) |
| `minuta`, `minutar`, `modelo` | `atos/judicial_modelos.py`, `atos/comunicacao_preenchimento.py` |
| `modelo_insercao`, `snackbar` | `atos/comunicacao_preenchimento.py` (`aguardar_ato_confeccionado`) |
| `tipo_expediente`, `escolher_opcao_select_js` | `atos/comunicacao_preenchimento.py` (linhas ~52-84 def, chamada no passo 1 de `executar_preenchimento_minuta`) — versão legado de referência: `LEGADO.md` linhas 1690-1718 (`_escolher_opcao_select_js`) |
| `movimentar`, `mov`, `mov_simples` | `atos/movimentos_fluxo.py` (IMPLEMENTAÇÃO REAL), `atos/movimentos.py` (FACHADA) |
| `mov_arquivar`, `mov_exec`, `mov_aud` | `atos/wrappers_mov.py` |
| `mov_sob`, `sobrestamento` | `atos/movimentos_sobrestamento.py` |
| `mov_fimsob` | `atos/movimentos_fimsob.py` |
| `navegar_para_tarefa` | `atos/movimentos_navegacao.py` |
| `p2b`, `gigs_sem_prazo` | `Prazo/p2b_gateway.py` |
| `inicar_exec`, `decidir_rota_iniciar_exec`, `credito_mock`, `obrigacoespagar` | `Prazo/p2b_gateway.py` (roteamento por API), `Fix/variaveis.py::PjeApiClient.obrigacoes_pagar`, JS `Prazo/scripts/credito_mock.js` |
| `pec_ord`, `pec_sum`, `pec_bloqueio`, `pec_*` | `atos/wrappers_pec.py` (19+ wrappers) |
| `preencher_campo`, `preencher_campos_prazo` | `Fix/core.py` |
| `prescricao`, `prescreve` | `Prazo/p2b_fluxo_prescricao.py` (satélite) |
| `progresso`, `checkpoint`, `ja_executado` | `Fix/monitoramento_progresso_unificado.py` (unificado), ou arquivo runtime_*.py do módulo específico |
| `recovery`, `acesso_negado` | `Fix/utils.py` (`configurar_recovery_driver`, `verificar_e_tratar_acesso_negado_global`) |
| `regras`, `RuleRegistry`, `adapt_action` | `core/rule_registry.py` (contrato), `*/regras*.py` (instâncias por módulo) |
| `resetar_driver` | `x.py` |
| `retirar_sigilo`, `visibilidade_sigilosos` | `Mandado/apoio_fluxos.py`, `Fix/core.py` |
| `run_batch`, `resultado_ok`, `resultado_falha` | `utilitarios_processamento.py` (genérico), `bianca/utils.py` (cópia) |
| `selecionar_opcao` | `Fix/core.py` |
| `sisbajud`, `minuta_bloqueio` | `SISB/core.py` (`processar_ordem_sisbajud` — entry point real de processamento de ordens; `driver_sisbajud()` tenta `criar_driver_sisb_pc` e cai para `criar_driver_sisb_vt` automaticamente — não depende de `driver_config.py`, módulo externo que NÃO existe neste repo), `PEC/anexos/anexos_sisbajud.py`, `SISB/processamento/minutas_campos.py` (preenchimento de campos iniciais: juiz, vara/juízo, ação, CPF, calendário), `SISB/processamento/minutas_salvar.py` (salvar/verificar minuta), `SISB/processamento/series_fluxo.py::_processar_series` (loop principal: navega séries → ordens, throttle + backoff anti-deteccao), `SISB/processamento/ordens_acao.py::_aplicar_acao_por_fluxo` (aplica Transferir/Desbloquear por instituição com saldo) |
| `captcha`, `anti_deteccao`, `rate_limit_sisbajud` | `SISB/Core/utils_web.py` (`detectar_captcha`, `anti_detection_measures`, `smart_wait`, `aplicar_rate_limiting`) — chamado a partir de `SISB/processamento/series_fluxo.py::_processar_series` (proativo antes de cada ordem + reativo no handler de erro) |
| `sob`, `def_sob` | `PEC/regras_execucao.py` |
| `timeline`, `documento_por_id` | `Fix/variaveis.py` (`PjeApiClient`) |
| `triagem`, `run_triagem` | `bianca/triagem_engine.py` (runner), `Triagem/` (cópia legada) |
| `chip`, `def_chip`, `remover etiqueta` | `atos/movimentos_chips.py` |
| `despacho_generico` | `atos/movimentos_despacho.py` |
| `peticao`, `run_pet`, `escaninho` | `Peticao/runtime_pet.py` |
| `FLOW_HANDLERS` | `x.py` L772 — mapa letra → função executora |
| `DriverType`, `PC_HEADLESS`, `VT_HEADLESS` | `x.py` L68 — enum de tipos de driver |
| `criar_e_logar_driver` | `x.py` L159 — login completo com fallback headless via janela visível |
| `_criar_driver_headless_com_login_visivel` | `x.py` — abre janela visível, aguarda URL, salva cookies, inicia headless |
| `_executar_fluxo`, `normalizar_resultado` | `x.py` L233, L222 |
| `executar_bloco_completo`, `_recriar` | `x.py` L308 — bloco completo com recriação de driver após crash |
| `TeeOutput` | `x.py` L80 — captura stdout para arquivo e console |
| `configurar_logging` | `x.py` L682 — logging por sessão + erro.md |
| `_aguardar_login_manual`, `_aguardar_sessao_ativa` | `x.py` L104, L138 |
| `menu_ambiente`, `menu_execucao` | `x.py` L583, L617 — menus interativos |
| `PJEPLUS_DRIVER`, `PJEPLUS_FLUXO` | env vars em `x.py::selecionar_ambiente_e_fluxo` — modo não-interativo |
| `run_dom_api` | `bianca/dom_engine.py` — entry point real de DOM (não `run_dom`) |
| `pjeplay.iniciar`, `pjeplay.nativo.aplicar` | `play/pjeplay/__init__.py` L53, `play/pjeplay/nativo.py` |
| `quadro-avisos/visualizar`, `meu-painel` | `Fix/utils.py::login_manual` — URLs válidas de pós-login |
| `atualizacao_rapida`, `atualização rápida`, `PJe-Calc`, `liquidar atualização`, `botao_atualizacaoRapida` | `Fix/atualizacao_rapida.py` (`executar_atualizacao_rapida`) + `Fix/atualizacao_rapida.js` (motor DOM); fluxo K em `x.py`; atalho `py pw.py --atualizacao-rapida <CNJ>`; teste isolado `py f.py ar` (só busca) / `--executar`; doc `docs/atualizacao_rapida.md` |
| `calculo_antigo`, `cálculo antigo`, `atualizar_calculo_se_antigo`, `teimosinha cálculo atualizado` | `SISB/core.py::_atualizar_calculo_antigo` (chamado no ponto de detecção >90 dias das minutas) → `Fix/atualizacao_rapida.py::atualizar_calculo_se_antigo` (atualiza, repuxa `divida` via API e muta `dados_processo` p/ `_configurar_valor`) |
| `Execution context was destroyed`, `contexto destruído`, `campos iniciais`, `minuta/cadastrar` | `SISB/core.py::_abrir_cadastro_minuta` + `_aguardar_cadastro_renderizado` (não renavega se já pronto; só libera com a tela renderizada) e `SISB/processamento/minutas_campos.py::_executar_campos_resiliente` (retry 1x) |
| `Nenhum método funcionou`, `SUBST_MARCADOR`, `xteim` | `atos/anexos/anexos_juntador_helpers.py::substituir_marcador_por_conteudo` (espera o editor utilizável + 1 retentativa) |
| `espelho de fase`, `retomada`, `assentar aba`, `somente_busca` | `Fix/atualizacao_rapida.py::_assentar_aba`/`_espelho_fase` + `Fix/atualizacao_rapida.js` (`marcar` em `sessionStorage`) — sobrevivência à navegação do PJe-Calc |

---

## 3. Cadeias de Chamada por Fluxo de Negócio

### Fluxo A/B — Mandado
```
x.py: executar_mandado()
  → Mandado/entrada_api.py: processar_mandados_devolvidos_api(driver)
    → run_batch() [utilitarios_processamento.py]
      → open_item: url_processo_detalhe (API)
      → execute_item: _selecionar_doc_via_timeline() [DOM]
        ├─ Se ARGOS: Mandado/fluxo_argos.py: processar_argos(driver)
        │   ├─ ETAPA 0: fechar_intimacao()
        │   ├─ ETAPA 1: buscar_documentos_sequenciais [Fix/core.py]
        │   ├─ ETAPA 1.5: Mandado/apoio_fluxos.py: retirar_sigilo_fluxo_argos()
        │   ├─ ETAPA 2: anexos infojud
        │   ├─ ETAPA 3: processar_sisbajud() [SISB/core.py]
        │   ├─ ETAPA 4: Mandado/regras.py: aplicar_regras_argos()
        │   └─ ETAPA 5: destinatários + atos
        └─ Se OUTROS: Mandado/apoio_fluxos.py: fluxo_mandados_outros()
            → ato_judicial, ato_meios, ato_pesquisas, etc. [atos/wrappers_ato.py]
```

### Fluxo C/D — Prazo (7 etapas) + P2B
```
x.py: executar_prazo()
  ├─ Prazo/loop_orquestrador.py: loop_prazo(driver)
  │   ├─ ciclo0(driver) → _executar_painel_livres_xs1() [Painel 14 — Prazos vencidos]
  │   │   ├─ 1. _navegar_para_painel(painel/global/14) [barreira URL + spinner + linhas/vazio]
  │   │   ├─ 2. _aplicar_filtro_fases_com_barreira(['liquidação', 'execução']) [barreira reload]
  │   │   ├─ 3. _aplicar_filtro_100_com_barreira() [barreira dropdown 100 + reload]
  │   │   └─ 4. SCRIPT_SELECAO_LIVRES + _criar_atividade_xs1_com_barreira('-1', 'xs1') página a página
  │   └─ ciclo3(driver) → _executar_painel_livres_xs1() [Painel 6 — Cumprimento de providências]
  │       ├─ 5. _navegar_para_painel(painel/global/6) [barreira URL + spinner + linhas/vazio]
  │       ├─ 6. _aplicar_filtro_100_com_barreira() [barreira dropdown 100 + reload]
  │       └─ 7. SCRIPT_SELECAO_LIVRES + _criar_atividade_xs1_com_barreira('-1', 'xs1') página a página
  │   (Prazo/loop_lote.py e Prazo/loop_execucao_final.py são re-exports finos de compatibilidade)
  └─ x.py: executar_p2b()
      └─ Prazo/p2b_gateway.py: processar_gigs_sem_prazo_p2b(driver)
          ├─ testar_gigs_sem_prazo() [API: GIGS API]
          ├─ Prazo/p2b_documentos.py: _encontrar_documento_relevante() [DOM: timeline]
          ├─ Prazo/p2b_gateway.py: extrair_documento_relevante() [API: /timeline → /conteudo → pdfplumber]
          ├─ Prazo/p2b_gateway.py: inicar_exec() [roteia por API — decidir_rota_iniciar_exec():
          │     fase executção→ato_pesquisas | liquidação sem movimento 50047→ato_pesqliq |
          │     liquidação homologada: obrigacoes_pagar() → ato_pesquisas, ou GIGS "registrar obrigação" +
          │     registrar_credito_mock_0_01() (JS Prazo/scripts/credito_mock.js) → ato_pesquisas]
          └─ Prazo/p2b_documentos.py: _processar_regras_gerais (varredura sequencial regex → ação, ver _definir_regras_processamento)
```

### Fluxo E — PEC
```
x.py: executar_pec()
  → PEC/runtime_pec.py: PECOrquestrador.executar()
    ├─ PECAPIClient.fetch_atividades_vencidas() [API: GIGS API]
    ├─ PEC/regras_execucao.py: determinar_regra(observacao) → RuleRegistry.match()
    │   └─ Buckets: carta, comunicacoes, sobrestamento, sob, outros, sisbajud
    └─ run_batch() por processo:
        ├─ Se "carta": PEC/carta_execucao.py: carta(driver)
        │   → coletar_intimacoes() (se fase=conhecimento via API, busca Intimação e Notificação) → coletar_tabela_ecarta() → formatar_dados_ecarta()
        │   → PEC/anexos/anexos_wrappers.py: anex_carta()
        │   → PEC/anexos/anexos_juntador_base.py: wrapper_juntada_geral()
        ├─ Se "comunicacoes": atos/comunicacao.py: comunicacao_judicial()
        │   → atos/comunicacao_coleta.py → atos/comunicacao_navigation.py
        │   → atos/comunicacao_preenchimento.py → atos/comunicacao_destinatarios.py
        │   → atos/comunicacao_finalizacao.py
        ├─ Se "sobrestamento" ou "sob": PEC/regras_execucao.py: def_sob()
        └─ Se "sisbajud": PEC/anexos/anexos_sisbajud.py: executar_juntada_pje()
```

### Fluxo F — Triagem
```
x.py: executar_triagem()
  → bianca/triagem_engine.py: run_triagem(driver)
    → bianca/triagem/api.py: buscar_lista_triagem() [API]
    → bianca/triagem/runner.py: run_triagem()
    → Triagem/regras.py: determinar_acao_pos_triagem() → RuleRegistry
    → Triagem/analise_execucao.py: acao_bucket_* [DOM]
```

### Fluxo G — Petição
```
x.py: executar_pet()
  → Peticao/runtime_pet.py: run_pet(driver)
    → PETOrquestrador + PeticaoAPIClient
    → Peticao/regras_execucao.py: classificar(), resolver_acao()
    → Peticao/helpers/helpers.py: apagar(), checar_habilitacao(), agravo_peticao()
```

### Fluxo H — DOM
```
x.py: executar_dom()
  → bianca/dom_engine.py: run_dom(driver)
    → has_dom_eletronico_reminder(), checar_empresas(), is_processo_100_digital()
    → navigate_to_activities_and_filter() → callback_bucket2()
    → processar_processo_dom()
```

---

## 4. Topologia do Projeto

### Core (Infraestrutura compartilhada)

| Diretório | Papel | Arquivos REAIS (não shims) |
|---|---|---|
| `Fix/` | Motor utilitário | `core.py`, `browser_suporte.py`, `utils.py`, `extracao.py`, `variaveis.py`, `diagnostico_runtime.py`, `monitoramento_progresso_unificado.py`, `facade_publica.py`, `tipos.py` |
| `core/` | Contratos compartilhados | `rule_registry.py` (RuleRegistry, adapt_action), `resultado_execucao.py` (ResultadoExecucao) |
| `atos/` | Wrappers de ações judiciais | Ver seção 6 para catálogo completo |
| `utilitarios_processamento.py` | Flow Engine genérico | `run_batch()`, `resultado_ok()`, `resultado_falha()` |

### ⚠️ SHIMS em Fix/ — NUNCA EDITAR

Estes arquivos têm ≤30 linhas e apenas re-exportam de `facade_publica.py` ou `browser_suporte.py`. **Modificações devem ir nos arquivos reais, não aqui:**

| Shim | Redireciona para |
|---|---|
| `Fix/abas.py` | `Fix/browser_suporte.py` |
| `Fix/headless_helpers.py` | `Fix/browser_suporte.py` |
| `Fix/otimizacao_wrapper.py` | `Fix/browser_suporte.py` |
| `Fix/element_wait.py` | `Fix/facade_publica.py` → `Fix/core.py` |
| `Fix/smart_finder.py` | `Fix/facade_publica.py` |
| `Fix/documents.py` | `Fix/facade_publica.py` → `Fix/core.py` / `Fix/extracao.py` |
| `Fix/navigation.py` | `Fix/facade_publica.py` → `Fix/core.py` |
| `Fix/gigs.py` | `Fix/facade_publica.py` → `Fix/extracao.py` |
| `Fix/selectors_pje.py` | `Fix/facade_publica.py` → `Fix/core.py` |
| `Fix/variaveis_client.py` | `Fix/variaveis.py` |
| `Fix/variaveis_helpers.py` | `Fix/variaveis.py` |
| `Fix/variaveis_resolvers.py` | `Fix/variaveis.py` |
| `Fix/movimento_helpers.py` | `Fix/facade_publica.py` |
| `Fix/errors.py`, `Fix/exceptions.py` | `Fix/facade_publica.py` |
| `Fix/log.py` | `Fix/diagnostico_runtime.py` |
| `Fix/debug_interativo.py` | `Fix/diagnostico_runtime.py` |
| `Fix/utils_observer.py` | `Fix/diagnostico_runtime.py` → `Fix/core.py` |
| `Fix/utils_tempo.py` | `Fix/diagnostico_runtime.py` → `Fix/core.py` |
| `Fix/progresso_unificado.py` | `Fix/monitoramento_progresso_unificado.py` |
| `Fix/selenium_base/*` (5 arquivos) | `Fix/core.py` / `Fix/browser_suporte.py` |
| `Fix/drivers/*` (2 arquivos) | `Fix/core.py` |
| `Fix/progress/*` (2 arquivos) | `Fix/monitoramento_progresso_unificado.py` |
| `Fix/scripts/__init__.py` | `Fix/facade_publica.py` |

### ⚠️ Arquivos LEGADO — NUNCA EDITAR (apenas referência)

| Arquivo/Diretório | Nota |
|---|---|
| `leg/` (todo o diretório) | Snapshots pré-xcode. Referência de comportamento original. |
| `Mandado/core.py` | Versão antiga, fora do caminho do x.py atual |
| `Mandado/processamento.py` | Comentado como "LEGADO — fora do caminho de execução" |
| `Prazo/p2b_fluxo_prescricao.py` | Satélite legado, fora do caminho principal |
| `PEC/prescricao.py` | Placeholder ("pendente") |
| `_archive/` | Código removido organizado por data |

### ⚠️ Diretórios duplicados — USAR A VERSÃO CORRETA

| Diretório | Status | Usar em vez disso |
|---|---|---|
| `bianca/` | CÓPIA ATIVA (pré-xcode mantida separada) | Usar `bianca/` para Triagem e DOM — é a versão chamada por `x.py` |
| `Triagem/` | CÓPIA LEGADA | `bianca/triagem_engine.py` é o entry point real |
| `api/` (raiz) | RE-EXPORT FINO de `Fix/variaveis.py` (unificado na Fase A.2) | `Fix/variaveis.py` é a fonte única canônica (`PjeApiClient`, `request_gateway`, `gateway_get/post/patch`, `buscar_todas_paginas`, helpers e resolvers); `api/variaveis_*.py` re-exportam para compatibilidade |
| Motor geral de fluxos em lote | `Fix/motor_fluxo.py` | `FluxoSpec`, `executar_fluxo_lote`, `abrir_detalhe_processo`, `eh_erro_critico_driver`, `extrair_id_numero` (usado por P2B, PEC e Mandado) |
| Calendário de dias úteis TRT2 | `Fix/calendario.py` | `carregar_calendario_dias_uteis`, `eh_dia_util`, `proximo_dia_util`, `somar_dias_uteis`, `dia_util_anterior` (usado por PEC, SISB e `x.py`) |
| `api/` (em `leg/api/`) | Snapshot legado | Referência apenas |

---

## 5. Módulos de Negócio (Entry Points)

| Módulo | Entry point real (chamado por x.py) | Orquestrador interno | Regras |
|---|---|---|---|
| **Mandado** | `Mandado/entrada_api.py::processar_mandados_devolvidos_api` | `Mandado/fluxo_argos.py::processar_argos` | `Mandado/regras.py::aplicar_regras_argos` |
| **Prazo** | `Prazo/loop_orquestrador.py::loop_prazo` | `Prazo/loop_lote.py`, `Prazo/loop_execucao_final.py` | N/A (regras embutidas nos loops) |
| **P2B** | `Prazo/p2b_gateway.py::processar_gigs_sem_prazo_p2b` | `Prazo/p2b_gateway.py` | `Prazo/p2b_documentos.py::_processar_regras_gerais` (lista em `p2b_regras_execucao.py::_definir_regras_processamento`) |
| **PEC** | `PEC/runtime_pec.py::executar_fluxo_novo_simplificado` | `PEC/runtime_pec.py::PECOrquestrador` | `PEC/regras_execucao.py::determinar_regra` |
| **Triagem** | `bianca/triagem_engine.py::run_triagem` | `bianca/triagem/runner.py` | `Triagem/regras.py::determinar_acao_pos_triagem` |
| **Petição** | `Peticao/runtime_pet.py::run_pet` | `Peticao/runtime_pet.py::PETOrquestrador` | `Peticao/regras_execucao.py::classificar` |
| **SISBAJUD** | `SISB/core.py::iniciar_sisbajud` | `SISB/batch.py::processar_lote_sisbajud` | N/A |

---

## 6. Catálogo de Arquivos — atos/ (31 arquivos)

### IMPLEMENTAÇÕES REAIS (editar aqui)

**Ato Judicial:**
| Arquivo | Papel |
|---|---|
| `atos/judicial_fluxo.py` | Motor principal: `fluxo_cls`, `ato_judicial`, `make_ato_wrapper` |
| `atos/judicial_api.py` | Navegação CLS e transições via API REST (sem DOM): `navegar_cls_api`, `transitar_tarefa_api`, `CONCLUSAO_API`, `MAPA_BOTOES_ANALISE` |
| `atos/judicial_navegacao.py` | Navegação: `abrir_tarefa_processo`, `navegar_para_conclusao`, `preparar_campo_minutar` |
| `atos/judicial_modelos.py` | Modelos: `escolher_tipo_conclusao`, `aguardar_transicao_minutar`, `verificar_estado_atual` |
| `atos/judicial_utils.py` | Preenchimento: `preencher_prazos_destinatarios`, `verificar_bloqueio_recente` |
| `atos/judicial_helpers.py` | Helpers: `ato_pesquisas`, `idpj`, `verificar_bloqueio_recente` |

**Comunicação Judicial:**
| Arquivo | Papel |
|---|---|
| `atos/comunicacao.py` | Orquestrador: `comunicacao_judicial`, `make_comunicacao_wrapper` |
| `atos/comunicacao_coleta.py` | Coleta pré-fluxo: `executar_coleta_conteudo` |
| `atos/comunicacao_navigation.py` | Navegação: `abrir_minutas` |
| `atos/comunicacao_preenchimento.py` | Preenchimento: `executar_preenchimento_minuta`, `aguardar_ato_confeccionado` |
| `atos/comunicacao_destinatarios.py` | Destinatários: `selecionar_destinatarios`, `selecionar_destinatario_por_documento` |
| `atos/comunicacao_finalizacao.py` | Finalização: `alterar_meio_expedicao`, `salvar_minuta_final` |

**Movimentação Processual:**
| Arquivo | Papel |
|---|---|
| `atos/movimentos_fluxo.py` | Motor: `mov`, `mov_simples`, `movimentar_inteligente`, `abrir_tarefa_por_api` (via primária REST `transitar_tarefa_api` + fallback DOM) |
| `atos/movimentos_navegacao.py` | Máquina de estados: `navegar_para_tarefa` (via primária REST `transitar_tarefa_api` + matriz de transição DOM) |
| `atos/movimentos_sobrestamento.py` | Sobrestamento: `mov_sob` |
| `atos/movimentos_fimsob.py` | Fim de sobrestamento: `mov_fimsob` |
| `atos/movimentos_despacho.py` | Despacho genérico: `despacho_generico` |
| `atos/movimentos_chips.py` | Chips/etiquetas: `def_chip` |

**Infra/Utilitários:**
| Arquivo | Papel |
|---|---|
| `atos/core.py` | Engine Selenium: verificação de carregamento, spinner, abas |

### WRAPPERS (instâncias factory-created)

| Arquivo | Conteúdo |
|---|---|
| `atos/wrappers_ato.py` | 45+ atos: `ato_bloq`, `ato_pesqliq`, `ato_prev`, `ato_ccs`, `ato_censec`, `ato_serp`, `ato_conv`, `ato_prevjud`, `ato_ceju`, `ato_meios`, `ato_instc`, `ato_laudo`, `ato_presc`, `ato_sobrestamento`, etc. |
| `atos/wrappers_pec.py` | 19+ wrappers PEC: `pec_ord`, `pec_sum`, `pec_bloqueio`, `pec_decisao`, `pec_idpj`, `pec_sigilo`, `pec_cpgeral`, `pec_mddgeral`, `pec_mddaud`, etc. |
| `atos/wrappers_mov.py` | 4 movimentos: `mov_arquivar`, `mov_exec`, `mov_aud`, `mov_prazo` |
| `atos/wrappers_utils.py` | Utilitários transversais: `visibilidade_sigilosos`, `esperar_insercao_modelo`, `preparar_campo_filtro_modelo` |

### FACHADAS (thin shims, não editar)

| Arquivo | Redireciona para |
|---|---|
| `atos/judicial.py` | `atos/judicial_fluxo.py` + `atos/judicial_helpers.py` |
| `atos/movimentos.py` | `atos/movimentos_*.py` |
| `atos/regras.py` | Registry de descoberta (importa todos os wrappers) |
| `atos/anexos/core.py` | Reexporta de `PEC/anexos/` |
| `atos/anexos/anexos_wrappers.py` | Reexporta de `PEC/anexos/anexos_wrappers.py` |

---

## 7. API de Interação Obrigatória (Fix) — Referência Rápida

Proibido usar `WebDriverWait`, `ActionChains`, `time.sleep` ou `element.click()` direto nos módulos de negócio.

### Clique
| Situação | Função | Import |
|---|---|---|
| Caso geral (headless-safe) | `click_headless_safe(driver, seletor)` | `from Fix.browser_suporte import click_headless_safe` |
| Elemento já encontrado | `safe_click_no_scroll(driver, elemento)` | `from Fix.core import safe_click_no_scroll` |

### Espera
| Situação | Função | Import |
|---|---|---|
| Esperar presença | `esperar_elemento(driver, seletor)` | `from Fix.core import esperar_elemento` |
| Aguardar renderização Angular | `aguardar_renderizacao_nativa(driver, seletor, modo='aparecer')` | `from Fix.core import aguardar_renderizacao_nativa` |

### Regras de Combinação
1. **Para clicar:** `click_headless_safe` com seletor — não buscar separado
2. **Para ler texto/atributo:** `esperar_elemento` → ler do elemento retornado
3. **Para checar estado:** `esperar_elemento` → `.get_attribute()`
4. **Para aguardar tabela/lista:** `aguardar_renderizacao_nativa` antes de `find_elements`
5. **Nunca:** `WebDriverWait(driver, N).until(EC...)` em módulos de negócio

---

## 8. Diretrizes de Código

### A. Busca de Elementos — SmartFinder + Cache
- Proibido `try css1, try css2, try xpath...` em módulos de negócio
- Usar `SmartFinder` com consulta a cache de seletores

### B. Waits — Fim do Polling
- Proibido `time.sleep()` e `WebDriverWait` em loops
- Usar `aguardar_renderizacao_nativa` (MutationObserver nativo)

### C. Sanitização de Logs
- Log principal: apenas mudanças de estado, sucessos, falhas críticas
- Sem "tentativa 1", "buscando...", "scroll realizado"

### D. Padrões Obrigatórios
| ID | Regra |
|---|---|
| P1 | Sem wrappers de uma linha em `Fix/core.py` — apenas re-exportações |
| P2 | Max 3 níveis de indentação; auxiliares `_privadas` imediatamente acima |
| P3 | Infra usa exceção tipada; nunca `return False` silencioso |
| P4 | Sem `time.sleep()` — usar `aguardar_renderizacao_nativa` |
| P5 | JS longo → arquivo `.js`; carregar via `carregar_js()` |
| P6 | Retornos complexos → `@dataclass` |
| P7 | Driver via context manager em orquestradores novos |
| P8 | Imports sempre no topo do módulo |
| P9 | **Funções de interação Selenium (`safe_click_no_scroll`, `wait_for_clickable`, `aguardar_e_clicar`, `safe_click`, `esperar_elemento`, `esperar_url_conter`, `preencher_multiplos_campos`) devem ser importadas direto de `Fix.core`, NUNCA de `Fix.selenium_base`.** `Fix.selenium_base.__init__.py` faz `from ..core import (...)` no momento do import — uma cópia congelada. Quando `pjeplay.nativo.aplicar()` roda depois e troca essas funções em `Fix.core` via `setattr` pelas versões nativas Playwright (`ctx.wait_for_selector`, actionability engine real), a cópia em `Fix.selenium_base` permanece com a implementação Selenium antiga (ex: `dispatchEvent`). Isso gera falsos negativos (`wait_for_clickable` retorna `None` com elemento visível), cliques que não disparam handlers Angular e timeouts em modo headless PW. **Arquivos já corrigidos por este padrão:** `atos/judicial_utils.py`, `atos/judicial_fluxo.py`. Se encontrar `from Fix.selenium_base import safe_click_no_scroll, wait_for_clickable, ...` em qualquer módulo de negócio, troque para `from Fix.core import ...`. |

### E. Regra de arquitetura: Playwright é a única via

Todo código que roda em `py pw.py` fala o vocabulário nativo do projeto
(`Fix/espera.py`, `Play/pjeplay/nativo.py`) ou `Page`/`Locator`.

É proibido introduzir em arquivos do projeto:
`import selenium`, `driver.find_element`, `driver.find_elements`,
`driver.execute_script`, `driver.send_keys`, `driver.window_handles`,
`WebDriverWait`, `expected_conditions`, tipagem `WebDriver`, `time.sleep`.

Espera é sempre condição observável (`espera.ate_*`), nunca pausa cega.
JS só existe dentro de helper nomeado — nunca solto no fluxo de negócio.
A camada `Play/pjeplay/compat.py` existe apenas para módulos legados ainda não
migrados; ela não é justificativa para código novo no estilo Selenium.
Arquivo listado como migrado em `tools/pw_baseline.json` não pode regredir.

---

## 9. Referência Legada (`leg/`)

O diretório `leg/` contém as implementações pré-xcode. Usar **apenas como referência** de comportamento original, regras de negócio e seletores base. **Não modificar.**

Para consultar qualquer arquivo no estado anterior ao xcode:
```bash
git show 2ab0fca:<caminho/do/arquivo.py>
```

---

## 10. Extensões Firefox (referência JS)

| Diretório | Descrição |
|---|---|
| `AVJT/` | Extensão principal: painéis, GIGS, cálculos, captcha, correios |
| `maispje/` | Extensão complementar: interface PJe avançada — referência de seletores/endpoints já validados (ex. `maispje/PJe-Atual/gigs-plugin.js::acao2`, `maispje/comum/mini-selenium.js::simularDigitacaoDeTexto`) |

---

## 11. Ferramentas e Suporte

| Diretório/Arquivo | Descrição |
|---|---|
| `pw.py` | **Executor principal** — ponto de entrada real do PJePlus (ver Seção 0.5) |
| `limp.py` | **Limpeza** — remove cache Python, temporários da raiz, logs de execução e progresso antigos (`py limp.py [--dias N] [--dry-run] [--sem-progresso]`) |
| `x.py` | Orquestrador de fluxos de negócio — chamado por `pw.py` |
| `scripts/` | Scripts auxiliares JS/Python (ver Seção 0.5 para catálogo completo) |
| `play/pjeplay/` | Backend Playwright — superfície WebDriver nativa. Entrada: `py pw.py` |
| `Agente/` | Extensão VSCode para PJePlus (TypeScript) |
| `AHK/` | Scripts AutoHotKey (UX Windows) |
| `tools/` | Ferramentas de diagnóstico — `tools/pje_probe.user.js` grava seletores/endpoints durante navegação |
| `xcode/` | Plano de simplificação (9 docs + README) |
| `_archive/` | Código removido/legado organizado por data |
| `ref/` | Referência externa e manifests de arquitetura (não editar) |
| `cache/tessdata/` | Dados Tesseract OCR |
| `logs_execucao/` | Logs de execução |
| `cookies_sessoes/` | Cookies de sessão persistentes |

---

**INSTRUÇÃO FINAL PARA IA:** Este índice é o filtro de escopo primário. Use a Árvore de Decisão (Seção 0) para mapear qualquer tarefa a arquivos exatos. Use o Índice de Palavras-Chave (Seção 2) para localizar funções sem grep. Se nada cobrir o termo buscado, o grep é permitido — mas atualize este índice em seguida. Nunca edite arquivos marcados como SHIM ou LEGADO.
