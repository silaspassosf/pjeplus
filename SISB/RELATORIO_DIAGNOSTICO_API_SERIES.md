# Relatório de Diagnóstico e Plano de Correções — Fluxo Resultado SISBAJUD

**Data:** 28/11/2026  
**Log analisado:** `logs_execucao/x_PC_Visible_20261128_020945.log`  
**Processo referência:** `1000257-90.2019.5.02.0703`  
**Fluxo:** `PEC` (`xs resultado`) — `pc_visible`  
**Branch:** `main`

---

## 1. Resumo Executivo

Na execução analisada do processo `1000257-90.2019.5.02.0703`:
- **O que funcionou:** A leitura inicial por API identificou corretamente 2 séries válidas (`22867257` e `22867277`) de 4 existentes e decidiu `POSITIVO | TRANSFERIR TUDO` (bloqueado `R$ 3.291,91` vs execução `R$ 19.422,58`). Na 1ª série (`22867257`), todas as **13 ordens com bloqueio** (dentre 21 ordens) foram transferidas corretamente e **sem nenhum bloqueio/CAPTCHA/rate-limit**.
- **Falha principal:** Ao terminar a última ordem da série `22867257`, o retorno para a lista de séries falhou silenciosamente (ficou em `/teimosinha/22867257/detalhes`). Ao tentar abrir a série `22867277` pelo `linha_index=3`, o script clicou na 4ª linha da **tabela de ordens da série 1** (uma ordem já processada), entrou em `/desdobrar` e retornou `0 ordens extraidas da serie 22867277`.
- **Gargalos de tempo:** A série 1 levou **5m26s** (`02:14:00` a `02:19:26`), sendo **120s** em pausas fixas de 20s (a cada 2 ordens), **~48s** em `base_delay` entre ordens e **15s por série** desperdiçados por `wait_for_page_load` disparando a barreira do PJe dentro do SISBAJUD.

---

## 2. Linha do Tempo Comprovada no Log

| Horário | Linhas do Log | Evento | Diagnóstico |
|---|---|---|---|
| `02:13:58` | L446–L453 | `SISB/api_series.py` consulta `GET /v1/serie?codProcesso=10002579020195020703` | OK: 4 séries recebidas, 2 válidas (`22867257`, `22867277`), decisão `POSITIVO \| TRANSFERIR TUDO`. |
| `02:13:58–02:14:00` | L454–L472 | `processar_ordem_sisbajud` navega para `/teimosinha`, digita processo e relê DOM | **Retrabalho:** descartou `series` e `decisao` da API e refez tudo via DOM. |
| `02:14:00–02:14:17` | L474–L479 | Abertura da série `22867257` chama `wait_for_page_load(driver, timeout=6)` | **Bug de barreira:** monitor de carregamento PJe aguardou elemento PJe no SISBAJUD (5s + 10s de recuperação = **15s perdidos**). |
| `02:14:20–02:19:26` | L480–L536 | Processamento das 13 ordens com bloqueio da série `22867257` | OK funcionalmente (ordens 1, 2, 4, 6, 10, 12, 13, 15, 16, 18, 19, 20, 21), mas **6 pausas de 20s** (120s mortos) + `base_delay` de ~3.7s por ordem. |
| `02:19:26–02:19:30` | L537–L538 | Última ordem (21) chama `_voltar_para_lista_principal` | **Causa raiz da falha:** 1º clique voltou para `/detalhes` (onde existe `table.mat-table`), não validou saída de `/detalhes`, permaneceu na lista de ordens da série 1. |
| `02:19:30–02:19:58` | L539–L546 | Série 2 (`22867277`) busca `table.mat-table` e clica em `linhas[3]` | Abriu a 4ª ordem já processada da série 1; barreira PJe travou mais 15s; extraiu `0 ordens`; navegador encerrado. |

---

## 3. Causas Raiz Técnicas (Mapeamento no Código)

### 3.1. Falha na troca de série (`SISB/processamento/navegacao.py` + `SISB/processamento/series_navegar.py`)
- `_voltar_para_lista_principal()` (`SISB/processamento/navegacao.py:72-119`) executa um loop fixo `for _ in range(2)` clicando em `.fa-chevron-left` e aguardando `espera.ate_aparecer(driver, 'table.mat-table', teto=5)`.
- Como tanto `/teimosinha` (lista de séries) quanto `/teimosinha/{id}/detalhes` (lista de ordens) renderizam `table.mat-table`, o 1º retorno satisfaz `table.mat-table` imediatamente e o 2º clique pode não ocorrer sobre o estado estabilizado ou falhar silenciosamente — **sem validar a URL nem o cabeçalho `ID DA SÉRIE`**.
- Em seguida, `_navegar_e_extrair_ordens_serie()` (`SISB/processamento/series_navegar.py:51-64`) confia cegamente em `linha_index` sobre qualquer `table.mat-table` presente na tela.

### 3.2. Barreira de carregamento PJe usada no SISBAJUD (`SISB/processamento/series_navegar.py:109`)
- `wait_for_page_load(driver, timeout=6)` invoca a lógica de detecção de carregamento voltada ao PJe (`pje-cabecalho-processo` / seletores PJe), causando 5s de espera + 10s de recuperação com erro falso a cada abertura de série.

### 3.3. Retrabalho entre API e DOM (`SISB/api_series.py:305-306` + `SISB/core.py:1382-1499`)
- `processar_ordem_via_api()` já consulta `GET /v1/serie?codProcesso={digitos}` (alinhado com `Script/modules/sisbajud/series.js`), filtra séries válidas e calcula `tipo_fluxo` e `estrategia`.
- Porém, quando `tipo_fluxo == 'POSITIVO'` ou `DESBLOQUEIO`, chama `processar_ordem_sisbajud()` sem passar `series` nem `decisao`, obrigando o driver a abrir `/teimosinha`, digitar o processo, aguardar 5s + 15s e raspar a tabela de séries novamente pelo DOM.

### 3.4. Throttling excessivo (`SISB/processamento/series_fluxo.py:73-77, 204-213`)
- Configurado atualmente com `base_delay = 3.0`, `jitter = 0.5..1.5`, `pause_after = 2`, `pause_duration = 20`.
- Como cada transferência já consome ~10–12s entre abertura da ordem, preenchimento de juiz/ações, salvamento, extração e retorno, somar 3.7s + 20s a cada 2 ordens dobra o tempo de execução sem benefício proporcional.

---

## 4. Endpoints Observados no Probe SISBAJUD

Probe gravado em `https://sisbajud.pdpj.jus.br/teimosinha` (31s):

| Endpoint | Uso atual | Oportunidade de uso no fluxo |
|---|---|---|
| `GET /v1/serie?codProcesso={digitos}` | Já usado em `SISB/api_series.py` | Fonte única para listar séries válidas, valores bloqueados/a bloquear, `tipo_fluxo` e `estrategia` (inclusive para `POSITIVO` e `DESBLOQUEIO`). |
| `GET /v1/serie/{id_serie}` | **Não usado** | Ler todas as ordens da série (id, protocolo, sequencial, valor, situação/status) em JSON sem precisar raspar `table.mat-table`. Permite saber quais ordens têm bloqueio e pular séries 100% respondidas. |
| `GET /v1/ordem/judicial/{id_ordem}` | **Não usado** | Metadados completos da ordem judicial (protocolo, situação, datas, valores). |
| `GET /v1/ordem/{id_ordem}/reus-com-resposta` | **Não usado** | Extrair executados, CPF/CNPJ, valores bloqueados e saldos (`0,01`) por instituição financeira em JSON — substituindo `extrair_dados_bloqueios_processados` (DOM) e eliminando abertura de ordens já processadas (`_tratar_ordem_respondida`). |
| `PUT /v1/ordem/{id_ordem}/lida/true` | Automático pelo SPA | Informativo (marca ordem como lida ao abrir). |

---

## 5. Plano de Implementação

### Fase 1 — Correções Estruturais e Navegação Determinística (Prioridade Máxima)
1. **Reaproveitar decisão e séries da API em `SISB/api_series.py` e `SISB/core.py`:**
   - Adicionar parâmetros opcionais `series_precarregadas=None` e `decisao_precarregada=None` em `processar_ordem_sisbajud(...)`.
   - Quando recebidos de `processar_ordem_via_api`, pular a navegação inicial de pesquisa em `/teimosinha`, digitação do processo e `_filtrar_series` via DOM.
   - Manter fallback integral para o caminho DOM caso a API falhe ou não haja token.
2. **Navegação direta por URL de série em `SISB/processamento/series_navegar.py`:**
   - Ao abrir uma série `id_serie`, navegar diretamente para `https://{host_sisbajud}/teimosinha/{id_serie}/detalhes` (detectando o host ativo `sisbajud.pdpj.jus.br` ou `sisbajud.cnj.jus.br`, default `sisbajud.pdpj.jus.br`).
   - Remover dependência de `linha_index` e da volta dupla à tabela de séries entre séries.
   - Substituir `wait_for_page_load(driver, timeout=6)` por espera observável nativa do SISBAJUD: `espera.ate_url(driver, f"/{id_serie}/detalhes", teto=10)` + `espera.ate_aparecer(driver, "table.mat-table tbody tr.mat-row, table.mat-table tbody tr[mat-row]", teto=10)`.
   - Manter fallback via clique na tabela apenas se a URL direta não carregar.
3. **Endurecer `_voltar_para_lista_principal` em `SISB/processamento/navegacao.py`:**
   - Garantir que só retorna sucesso quando `!location.href.includes('/desdobrar') && !location.href.includes('/detalhes')` e o cabeçalho da tabela contiver `ID DA SÉRIE`.
   - Em `_navegar_pos_ordem` (`SISB/processamento/series_fluxo_helpers.py`), na última ordem da série, não precisa mais voltar 2 níveis até `/teimosinha` se a próxima série vai navegar diretamente para `/teimosinha/{next_id}/detalhes`.
4. **Otimizar throttling em `SISB/processamento/series_fluxo.py`:**
   - Ajustar para `base_delay = 1.0`, `jitter = (0.2, 0.8)`, `pause_after = 5`, `pause_duration = 5`.
   - Preservar integralmente a detecção de CAPTCHA e o backoff adaptativo (`30s / 60s / 120s`) em caso de erro `429`/rate-limit.

### Fase 2 — Expansão da Camada API (`SISB/api_series.py`)
5. **Implementar `ler_detalhes_serie_api(id_serie, token=None, timeout=20, http_get=None, log=True)`:**
   - Chama `GET https://sisbajud.pdpj.jus.br/v1/serie/{id_serie}` com `Bearer` token.
   - Normaliza a lista de ordens quando presente no payload (suportando variações de chave `ordens`, `ordemList`, etc., com fallback seguro para extração DOM se a estrutura não contiver a lista esperada).
6. **Implementar `ler_reus_ordem_api(id_ordem, token=None, timeout=20, http_get=None, log=True)` e `extrair_dados_bloqueios_api(...)`:**
   - Chama `GET https://sisbajud.pdpj.jus.br/v1/ordem/{id_ordem}/reus-com-resposta`.
   - Converte o JSON para o contrato exato esperado por `_agrupar_dados_bloqueios` (`{'executados': {chave: {'nome', 'documento', 'protocolos', 'total', 'bancos_001'}}, 'total_geral': float}`).
   - Integrar como caminho primário (com fallback automático para `extrair_dados_bloqueios_processados` via DOM) tanto em `_tratar_ordem_respondida` quanto após transferência em `_executar_transferencia`, sempre que `id_ordem` estiver disponível.

### Fase 3 — Validação
7. Rodar `py -m py_compile` em todos os módulos alterados e `py tools/check_pw.py`.
8. Testar no próximo ciclo real (processo `1000257-90.2019.5.02.0703` ou similar com 2+ séries) conferindo:
   - Tempo total por série;
   - Troca limpa entre série 1 e série 2 via `/teimosinha/{id_serie}/detalhes`;
   - Payload real de `GET /v1/serie/{id}` e `GET /v1/ordem/{id}/reus-com-resposta` para refinar eventuais campos extras.
