---
name: pje-mem
description: >-
  Memoria persistente local do PJePlus (estilo claude-mem) com SQLite FTS5 e
  Progressive Disclosure para retomar trabalho nos trilhos api-pw, probe-cdp e
  pjeactions. Use quando precisar consultar historico de sessoes, descobertas
  de endpoints/probes do cdp_lab, decisoes recentes ou salvar checkpoints.
---

# PJePlus Memory (`tools/pje_mem/`)

Sistema local de memoria persistente em `.agents/mem/pjeplus.db` (SQLite + FTS5), alimentado automaticamente pelos hooks de `.agents/hooks.json` (`SessionStart`, `PostToolUse`, `Stop`).

## Trilhos de memoria
- `api-pw`: camada REST/API dos fluxos de `pw.py` (`Fix/variaveis.py`, `api/`, `Mandado/`, `Prazo/`, `PEC/`, `bianca/`, `Peticao/`).
- `probe-cdp`: probes reais via `tools/cdp_lab.py` (Firefox BiDi `:9222`), `tools/probe*.py` e logs de runtime.
- `pjeactions`: evolucao de `Script/pjeactions*`, `Script/autoactions/`, versoes e SHAs pinados.
- `geral`: demais mudancas.

## Fluxo de consulta (Progressive Disclosure — 3 camadas)
Nunca despeje o historico inteiro no contexto. Siga sempre:

1. **Indice (barato):**
   ```powershell
   py tools/pje_mem/cli.py search "termo" --track api-pw --limit 10
   ```
2. **Timeline (contexto ao redor de um ID relevante):**
   ```powershell
   py tools/pje_mem/cli.py timeline 42 --window 3
   ```
3. **Detalhe completo (somente dos IDs escolhidos):**
   ```powershell
   py tools/pje_mem/cli.py get 42 43
   ```

## Registrar descobertas de alto valor
- **Nota / decisao:**
  ```powershell
  py tools/pje_mem/cli.py save --track pjeactions --title "PEC template 204" --body "Retry quando 204..." --files Script/autoactions/autoactions.js
  ```
- **Endpoint validado no probe / cdp_lab:**
  ```powershell
  py tools/pje_mem/cli.py fact --track probe-cdp --method POST --endpoint /pje-comum-api/api/... --status 200 --summary "Descricao curta"
  ```
- **Atualizar checkpoint do trilho:**
  ```powershell
  py tools/pje_mem/cli.py checkpoint --track api-pw --status "PEC migrado para API" --next "Migrar Prazo ciclo 2"
  ```
- **Re-ingerir commits e logs recentes:**
  ```powershell
  py tools/pje_mem/ingest.py
  ```

## Opcional: ativar tambem como servidor MCP nativo
Para expor `mem_search`, `mem_timeline`, `mem_get`, `mem_save` e `mem_briefing` como tools MCP nativas, adicione em `~/.gemini/config/mcp_config.json`:

```json
{
  "mcpServers": {
    "pje-mem": {
      "command": "py",
      "args": ["d:/PjePlus/tools/pje_mem/mcp_server.py"]
    }
  }
}
```
