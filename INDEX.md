# PJePlus — INDEX (Mapa Rápido para Novas Sessões)

> Guia condensado para iniciar rapidamente em outro PC ou nova sessão de desenvolvimento/IA.
> Para o índice técnico exaustivo (cadeias de chamada, catálogo completo de `atos/`, palavras-chave e diretrizes P1–P9), consulte **[idx.md](idx.md)** e **[.agents/rules/idx-core.md](.agents/rules/idx-core.md)**.

---

## 1. Checklist de início em novo PC / nova sessão

1. Confirmar branch: `git branch --show-current` → deve ser **`main`**.
2. Confirmar venv + Playwright: `.\.venv\Scripts\python.exe -c "import playwright; print('OK')"`.
3. Confirmar credenciais no Windows Credential Manager (importar com `py tools/cofre_credenciais.py importar <arquivo.enc>` se for PC novo).
4. Smoke check rápido (sem abrir navegador):
   - `py pw.py --list-fluxos`
   - `py tools/check_pw.py`
5. Para testes no PJe real em headless: `py tools/cdp_lab.py status` (ou `py tools/cdp_lab.py abrir --headless`).

---

## 2. Mapa de Diretórios (Grafo Vivo do `pw.py`)

| Pasta / Arquivo | Papel |
|---|---|
| `pw.py` | **Entrypoint oficial** — CLI (`run`, `--list-fluxos`, `--atualizacao-rapida`, `--trace`, `--seletores`, `--no-probe`), bootstrap Playwright e medição |
| `x.py` | Orquestrador de sessão — `DriverType` (`PC_HEADLESS`, `PC_VISIBLE`, `VT_*`), menu/env, `FLOW_HANDLERS`, recuperação de driver e logging |
| `PJePlus-pw.bat` | Launcher Windows para rodar `pw.py` em loop (`/auto`) usando `.venv` |
| `limp.py` | Limpeza de logs, temporários, caches e progresso antigo |
| `Play/pjeplay/` | **Motor Playwright nativo** (`iniciar()`, `nativo.py`, `medicao.py`, `probe_api.py`, `monitor_seletores.py`) |
| `core/` | Contexto unificado de execução (`core/context.py` — `ExecutionContext`) |
| `pje_api/` | **Sessão HTTP pura** (`session.py` — reuso de `cookies_sessoes/`, BiDi `:9222` e renovação headless) |
| `fluxos/` | Registro declarativo de fluxos (`fluxos/registry.py`) e entrypoints API-first (`fluxos/prazo`, `fluxos/peticao`) |
| `Fix/` | Infraestrutura compartilhada: driver factory (`core.py`), sessão/login/cookies (`sessao.py`), esperas observáveis (`espera.py`), cliente REST (`variaveis.py`), catálogo de seletores (`seletores_catalogo.py`), motor geral de lotes (`motor_fluxo.py`), extração PDF/DOM (`extracao.py`), progresso (`monitoramento_progresso_unificado.py`), calendário (`calendario.py`) |
| `atos/` | Motor de atos judiciais (`judicial_fluxo.py`), comunicações PEC (`comunicacao*.py`), movimentos (`movimentos_fluxo.py`) e wrappers prontos (`wrappers_ato.py`, `wrappers_pec.py`, `wrappers_mov.py`) |
| `browser_quarantine/` | Operações que ainda exigem DOM/navegador isoladas do núcleo API-first |
| `Mandado/` | Fluxo Mandados devolvidos (`entrada_api.py`, `fluxo_argos.py`, `regras.py`) |
| `Prazo/` | Fluxos Prazo (`loop_orquestrador.py`) e P2B (`p2b_gateway.py`, `p2b_regras_execucao.py`) |
| `PEC/` | Fluxo PEC (`orquestrador.py`, `runtime_pec.py`, `regras_execucao.py`, `anexos/`) |
| `Peticao/` | Fluxo Petição (`runtime_pet.py`) |
| `bianca/` | Fluxos Triagem (`triagem_engine.py`) e Domicílio Eletrônico (`dom_engine.py`) |
| `SISB/` | Integração SISBAJUD (`core.py`, `processamento/`) |
| `tools/` | Ferramentas de validação, credenciais, diagnóstico e driver headless BiDi |
| `tests/` | Suíte de testes `pytest` |
| `RoboPJE/` | **Repositório Git independente** dos userscripts Tampermonkey em TypeScript → ver **[RoboPJE/INDEX.md](RoboPJE/INDEX.md)** |

> **Não editar / legado:** `Triagem/` (duplicado de `bianca/`), `Fix/selenium_base.py` (congelado), shims listados em `idx.md` §4 e pastas de rascunho/backup.

---

## 3. Mapa de Fluxos (`pw.py run <slug>`)

| Chave | Slug | Modo | Entrypoint principal |
|---|---|---|---|
| `A` | `bloco` | `api_lazy_dom` | `x.py` (`FLOW_HANDLERS["A"]`) |
| `B` | `mandado` | `api_lazy_dom` | `Mandado/entrada_api.py` → `processar_mandados_devolvidos_api` |
| `C` | `prazo` | `api_only` | `fluxos/prazo` / `Prazo/loop_orquestrador.py` → `loop_prazo` |
| `D` | `p2b` | `api_lazy_dom` | `Prazo/p2b_gateway.py` → `processar_gigs_sem_prazo_p2b` |
| `E` | `pec` | `api_lazy_dom` | `PEC/orquestrador.py` → `executar_fluxo_novo_simplificado` |
| `F` | `triagem` | `api_lazy_dom` | `bianca/triagem_engine.py` → `run_triagem` |
| `G` | `peticao` | `api_lazy_dom` | `Peticao/runtime_pet.py` → `run_pet` |
| `P` | `peticao-dry` | `api_only` | `fluxos/peticao/buscador_padroes.py` → `executar_busca_padroes` |
| `H` | `domicilio` | `api_lazy_dom` | `bianca/dom_engine.py` → `run_dom_api` |
| `I` | `citacao` | `api_lazy_dom` | `x.py` (`FLOW_HANDLERS["I"]`) |
| `J` | `chipadv` | `api_lazy_dom` | `x.py` (`FLOW_HANDLERS["J"]`) |
| `K` | `atualizacao-rapida` | `dom` | `x.py` (`FLOW_HANDLERS["K"]`) / `--atualizacao-rapida` |

---

## 4. Ferramentas em `tools/`

| Script | Uso principal |
|---|---|
| `tools/cofre_credenciais.py` | Exportar/importar credenciais do Windows Credential Manager em AES-256-GCM (migração entre PCs) |
| `tools/cdp_lab.py` | Controlar Firefox headless + `+PJe` + Tampermonkey via WebDriver BiDi (`:9222`) para inspeção DOM/testes reais |
| `tools/check_pw.py` | Guardrail anti-Selenium e ratchet de arquivos migrados (`tools/pw_baseline.json`) |
| `tools/check_imports.py` | Verifica integridade de imports do grafo vivo |
| `tools/check_headless_layer.py` | Valida camada headless |
| `tools/check_dependencies.py` | Audita dependências Python |
| `tools/otp_bridge.py` | Bridge local de OTP/PDF (`127.0.0.1:8765`, opcional para o RoboPJE) |
| `tools/shim_audit.py` | Auditoria de shims em `Fix/` |
| `tools/scan_live_modules.py` | Mapeia módulos ativos a partir de `pw.py` |

---

## 5. Links Rápidos de Documentação

- **[README.md](README.md)** — Setup em PC novo, credenciais e uso headless do `pw.py`
- **[idx.md](idx.md)** — Índice técnico completo (cadeias de chamada, API obrigatória, catálogo de `atos/`)
- **[.agents/rules/idx-core.md](.agents/rules/idx-core.md)** — Quick Reference Card e Árvore de Decisão
- **[AGENTS.md](AGENTS.md)** — Regras de fluxo de trabalho, verificação e publicação (`Script/` e `RoboPJE/`)
- **[RoboPJE/README.md](RoboPJE/README.md)** — Setup e comandos do userscript TypeScript
- **[RoboPJE/INDEX.md](RoboPJE/INDEX.md)** — Mapa completo de módulos, APIs e docs do `RoboPJE`
