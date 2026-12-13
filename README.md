# PJePlus (`pw.py` — Playwright Nativo & Headless)

Automação **API-first** com **Playwright nativo** e **browser lazy** para rotinas judiciais no PJe-KZ (TRT2), desenhada para rodar prioritariamente em modo **headless** (`PC_HEADLESS`) ou **HTTP puro** (`--api-only`).

> Os userscripts de navegador (Tampermonkey) foram extraídos para o repositório independente **[RoboPJE](RoboPJE/README.md)** (`github.com/silaspassosf/RoboPJE`).
> Para o mapa rápido de pastas, fluxos e ferramentas desta workspace, veja **[INDEX.md](INDEX.md)** (e o índice técnico detalhado em **[idx.md](idx.md)**).

---

## 1. Setup rápido em um PC novo (Windows)

### Pré-requisitos
- **Python 3.11+** (`py` launcher no PATH)
- **Git**
- **Firefox / Playwright** (instalado via Playwright abaixo)

### Instalação
```powershell
git clone https://github.com/silaspassosf/pjeplus.git
cd pjeplus

# Criar ambiente virtual e instalar dependências
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Instalar o navegador do Playwright (Firefox usado no runtime)
.\.venv\Scripts\python.exe -m playwright install firefox
```

> Se for rodar apenas fluxos de `pw.py`, `pillow` e `pytesseract` não são necessários (permanecem comentados no `requirements.txt`).

---

## 2. Migração de credenciais para outro PC (Cofre AES-256-GCM)

O PJePlus lê credenciais **exclusivamente do Windows Credential Manager (`keyring`)** — nunca de arquivos em texto plano.

Para transferir todas as credenciais (`PJE_CPF`, `PJE_SENHA`, `PJE_TOTP_SECRET`, `PJE_CERT_PIN`, `SISB_CPF`, `SISB_SENHA`, `SISB_TOTP_SECRET`) de um PC para outro:

```powershell
# No PC de origem (gera arquivo criptografado protegido por senha-mestra)
py tools/cofre_credenciais.py exportar cofre_pjeplus.enc

# No PC de destino (grava no Windows Credential Manager + cria atalho CDP Lab no Desktop)
py tools/cofre_credenciais.py importar cofre_pjeplus.enc
```

> Apague o arquivo `cofre_pjeplus.enc` após a importação e **nunca** commite arquivos `.enc` ou `cookies_sessoes/`.

---

## 3. Executando o `pw.py` (Foco Headless & API-Only)

O ponto de entrada oficial é sempre **`pw.py`** (nunca `x.py` diretamente).

### Execução direta por subcomando (recomendado para headless)

```powershell
# Lista todos os fluxos disponíveis (chave, slug e modo)
py pw.py --list-fluxos

# Executa um fluxo em modo headless (padrão do subcomando `run`)
py pw.py run prazo --headless
py pw.py run p2b --headless
py pw.py run pec --headless
py pw.py run mandado --headless
py pw.py run triagem --headless
py pw.py run peticao --headless
py pw.py run domicilio --headless
py pw.py run bloco --headless

# Executa em HTTP puro sem abrir navegador (suportado em `prazo` e `peticao-dry`)
py pw.py run prazo --api-only
py pw.py run peticao-dry --api-only

# Força navegador visível (útil para diagnóstico visual)
py pw.py run pec --visible

# Atalho direto para Atualização Rápida (PJe-Calc) em headless
py pw.py --atualizacao-rapida 0000000-00.2024.5.02.0000 --calculo 12345 --data 13/12/2026
```

### Execução por variáveis de ambiente (automação / agendador / CI)

```powershell
$env:PJEPLUS_DRIVER = "PC_HEADLESS"   # PC_HEADLESS | PC_VISIBLE | VT_HEADLESS | VT_VISIBLE
$env:PJEPLUS_FLUXO  = "C"             # Chave do fluxo (A..K, P)
py pw.py
```

| Variável | Valores / Efeito |
|---|---|
| `PJEPLUS_DRIVER` | `PC_HEADLESS` (padrão recomendado), `PC_VISIBLE`, `VT_HEADLESS`, `VT_VISIBLE` |
| `PJEPLUS_FLUXO` | Chave do fluxo (`A`..`K`, `P`) — pula os menus interativos |
| `PJEPLUS_PROBE` | `0` desliga o `MonitorAPI` (`probe-api-*.md`) |
| `PJEPLUS_PET_DRYRUN` | `1` executa Petição em modo dry-run |
| `PJEPLUS_AR_PROCESSO` | Número CNJ para Atualização Rápida (`K`) |
| `PJEPLUS_AR_CALCULO` | ID do cálculo para Atualização Rápida (`K`) |
| `PJEPLUS_AR_DATA` | Data (`dd/mm/aaaa`) para Atualização Rápida (`K`) |

### Modo interativo e laço em lote

```powershell
# Menu interativo (escolhe ambiente + fluxo)
py pw.py

# Wrapper Windows (.bat) com reinício automático de sessão
.\PJePlus-pw.bat
.\PJePlus-pw.bat /auto
```

> **Sessão e cookies em Headless:**
> - `PC_HEADLESS` reaproveita sessão válida em `cookies_sessoes/` e renova automaticamente via credenciais do `keyring` + TOTP (ou janela visível de fallback quando necessário).
> - `VT_HEADLESS` / `VT_VISIBLE` (modo convidado/vara) **nunca** carrega `cookies_sessoes/` nem credenciais do dono.

---

## 4. Fluxos disponíveis

| Chave | Slug | Modo | Descrição |
|---|---|---|---|
| `A` | `bloco` | `api_lazy_dom` | Bloco Completo |
| `B` | `mandado` | `api_lazy_dom` | Mandado |
| `C` | `prazo` | `api_only` | Prazo + P2B |
| `D` | `p2b` | `api_lazy_dom` | P2B (GIGS sem prazo) |
| `E` | `pec` | `api_lazy_dom` | PEC (Expedição/Comunicações) |
| `F` | `triagem` | `api_lazy_dom` | Triagem |
| `G` | `peticao` | `api_lazy_dom` | Petição |
| `P` | `peticao-dry` | `api_only` | Petição DRY RUN (escaninho) |
| `H` | `domicilio` | `api_lazy_dom` | Domicílio Eletrônico |
| `I` | `citacao` | `api_lazy_dom` | Citação |
| `J` | `chipadv` | `api_lazy_dom` | Chip Advogado impedido (CHIPADV) |
| `K` | `atualizacao-rapida` | `dom` | Atualização Rápida (PJe-Calc) |

---

## 5. Diagnóstico, medição e ambiente de teste real

### Flags de medição do `pw.py`
```powershell
py pw.py run pec --headless --trace       # Grava Playwright Trace (.zip) em play/medicoes/
py pw.py run pec --headless --seletores   # Monitora saúde de seletores DOM
py pw.py run pec --headless --no-probe    # Desliga gravação de probe-api-*.md
py pw.py --comparar <base.json> <novo.json>
```

### Driver de inspeção real (`cdp_lab.py` — Firefox headless + WebDriver BiDi `:9222`)
Para inspecionar DOM/HTML real do PJe ou testar userscripts sem mocks:
```powershell
py tools/cdp_lab.py status
py tools/cdp_lab.py abrir --headless
```

### Validação e manutenção
```powershell
# Checagem obrigatória de arquitetura (garante 0 regressões Selenium no grafo vivo)
py tools/check_pw.py

# Validação de imports do grafo vivo
py tools/check_imports.py

# Testes unitários existentes
py -m pytest tests -q

# Limpeza de logs, caches e progresso antigo
py limp.py --dry-run
py limp.py --dias 3
```

---

## 6. Regras essenciais de desenvolvimento

1. **Branch exclusiva:** trabalhe sempre em `main` (`git branch --show-current`).
2. **Playwright exclusivo:** proibido introduzir `selenium`, `WebDriverWait`, `find_element`, `time.sleep` ou `.click()` cru em módulos de negócio — use `Fix/espera.py`, `Fix/core.py` e `Play/pjeplay/nativo.py`.
3. **Documentação de navegação:** consulte **[INDEX.md](INDEX.md)** para visão rápida e **[idx.md](idx.md)** antes de qualquer busca exploratória no código.
