# Referência Viva — Regras do Fluxo Petição (PJePlus Python + RoboPJE)

> **Propósito:** Documento canônico de consulta e incremento contínuo para refinamento das regras do fluxo **Petição** em `pw.py` (`fluxos/peticao/`) e no **RoboPJE** (`RoboPJE/src/robo/peticao/`), integrando o histórico do **Buscador de Padrões** (`fluxos/peticao/buscador_padroes/`).
> **Última sincronização:** 2026-12-16 (branch `main`, RoboPJE `v2.5.28`, incluindo regra de esclarecimentos periciais em Conhecimento por tipo de audiência designada + `ato_encerra`).
> **Regra de manutenção:** A cada nova regra criada, conflito semântico resolvido ou divergência ajustada entre Python e RoboPJE, atualizar a seção correspondente e acrescentar uma linha na [Seção 7 — Registro Evolutivo](#7-registro-evolutivo-changelog-de-refinamentos). Não é necessário editar `fluxos/peticao/buscador_padroes/matcher_peticao.py` (usado apenas como referência histórica eventual).

---

## 1. Mapa de Arquivos e Logs

| Componente | Caminho | Papel |
|---|---|---|
| **Orquestrador Python (ativo)** | `fluxos/peticao/runtime_pet.py` | Loop do escaninho, buckets, controle de múltiplas petições por processo (`PETOrquestrador`) |
| **Motor de Regras Python (ativo)** | `fluxos/peticao/regras_execucao.py` | Tabela `_regras` (metadados) + `_detectar_acao_analise` (texto PDF/HTML) + funções semânticas (`_eh_*`, `executar_*`) |
| **Camada API-First Centralizada** | `fluxos/peticao/api/contexto_api.py` | Resolução única `(client, id_proc)`, extração HTML/PDF via API, timeline/atos judiciais, partes/advogados/peritos estruturados e execução de wrappers `ato_*` |
| **Auditoria de Pesquisas (Python)** | `fluxos/peticao/auditoria_pesquisas.py` | Auditoria de pesquisas patrimoniais na timeline (expandida de `check.ts`), prazos configuráveis (INFOJUD/RENAJUD/ARISP-ONR 365d; SISBAJUD/Teimosinha 180d; demais única vez) e relatório tagueado incremental pós-Vistos |
| **Helpers de Regra Python** | `fluxos/peticao/helpers/helpers.py` | `checar_habilitacao`, `agravo_peticao`, `def_quesitos`, `contesta_calc` (100% API-first sobre `contexto_api.py`) |
| **Checagens Auxiliares** | `fluxos/peticao/conferir_habilitacao.py`, `conferir_esclarecimentos.py` | Limpeza de chips DOM/lembrete Correios em habilitação e verificação de esclarecimentos |
| **Wrappers de Atos/Modelos** | `atos/wrappers_ato.py`, `atos/judicial_helpers.py` | Wrappers `ato_*` (incluindo os 29 `ato_xp*` e `ato_idpjgeral`) |
| **Diretório legado/vazio** | `Peticao/` | Subpastas remanescentes; **não editar** — o código vivo está em `fluxos/peticao/` |
| **Buscador Histórico de Padrões** | `fluxos/peticao/buscador_padroes/` | Mineração 90d via API, catálogo de 50 núcleos semânticos e 29 modelos `xp*` publicados |
| **RoboPJE — Catálogo** | `RoboPJE/src/robo/peticao/regras-catalogo.ts` | 105 regras em 5 grupos (`apagar`, `pericias`, `recurso`, `diretos`, `analise`) |
| **RoboPJE — Motor** | `RoboPJE/src/robo/peticao/regras-motor.ts` | Tipos (`RegraPeticao`), operadores (`contem`, `contem_proximo`, `regex`, etc.) e avaliador puro |
| **RoboPJE — UI / Tooltips** | `RoboPJE/src/robo/peticao/modal-ui.ts` | Interface das regras no modal, renderização de títulos/tooltips e sub-modal editável **"🔍 Pesquisas & Prazos"** |
| **RoboPJE — Auditoria Pesquisas** | `RoboPJE/src/robo/peticao/auditoria-pesquisas.ts` | Auditoria de timeline reutilizável (baseada em `check.ts`), prazos editáveis no `localStorage`, relatório tagueado incremental pós-Vistos |
| **RoboPJE — Executor** | `RoboPJE/src/robo/peticao/coletor-executor.ts` | Coleta de petição/timeline/partes e disparo das ações no PJe |
| **Logs VT Headless (Petição)** | `logs_execucao/x_VT_Headless_YYYYMMDD_HHMMSS.log` | Logs cronológicos das execuções `vt headless` (comparar o mais recente e anteriores desde segunda-feira quando necessário) |
| **Skill & Inspeção Real** | `.agents/skills/refinar-peticao/SKILL.md` e `scripts/inspecionar_peticao.py` | Comando `/refinar-peticao` + leitura direta de petições via API HTTP pura (`cookies_sessoes/` → BiDi `:9222` → renovação via `C:\Users\s164283\Desktop\PJePlus_Renovar_Sessao.bat` / `cdp_lab.py`) + dry-run Python |

---

## 2. Arquitetura de Execução e Múltiplas Petições no Mesmo Processo

### 2.1 Rubricas Unificadas e Ordem de Execução (`fluxos/peticao/runtime_pet.py`)
```python
BUCKETS_ORDEM = ['execucao_direta', 'analise', 'apagar']
```
1. Os antigos buckets artificiais `pericias`, `recurso` e `diretos` foram unificados sob a rubrica única **`execucao_direta`** (mesmo fluxo operacional, regras independentes e controle de conflito centralizado).
2. Cada petição do escaninho passa por `_regras(item)` (primeiro match vence) e recebe uma rubrica: `ignorar`, `execucao_direta`, `analise` ou `apagar`.
3. `ignorar` não abre o processo (e marca `teve_acao_superior = True` no processo para impedir `apagar` indevido de outra petição do mesmo feito).
4. **Execução unificada por processo (`_executar_processo_unificado`):**
   - O `PETOrquestrador` agrupa todas as petições pendentes por `numero_processo`, abrindo cada processo **uma única vez** (e extraindo `dadosatuais.json` uma vez).
   - Dentro do processo, executa primeiro todas as petições de `execucao_direta`, depois `analise` (reavaliando `_regras` após `dadosatuais.json` fresco para regras dependentes de partes, como `_cond_impugnacao_liq`), e por fim `apagar`.
   - Itens de `analise` têm o texto do PDF/HTML extraído e avaliado por `_detectar_acao_analise(texto, dados, item)` (primeiro match vence).

### 2.2 Coordenação entre Múltiplas Petições do Mesmo Processo
O `PETOrquestrador` mantém `estado_por_proc[numero_processo]`:
- `acoes_executadas`: conjunto de assinaturas estáveis das subações já executadas no processo (`_filtrar_acoes_pendentes` evita duplicação de GIGS/atos idênticos).
- `teve_acao_superior`: marcado como `True` assim que qualquer regra de `execucao_direta`, `analise` ou `ignorar` atua no processo. **Efeito:** itens em `apagar` (ou retorno `'flag_apagar'`) do mesmo processo são **suprimidos** para não apagar/sobrescrever o fluxo prioritário.
- `teve_ato_judicial`: marcado como `True` após o primeiro ato judicial minutado no processo. **Efeito:** `_executar_com_contexto_minuta` seta `driver._pje_anexar_ato_minuta = True` para que o 2º+ ato judicial seja anexado corretamente na minuta existente sem sobrescrever o anterior.

> **Ponto de atenção em bugs com múltiplas petições:** Sempre conferir no log se (a) uma petição no bucket `apagar` foi indevidamente disparada antes/depois, (b) a deduplicação por `_assinatura_subacao` pulou uma ação que deveria rodar, ou (c) uma petição de prioridade mais alta mascarou ou anexou minuta em conflito com outra do mesmo processo.

---

## 3. Sistema Histórico de Análise de Padrões (`fluxos/peticao/buscador_padroes/`)

Criado em 2026-12-06 (commit `ba3d40e`) para minerar 90 dias de atos decisórios (`Despacho`, `Decisão`, `Sentença`) via API pura do PJe, pareando cada ato com a petição imediatamente anterior na timeline e com a árvore de modelos do PJe.

### 3.1 Módulos e CLI
- `coleta_api.py`: coleta em massa via `PjeApiClient` (`painel_global` / `pesquisa_textual`) com cache SQLite.
- `matcher_peticao.py`: localiza a petição anterior, limpa boilerplate, distingue perito e classifica em **50 núcleos semânticos** (`_CATALOGO_NUCLEOS`).
- `matcher_modelos.py`: isola texto pós-`"Vistos"`, remove rodapé/assinatura e calcula similaridade contra modelos PJe.
- `priorizador.py`: agrupa pares `(núcleo → modelo)`, sintetiza regexes e faz leitura AST de `regras_execucao.py` (`mapear_cobertura_peticao`) para medir lacunas de cobertura.
- `publicar_modelos_pje.py` + `validar_unicidade_modelos.py` + `modelos_novos_pje.json`: valida unicidade e publica modelos na pasta `Novos modelos Pet`.
- **Reanálise offline:** `py -m fluxos.peticao.buscador_padroes --reanalisar-json <arquivo.json>` (permite reclassificar padrões antigos após adicionar/ajustar núcleos em `matcher_peticao.py` sem nova coleta na API).

### 3.2 Catálogo de 50 Núcleos Semânticos (`_CATALOGO_NUCLEOS` em `matcher_peticao.py`)

| Família | Núcleos (`nucleo_id`) |
|---|---|
| **Acordo** | `acordo_homologacao`, `acordo_descumprimento`, `acordo_quitacao` |
| **Advogados / Partes** | `habilitacao_procuracao_substabelecimento`, `exclusao_advogado_cadastro`, `exclusao_parte_polo`, `retificacao_polo_ctps_obrigacao_fazer` |
| **Cálculos / Liquidação** | `calculos_apresentacao`, `calculos_impugnacao`, `calculos_concordancia` |
| **Perícia** | `pericia_laudo` (perito), `pericia_esclarecimentos` (perito), `pericia_agendamento_data` (perito), `pericia_honorarios` (perito), `pericia_exames_documentos` (perito), `pericia_impugnacao_laudo` (parte), `pericia_quesitos` (parte), `pericia_assistente_tecnico` (parte) |
| **Pagamentos / Valores** | `pagamento_deposito_comprovante`, `alvara_liberacao_levantamento` |
| **Execução / Pesquisas / Penhora** | `sisbajud_teimosinha`, `pesquisa_patrimonial_convenios`, `pesquisa_plataformas_digitais`, `penhora_bloqueio_desbloqueio`, `penhora_veiculo_imovel`, `bloqueio_salario_beneficio`, `idpj_desconsideracao`, `certidao_protesto_credito`, `desarquivamento_reabertura` |
| **Recursos / Defesas de Execução** | `agravo_peticao`, `agravo_instrumento`, `recurso_ordinario_adesivo`, `embargos_declaracao`, `embargos_execucao_penhora`, `contrarrazoes`, `contrarrazoes_recurso` |
| **Conhecimento / Audiência / Instrução** | `contestacao_defesa`, `replica_impugnacao_defesa`, `razoes_finais`, `aditamento_inicial`, `audiencia_adiamento_link_testemunha`, `justificativa_ausencia`, `desistencia_renuncia_extincao`, `cejusc_conciliacao` |
| **Trâmite Geral** | `citacao_intimacao_novo_endereco`, `expedicao_oficio_mandado`, `dilacao_prorrogacao_prazo`, `suspensao_sobrestamento`, `justica_gratuita_custas`, `arquivamento_provisorio_definitivo` |

### 3.3 Os 29 Modelos `xp*` Publicados (`modelos_novos_pje.json`)

| Código | Título PJe | Freq (90d) | Wrapper Python | Botão RoboPJE | ID PJe | Status em `regras_execucao.py` |
|---|---|---:|---|---|---:|---|
| `xpacopad` | Acordo padrão | 30 | `ato_xpacopad` | Homologa Acordo | 2131846 | Ativo (`_detectar_acao_analise`) |
| `xphte` | Transação HTE | 17 | `ato_xphte` | Homologa HTE | 2131848 | Ativo (`_regras` + análise) |
| `xp434` | Art. 434 tardios | 16 | `ato_xp434` | Exclui Doc. 434 | 2131849 | Ativo (análise) |
| `xpperurg` | Urgência perito | 15 | `ato_xpperurg` | Perito Urgência | 2131826 | Ativo (análise) |
| `xp836` | Já decidido (836) | 14 | `ato_xp836` | Já Decidido | 2131824 | Ativo (análise) |
| `xptest` | Testem. fora SP | 13 | `ato_xptest` | Testemunha Telepr. | 2131825 | Ativo (análise) |
| `xprosto` | Rosto ofício vênia | 13 | `ato_xprosto` | Penhora Rosto | 2131850 | Importado (análise usa `ato_penh_rosto`) |
| `xpcrte` | Ciência Rte s/ prazo | 10 | `ato_xpcrte` | Ciência Rte Simples | 2131827 | Importado (sem gatilho dedicado) |
| `xpredj` | Redesigna julg. | 10 | `ato_xpredj` | Redesigna Julg. | 2131829 | Importado (sem gatilho dedicado) |
| `xpcju` | Cert. juízo univ. | 9 | `ato_xpcju` | Cert. Juízo Univ. | 2131830 | Ativo (`_regras` + análise) |
| `xp2dc` | Planilha 2d | 8 | `ato_xp2dc` | Planilha Cálc. 2d | 2131831 | Ativo (análise) |
| `xpacopar` | Acordo parcial | 8 | `ato_xpacopar` | Acordo Parcial | 2131847 | Ativo (`_regras` + análise) |
| `xpnprazo` | Prazo em curso | 7 | `ato_xpnprazo` | Prazo em Curso | 2131832 | Importado (sem gatilho dedicado) |
| `xp765` | Indef. adiamento | 7 | `ato_xp765` | Indef. Adiamento | 2131833 | Ativo (`_regras` + análise) |
| `xpcrda` | Ciência Rda s/ prazo | 6 | `ato_xpcrda` | Ciência Rda Simples | 2131828 | Importado (sem gatilho dedicado) |
| `xp112` | Renúncia 112 CPC | 6 | `ato_xp112` | Renúncia Art. 112 | 2131834 | Ativo (`_regras` + análise) |
| `xpserp` | Retorno SERPJUD | 6 | `ato_xpserp` | Ciência SERPJUD | 2131851 | Ativo (análise) |
| `xpdil` | Dilação curta | 5 | `ato_xpdil` | Dilação Curta | 2131835 | Ativo (`_regras` + análise) |
| `xpcobf` | Obrig. cumprida | 5 | `ato_xpcobf` | Obrig. Cumprida | 2131836 | Ativo (`_regras` + análise) |
| `xpratac` | Ratif. em aud. | 5 | `ato_xpratac` | Ratificar Acordo | 2131837 | Importado (`_regras` usa `ato_ratificar_acordo`) |
| `xpdocrda` | Doc. novo Rda | 5 | `ato_xpdocrda` | Doc. Novo Rda | 2131838 | Ativo (`_regras` + análise) |
| `xpmant` | Mantém (protestos) | 4 | `ato_xpmant` | Mantém Despacho | 2131839 | Importado (sem gatilho dedicado) |
| `xpsisin` | Indícios atividade | 4 | `ato_xpsisin` | Indícios Atividade | 2131840 | Ativo (análise) |
| `xp185` | Hab. indiv. (185) | 4 | `ato_xp185` | Habilitação PJe | 2131841 | Ativo (análise) |
| `xpatr5` | Atraso ínfimo (<5d) | 4 | `ato_xpatr5` | Atraso Ínfimo | 2131842 | Ativo (análise: descump. acordo + bloco `xp*`) |
| `xptema75` | Indef. Tema 75 | 4 | `ato_xptema75` | Indef. Tema 75 | 2131843 | Ativo (análise) |
| `xpsusp` | Susp. autos princ. | 4 | `ato_xpsusp` | Susp. Provisória | 2131844 | Ativo (`_regras` + análise) |
| `xprena` | Retorno RENAJUD | 4 | `ato_xprena` | Ciência RENAJUD | 2131852 | Ativo (análise) |
| `xpargos` | SISBAJUD ARGOS | 3 | `ato_xpargos` | SISBAJUD ARGOS | 2131845 | Ativo (análise) |

---

## 4. Estado Atual das Regras — Módulo Python (`fluxos/peticao/regras_execucao.py`)

### 4.1 Camada 1 — Triagem por Metadados (`_regras`, L1499–1562)
Avaliação **sequencial** (primeiro match vence):

| # | Bucket | Condição principal (normalizada) | Ação |
|---:|---|---|---|
| 1 | `ignorar` | `embargos de declaracao` em `tipo` | `None` |
| 2 | `apagar` | `parecer do assistente` em `desc` | GIGS `pet - apagar` |
| 3 | `apagar` | `razoes finais` ou `carta convite` em `tipo` | GIGS `pet - apagar` |
| 4 | `apagar` | `conhecimento` em `fase` + `manifestacao` em `tipo` + (`replica`/`razoes finais`/`preposicao`/`substabelecimento`) em `desc` | GIGS `pet - apagar` |
| 5 | `apagar` | `replica` em `tipo` + `conhecimento` em `fase` | GIGS `pet - apagar` |
| 6 | `apagar` | `aguardando cumprimento de acordo` em `tarefa` (exceto `descumprimento`/`inadimplemento`/`custas` em `desc`) | `None` (não cria GIGS) |
| 7 | `apagar` | `manifestacao` em `tipo` + (`carta de preposicao`/`substabelecimento`) em `desc` | GIGS `pet - apagar` |
| 8 | `apagar` | `substabelecimento com reserva` em `tipo` | GIGS `pet - apagar` |
| 9 | `apagar` | `triagem inicial` em `fase` | GIGS `pet - apagar` |
| 10 | `apagar` | `contestacao` em `tipo` + `conhecimento` em `fase` | GIGS `pet - apagar` |
| 11 | `apagar` | `contestacao` em `desc` + `conhecimento` em `fase` | GIGS `pet - apagar` |
| 12 | `execucao_direta` | `eh_perito` + `esclarecimentos` em `tipo` + `liquidacao` em `fase` | `ato_escliq` |
| 13 | `execucao_direta` | `eh_perito` + `esclarecimentos` em `tipo` + `conhecimento` em `fase` | `executar_esclarecimentos_conhecimento` (consulta audiência designada via API: `julgamento`/`encerramento` → `ato_encerra` [Despacho, 2d, intima todos, sem perito, sem PEC, modelo `encerrada a i`]; `ordinario`/`sumarissimo`/`instrucao`/ausente → `ato_esc`) |
| 13b | `execucao_direta` | `eh_perito` + `esclarecimentos` em `tipo` (demais fases) | `ato_esc` |
| 14 | `execucao_direta` | `eh_perito` + `apresentacao de laudo pericial` em `tipo` | `ato_laudo` + `finalizar_pericia_peticao` (API estrita por perito) |
| 15 | `execucao_direta` | `eh_perito` + `indicacao de data` em `tipo` | GIGS `xs aud` (-1) + `ato_datalocal` |
| 16 | `execucao_direta` | `eh_perito` + (`exames`/`prontuario`/`solicitacao`) em `desc` | `ato_exames_perito` |
| 17 | `analise` | `eh_perito` + `manifestacao` em `tipo` | Vai para análise textual |
| 18 | `execucao_direta` | `eh_perito` (demais casos) | `ato_laudo` |
| 19 | `execucao_direta` | `agravo de instrumento` em `tipo` + (`liquidacao`/`execucao`) em `fase` | `ato_inste` |
| 20 | `execucao_direta` | `agravo de instrumento` em `tipo` | `ato_instc` |
| 21 | `execucao_direta` | `agravo de peticao` em `tipo` | `agravo_peticao` (Sentença c/ desconsideração → `ato_agpetidpj`; Sentença geral → `ato_agpet`; Decisão/Despacho → `ato_agpinter` c/ movimento por polo) |
| 22 | `execucao_direta` | `embargos a execucao` em `tipo` + `execucao` em `fase` | `ato_emb_exec` |
| 23 | `execucao_direta` | `recurso ordinario` em `tipo` + `conhecimento` em `fase` + polo ativo/passivo | `executar_recurso_ordinario` (API partes/adv/PJDP + movimento improcedente + 1ª pág. p/ adv comum + expedientes de sentença vencidos → `ato_ro_rte`/`ato_ro_rda`/`ato_ro_ambas` ou `pet - apagar`) |
| 24 | `execucao_direta` | `habilitacao` em `tipo` | `checar_habilitacao` (limpa DOM/lembrete Correios se passivo c/ adv + checa ata de audiência → `ato_ceju` + checa assinante diverso / pedido de exclusão → GIGS `hab ...` ou `pet - apagar`) |
| 25 | `execucao_direta` | `ratificacao do acordo` em `desc` | `ato_homacordo` (`homaco`) |
| 26 | `execucao_direta` | `desistencia` em `tipo` + `conhecimento` em `fase` | `ato_desistencia` |
| 27 | `execucao_direta` | (`emenda`/`aditamento`) em `tipo` + `conhecimento` em `fase` | `ato_aditamento` |
| 28 | `execucao_direta` | `tipo == 'acordo'` e sem `ratificacao do acordo` em `desc` | `ato_ratificar_acordo` |
| 29 | `execucao_direta` | `conhecimento` em `fase` + `quesitos` em `tipo`/`desc` | `def_quesitos` (com assistente técnico e sem `"venham a ser nomeados futuramente"` nos 2 últimos despachos → GIGS `xs audx` + `ato_assistente`; senão `pet - apagar`) |
| 30 | `execucao_direta` | `coaf` em `desc` | `ato_naocoaf` |
| 31 | `execucao_direta` | `simba` em `desc` | `ato_naosimba` |
| 32 | `execucao_direta` | (`teimosinha`/`sisbajud`) em `desc` | GIGS `xs teimosinha` (1) + `ato_teim` |
| 33 | `execucao_direta` | `recurso adesivo` em `tipo` | `ato_adesivo` |
| 34 | `execucao_direta` | `apresentacao de calculos` em `tipo` + `passivo` + (`liquidacao`/`execucao`) | `ato_concor` |
| 35 | `execucao_direta` | `calculos` em `tipo` | `contesta_calc` (se despacho pede cálculos: réu c/ adv → `ato_contestar`, revel → `ato_revel`) / fallback `ato_respcalc` |
| 36 | `execucao_direta` | (`contestacao`/`impugnacao`) em `tipo` + `passivo` + `execucao` + `idpj` em `desc` | `ato_cont_idpj` |
| 37 | `execucao_direta` | `assistente` em `tipo` | GIGS `xs audx` (1) + `ato_assistente` |
| 38 | `execucao_direta` | `_cond_impugnacao_liq` (`impugnacao` em `tipo` + `liquidacao` + 1 réu c/ adv + sem perito terceiro + sem perito Rogério) | `ato_concor` |
| 39 | `execucao_direta` | `caged` em `desc` | GIGS `xs pec` (-1) + `ato_prevjud` |
| 40 | `execucao_direta` | `concordancia` em `desc` + `liquidacao` | GIGS `Homologacao` (1, Silas) |
| 41 | `execucao_direta` | regex `comprovante\|deposito\|pagamento\|guia` em `desc` | GIGS `Bruna Liberacao` (-1) |
| 42 | `execucao_direta` | `certidao de credito` / `juizo universal` / `habilitacao de/do credito` em `desc` | `ato_xpcju` |
| 43 | `execucao_direta` | `renuncia` em `tipo` ou `renuncia de/ao mandato` em `desc` | `ato_xp112` |
| 44 | `execucao_direta` | `adiamento`/`redesignacao` de audiência em `desc` + `conhecimento` | `ato_xp765` |
| 45 | `execucao_direta` | `transacao extrajudicial` / `acordo extrajudicial` em `desc`/`tipo` | `ato_xphte` |
| 46 | `execucao_direta` | `acordo parcial` em `desc` + `execucao` | `ato_xpacopar` |
| 47 | `execucao_direta` | `obrigacao de fazer` em `desc` + (`liquidacao`/`execucao`) | `ato_xpcobf` |
| 48 | `execucao_direta` | `documento novo` em `desc` + `conhecimento` + `ativo` | `ato_xpdocrda` |
| 49 | `execucao_direta` | `autos principais` + (`suspens`/`sobrest`) em `desc` + `execucao` | `ato_xpsusp` |
| 50 | `execucao_direta` | `dilacao` + (`curta`/`2 dias`/`3 dias`/`48 horas`) em `desc` | `ato_xpdil` |
| 51 | `analise` | Fallback (`True`) | Vai para `_detectar_acao_analise` |

### 4.2 Camada 2 — Análise Textual / Núcleo Semântico (`_detectar_acao_analise`, L1341–1487)
Ordem exata de precedência atual (primeiro match vence):

1. **Exames periciais** (`exames medicos` / `exames complementares` / `possa concluir o laudo`) → `ato_exames_perito`.
2. **Pedido de Teimosinha (preferencial)** (`execucao` + `ativo` + `_eh_pedido_teimosinha`: exige `sisbajud` + modalidade teimosinha/repetição programada/bloqueio permanente + verbo de pedido, **excluindo** `_RE_ACORDO_REAL`) → GIGS `xs teimosinha` + `ato_teim`.
3. **Descumprimento de acordo** (6 expressões de descumprimento/inadimplemento):
   - Se atraso < 5 dias (`atraso infimo`, `atraso de 1..4 dias`, etc.) → `ato_xpatr5`.
   - Senão → `executar_acordo_descump_ou_iniciar_exec` (consulta despacho anterior via API: se já for descumprimento → `inicar_exec` do P2B; senão → `ato_acordo_descump`).
4. **Contraminuta de Agravo de Instrumento (preferencial)** (`_RE_CONTRAMINUTA_AI`) → `None` (sem ação; depende de prazo).
5. **Contestação/Impugnação de IDPJ (preferencial)** (`execucao` + `_eh_contestacao_idpj`) → `ato_cont_idpj`.
6. **Pedido de IDPJ por núcleo semântico (preferencial)** (`execucao` + `ativo` + `_eh_pedido_idpj`: `_RE_PEDIDO_IDPJ_INSTITUTO` + `_RE_PEDIDO_IDPJ_NUCLEO`, excluindo contestação) → `executar_pedido_idpj_ou_jucesp` (checa via API se a petição tem anexo: se **sem anexo** → `ato_jucesp`; com anexo ou indeterminado → `ato_idpjgeral`).
7. **Convênios patrimoniais** (ordem de especificidade):
   - `ccs` + `censec` + `infojud` → GIGS `xs cumprir` + `ato_conv`
   - `censec` sem `ccs` → GIGS `xs censec` + `ato_censec`
   - `ccs` → GIGS `xs ccs` + `ato_ccs`
   - `sniper` (sem `ccs`/`censec`/`infojud`, `execucao`) → GIGS `xs sniper` + `ato_sniper`
   - `infojud` (`ativo` + `execucao` + sem `ccs`/`censec` + `_termo_proximo('infojud', _PARTICULAS_PEDIDO_INFOJUD, max_dist=200)`) → GIGS `xs infojud` + `ato_infojud`
   - Plataformas digitais (`\b(?:plataformas digitais|uber|ifood)\b`) → `ato_uber`
   - `crcjud` / `crc-jud` / `crc jud` → GIGS `xs serp` + `ato_serp`
   - Operadoras de cartão / maquininhas (`execucao`) → `ato_cartao`
8. **Penhora no rosto dos autos** (`execucao`) → `ato_penh_rosto`.
9. **Dilação / Prorrogação de prazo**:
   - `execucao` + `pagamento`/`parcela` → `ato_dilacao_pgto`
   - curta (`48 horas`, `2 dias`, `3 dias`, `dilacao curta`, `breve dilacao`) → `ato_xpdil`
   - geral → `ato_dilacao`
10. **Justificativa de ausência / atestado / reconsideração de arquivamento** (`conhecimento`) → `ato_justif_aus`.
11. **Audiência virtual / telepresencial** (`conhecimento`):
    - com testemunha fora de SP/outro estado/comarca/carta precatória → `ato_xptest`
    - demais → `ato_indef_aud_virtual`
12. **Impugnação ao laudo sem esclarecimentos/quesitos** (`conhecimento`) → `ato_impug_nada`.
13. **IDPJ fallback (legado de segurança)** (`execucao` + `idpj`/`desconsideracao da personalidade`):
    - contestação suscitado → `ato_cont_idpj`
    - sem `jucesp`/`contrato social`/`ficha cadastral` → `ato_jucesp_idpj`
14. **Quesitos pelo conteúdo** (`conhecimento` + `_eh_peticao_quesitos`, excluindo impugnação/esclarecimentos ao laudo):
    - `_tem_indicacao_assistente` → GIGS `xs audx` + `ato_assistente`
    - sem assistente → GIGS `pet - apagar`
15. **Discordância aos esclarecimentos** → `'flag_apagar'`.
16. **Assistente técnico no texto** → GIGS `xs audx` + `ato_assistente`.
17. **Comprovante de pagamento** (`execucao`) → GIGS `Bruna Liberacao`.
18. **Bloco complementar `xp*`** (em ordem): `ato_xpcju`, `ato_xp112`, `ato_xp765`, `ato_xpsusp`, `ato_xphte`, `ato_xpacopar`, `ato_xpacopad` (excluindo parcial/extrajudicial/descumprimento), `ato_xp434`, `ato_xpdocrda`, `ato_xpcobf`, `ato_xpperurg`, `ato_xpatr5`, `ato_xp185`, `ato_xptema75`, `ato_xpsisin`, `ato_xp2dc`, `ato_xpargos`, `ato_xpserp`, `ato_xprena`, `ato_xp836`.

---

## 5. Espelhamento no RoboPJE (`RoboPJE/src/robo/peticao/`, v2.5.28)

O catálogo em `regras-catalogo.ts` possui **105 regras**. Na UI do modal (`modal-ui.ts`), as 5 abas/tags (`apagar`, `pericias`, `recurso`, `diretos`, `analise`) são mantidas **apenas como filtro visual**. No motor de execução (`coletor-executor.ts`), a lógica é unificada em **2 papéis reais**:
- **`execucao_direta`** (`pericias`, `recurso`, `diretos`, `analise`, `personalizada` que não sejam somente-apagar): avaliadas na **ordem exata do catálogo** por petição e executadas independentemente na ordem das petições do processo, com deduplicação de ações e `anexarNaMinuta` para 2º+ ato judicial.
- **`apagar`** (grupo `apagar` ou regras cuja única ação seja `Apagar`, como `pet_analise_quesitos_apagar`): executam por último e são suprimidas se `teveAcaoSuperior === true` (inclusive quando outra petição casou regra ignorar prioritária como `pet_rec_emb_decl` ou `pet_analise_contraminuta_ai`).

### 5.1 Diferenças/Assimetrias Conhecidas (Python vs RoboPJE)
1. **Recurso Ordinário:** Python (`executar_recurso_ordinario`) consulta partes com adv/PJDP, movimento de improcedência, 1ª página do PDF (adv comum) e expedientes de sentença vencidos via API; RoboPJE ainda tem `pet_rec_ro_rte` / `pet_rec_ro_rda` simples por polo.
2. **Pedido de IDPJ sem anexo:** Python (`executar_pedido_idpj_ou_jucesp`) consulta API de anexos e desvia para `ato_jucesp` se confirmado sem anexo; RoboPJE (`pet_analise_pedido_idpj`) vai direto para `IDPJ Geral` (a verificação sem JUCESP fica em `pet_dir_idpj_sem_jucesp` por texto).
3. **Penhora no rosto dos autos:** RoboPJE distingue `pet_analise_rosto_oficio` (`xprosto`) vs `pet_analise_penhora_rosto` (`ato_penh_rosto`); Python hoje direciona tudo para `ato_penh_rosto`.
4. **Tooltips de regras no RoboPJE (implementado em `v2.5.23`):**
   - `RegraPeticao` (`regras-motor.ts`) e `RegraPeticaoUsuario` (`coletor-executor.ts`) suportam `tooltip?: string`, com herança automática do catálogo padrão para usuários que já tinham regras salvas no `localStorage`.
   - `modal-ui.ts` exibe o tooltip no hover da linha/título (`ℹ️`) e oferece campo editável no sub-modal de edição/criação.
   - Todas as 105 regras em `regras-catalogo.ts` já possuem tooltip preenchido e o teste em `RoboPJE/tests/robo-regras.test.ts` falha no `npm run check` caso alguma regra nova fique sem tooltip.
   - **Padrão obrigatório ao adicionar/editar regras no RoboPJE:** preencher/atualizar `tooltip` em linguagem clara e sucinta explicando **quando dispara e o que executa**.
5. **Publicação obrigatória em `RoboPJE/`:** sempre fazer bump em `RoboPJE/package.json`, validar com `npm run check` (`TEMP`/`TMP` em `RoboPJE/.scratch/tmp` se `esbuild` bloquear `%TEMP%`), commitar (sem `dist/`), `git push origin main`, e criar/enviar tag `vX.Y.Z` para disparar o GitHub Release.

---

## 6. Matriz de Conflitos Semânticos Já Resolvidos e Zonas Sensíveis

| Conflito / Armadilha | Causa Raiz | Solução Aplicada |
|---|---|---|
| **Ementa jurisprudencial de acordo atropelando Pedido de Teimosinha** | Regra de descumprimento de acordo capturava palavras em julgado citado no pedido de teimosinha | `_eh_pedido_teimosinha` promovida **acima** de descumprimento de acordo e protegida por negativa de `_RE_ACORDO_REAL` (commit RoboPJE `2e0439a`) |
| **Menção incidental a `infojud` atropelando Pedido de IDPJ** | Regra ampla de `infojud` rodava antes ou sem proximidade de verbo de pedido | `_eh_pedido_idpj` promovida acima de convênios; `infojud` passou a exigir `_termo_proximo(..., _PARTICULAS_PEDIDO_INFOJUD, max_dist=200)` (commit RoboPJE `8e1d761`) |
| **Pedido de IDPJ capturando Contestação/Impugnação de IDPJ** | Ambos citam "desconsideração da personalidade jurídica" | `_eh_contestacao_idpj` avaliada **antes** de `_eh_pedido_idpj`, e `_eh_pedido_idpj` exige `polo == ativo` e exclui contestação (commit RoboPJE `002f6aa`) |
| **Substring `"uber"` casando dentro de palavras (ex.: "exuberante", "Uberlândia")** | Substring simples sem fronteira de palavra | Troca para regex com word boundary `\b(?:plataformas digitais\|uber\|ifood)\b` (commit RoboPJE `002f6aa`) |
| **Contraminuta de Agravo de Instrumento disparando regra errada na análise** | Caía no bucket `analise` e casava termos internos do mérito | `_RE_CONTRAMINUTA_AI` promovida no topo da análise retornando `None` (depende de prazo) (commit RoboPJE `98a7fce`) |
| **Quesitos confundidos com Impugnação/Esclarecimentos ao laudo** | Ambas citam "quesitos" no texto | `_eh_peticao_quesitos` exclui expressamente `'impugnacao ao laudo'` e `'esclarecimentos ao laudo'`; diferencia com vs sem assistente técnico (commit RoboPJE `ead37e7`) |
| **Substring genérica em `desc` (`comprovante\|deposito\|pagamento\|guia`)** | Regra #41 em `_regras` é ampla e roda antes do fallback `analise` | **Zona sensível:** qualquer petição cuja descrição contenha "pagamento"/"guia" (ex.: pedido de parcelamento/dilação de pagamento ou descumprimento) pode cair em `Bruna Liberacao` antes de chegar à análise textual. Vigiar sempre. |
| **Regras de `apagar` com termos amplos (`contestacao`, `aguardando cumprimento de acordo`)** | Rodam nos itens #2–#11 de `_regras`, antes de `diretos`/`analise` | **Zona sensível:** só escapam exceções explicitadas (ex.: `descumprimento`/`inadimplemento` na tarefa de acordo). |

---

## 7. Registro Evolutivo (Changelog de Refinamentos)

| Data | Processo / Origem | Diagnóstico / Conflito | Ajuste Aplicado (Python + RoboPJE) |
|---|---|---|---|
| 2026-12-06 | `buscador_padroes` (90d) | Cobertura inicial de padrões recorrentes | Publicados 29 modelos `xp*` (`modelos_novos_pje.json`) e criados wrappers + triagem complementar (`ba3d40e`) |
| 2026-12-15 | Refinamentos em produção | Conflitos IDPJ × INFOJUD, Contestação IDPJ, Contraminuta AI, Teimosinha × ementa de acordo, Uber `\b`, Habilitação limpa DOM, Quesitos c/ e s/ assistente | Atualizados `fluxos/peticao/regras_execucao.py` + `helpers.py` e `RoboPJE` (`8e1d761`..`ead37e7`, `v2.5.21`) |
| 2026-12-16 | Setup inicial do fluxo de refinamento | Criação da base viva unificada + tooltips em todas as 105 regras do RoboPJE + skill `/refinar-peticao` com camada de inspeção real | Criados `docs/PETICAO_REGRAS_REFERENCIA.md`, `.agents/skills/refinar-peticao/SKILL.md` e `scripts/inspecionar_peticao.py`; publicado RoboPJE `v2.5.23` com `tooltip` em 105/105 regras + guarda automatizada no `vitest` |
| 2026-12-16 | Remodularização arquitetural (Python + RoboPJE) | Divisão artificial de `pericias`/`recurso`/`diretos` causava reaberturas do mesmo processo e ordenação divergente | Python: unificados sob `execucao_direta` + `PETOrquestrador` agrupado por processo (abre 1x/proc); RoboPJE (`v2.5.24`): motor unificado `execucao_direta` vs `apagar` preservando abas visuais na UI e ordem exata do catálogo |
| 2026-12-16 | Esclarecimentos periciais em Conhecimento | Diferenciar esclarecimentos periciais em Conhecimento pelo tipo de audiência designada | Python: criado `ato_encerra` (`Despacho`, 2d, intima todos, sem perito, sem PEC, modelo `encerrada a i`) + `executar_esclarecimentos_conhecimento` (`julgamento`/`encerramento` → `ato_encerra`; `ordinario`/`sumarissimo`/`instrucao` → `ato_esc`); RoboPJE (`v2.5.28`): novo campo `audiencia_designada_tipo` + `pet_pericia_escl_encerra` atualizado com tooltip |
| 2026-12-16 | `1001179-87.2026.5.02.0703` (Apresentação de Cálculos) | `contesta_calc` falhava ao ler despacho via DOM em VT Headless, lia chave inexistente `dados['partes']`, importava `..atos.wrappers` quebrado e não fazia fallback `ato_respcalc` | Migrado `contesta_calc` (`fluxos/peticao/helpers/helpers.py`) para API-first (`timeline` + `/html`/`/conteudo` + `client.partes`), import corrigido (`atos.wrappers_ato`) e fallback `ato_respcalc` em paridade com RoboPJE (`pet_dir_calc_*`) |
| 2026-12-16 | Auditoria API-first completa do fluxo Petição (`pw.py`) | 17 falhas em `def_quesitos` (DOM), falhas DOM em `agravo_peticao`/`checar_habilitacao`, 10+ falhas de petições HTML em `extrair_texto_peticao_via_api` e 4 cópias duplicadas de extração `pdfplumber`/timeline/partes | Criado `fluxos/peticao/api/contexto_api.py` centralizando `(client, id_proc)`, extração HTML/PDF, timeline de atos, partes/advogados/peritos e execução de wrappers; migrados `helpers/helpers.py`, `runtime_pet.py` e `regras_execucao.py` para 100% API-first |
| 2026-12-16 | Robustez de leitura + OCR em `analise_pet` (paridade com Triagem/Bianca) | `analise_pet` não tinha OCR para PDFs escaneados, não filtrava carimbo de assinatura PJe, não decodificava `conteudoBase64` nem lia anexos de petições folha-de-rosto (e `fitz`/PyMuPDF não está instalado neste ambiente) | `fluxos/peticao/api/contexto_api.py` e `runtime_pet.py` atualizados com cascata completa (`/html` → `/conteudo` PDF+OCR/JSON/base64 → `documento_por_id` → `obter_texto_documento`), filtro `remover_artefatos_pje`, OCR seletivo via `fitz`/`pypdfium2` + Tesseract (`PDF24` + `TESSDATA_PREFIX`/`por.traineddata`, até 6 págs) e leitura de até 2 anexos quando petição principal tem < 120 chars úteis |
| 2026-12-16 | Desativada criação de GIGS `pet - apagar` e `Analise - sem filtro reconhecido` (Python + RoboPJE `v2.5.30`) + limpador API-only | Evitar marcação de GIGS de apagar/sem filtro no fluxo Petição mantendo a separação intacta, além de limpar os já criados | Adicionado fluxo `O` (`limpar-gigs-peticao`) em `pw.py`/`x.py`; removida criação dos GIGS em `regras_execucao.py`, `runtime_pet.py`, `helpers.py` (bucket `apagar` não abre processo nem marca GIGS) e no RoboPJE (`regras-catalogo.ts` com `acoes: []` nas 12 regras de apagar + bloqueio de `btnGigs('Apagar')` no `coletor-executor.ts`) |
| 2026-12-16 | Refinamento da regra de `ato_ceju` (`Interesse CEJUSC`) na Habilitação (`1001943-73.2026.5.02.0703`, Python + RoboPJE `v2.5.31`) | `checar_habilitacao` e `pet_dir_hab_cejusc` exigiam erroneamente presença de `Ata de Audiência` na timeline | Corrigido para: Conhecimento + todas as reclamadas com advogado/procuradoria + sem ata de audiência + sem despacho `Interesse CEJUSC` anterior + audiência designada >= 30 dias corridos (acumulando com GIGS `Hab Adv Div` / `Hab Exclusao` / `Hab Div+Excl` quando cabível); adicionados campos `partes_todos_reus_tem_adv` e `audiencia_designada_dias` no RoboPJE e `"modeloDocumento"` em `contexto_api.py` |
| 2026-12-16 | Núcleo contextual de PEDIDO + trava SISBAJUD `< 60d` (`1000235-44.2015.5.02.0712`, Python + RoboPJE `v2.5.32`) | Petição `506639939` (suspensão temporária do SISBAJUD + penhora continuada de 30% de recebíveis Uber) disparava Teimosinha por menção solta no texto e não verificava SISBAJUD recente (`< 60d`) | Introduzido isolamento da seção de pedidos (`_extrair_bloco_pedidos` / campo `texto_pedidos`) + proximidade verbo-objeto + bloqueio de suspensão/cancelamento/histórico em Teimosinha, Descumprimento de Acordo, Uber/Plataformas (exclui penhora de recebíveis) e Convênios; adicionada trava `< 60 dias` (`obter_dias_ultimo_sisbajud_api` / `tl_ultimo_sisbajud_dias`) direcionando pedido real de Teimosinha recente para `ato_menos1ano` (Python) / botão `1ano` (RoboPJE) |
| 2026-12-16 | Penhora no rosto já deferida / comprovação de protocolo de ofício → GIGS `1,,xs sob 6` + `ato_180` (`x180`) / `Rosto sob` (`1001140-95.2023.5.02.0703`, Python + RoboPJE `v2.5.34`) | Petição comprovando protocolo de ofício de penhora no rosto disparava novo deferimento (`ato_penh_rosto` / `Penhora Rosto`) | Adicionados `_eh_comprovacao_protocolo_rosto`, `processo_ja_tem_penhora_rosto_api` e `executar_penhora_rosto_ou_sobrest` (GIGS `1,,xs sob 6` + `ato_180` / `x180`) no Python, e `pet_analise_rosto_sobrest_protocolo` + `pet_analise_rosto_sobrest_ja_deferida` (`mod_gigs_xs_sob_6` + `Rosto sob` / `x180`) antes de `pet_analise_rosto_oficio`/`pet_analise_penhora_rosto` no RoboPJE |
| 2026-12-16 | Nova regra Custas + Liquidação + despacho anterior de extinção de acordo → `ato_extiacordo` (`extacor`) / `ExtiAcordo` (`1001927-56.2025.5.02.0703`, Python + RoboPJE `v2.5.35`) | Juntada de comprovante de recolhimento de custas em Liquidação após despacho "conclusos para extinção do feito" caía em sem filtro reconhecido (e `/html` de despachos assinados retornava JSON com `certchain` em vez de `modeloDocumento`) | Corrigido parse JSON em `/html` de `contexto_api.py`; criado `ato_extiacordo` (`extacor`, prazo 8, mov `(196),(7635)`) em `wrappers_ato.py`, `ultimo_despacho_fala_extincao_acordo_api` e `executar_custas_exti_acordo` no Python; criadas `pet_dir_custas_exti_acordo` e `pet_analise_custas_exti_acordo` (`btnDesp('ExtiAcordo')`) no RoboPJE |
| 2026-12-17 | Ratificação de acordo → apenas Sentença de homologação (`ato_xpacopad` / `Acordo padrão`, ou `ato_de_hte` / `'de hte'` quando classe `HTE`) e supressão de `ato_ratificar_acordo` (`1002146-69.2025.5.02.0703`, Python + RoboPJE `v2.5.37`) | Quando havia `Acordo` + `Manifestação` de ratificação no mesmo processo, executava Despacho `ato_ratificar_acordo` e anexava Sentença `xpacopad` dentro do Despacho; em processos classe `HTE` o modelo deve ser `'de hte'` | Criados `ato_de_hte` (`Sentença`, modelo `'de hte'`), `eh_processo_hte_api` e `executar_homologacao_acordo_ou_hte` no Python; adicionados campo `classe_judicial`, ação `mod_sentenca_de_hte` e regras `pet_dir_ratificacao_acordo_hte`/`pet_analise_acordo_padrao_hte` no RoboPJE; mantida supressão de `ato_ratificar_acordo`/`pet_dir_acordo_ratificar` |
| 2026-12-17 | Núcleo de pedido de convênios (ressalva/já deferido) + Comprovação de protocolo de ofício comum → `ato_ag_oficio30` (`por trinta dias`, 30d, sem `x180`) (`1001235-38.2017.5.02.0703`, Python + RoboPJE `v2.5.39`) | Petição `506468863` (comprovação de protocolo de ofício ao DETRAN pedindo para aguardar resposta, com ressalva `"sem prejuízo do regular cumprimento ... CENSEC, já deferidas"`) ainda disparava `ato_censec` (`xs censec`) | Ampliado `_RE_NEGACAO_CONVENIO_GERAL` (e `nao_contem_proximo` nas 6 regras de convênios no RoboPJE) para bloquear `"sem prejuízo"` e `"já deferid*/determinad*/expedid*"`; criados `_eh_comprovacao_protocolo_oficio_aguardar` → `ato_ag_oficio30` no Python e `pet_analise_oficio_protocolo_aguardar` → `mod_despacho_ag_oficio30` (`Despacho`, `'por trinta dias'`, 30d, sem `x180`, excluindo penhora no rosto) no RoboPJE |
| 2026-12-17 | Auditoria de pesquisas patrimoniais na timeline + prazos configuráveis + relatório tagueado incremental pós-Vistos (`1000828-56.2022.5.02.0703`, Python + RoboPJE `v2.5.43`) | Pedidos de convênios/pesquisas patrimoniais não auditavam a timeline antes de deferir/indeferir, nem agrupavam dinamicamente ARGOS/convênios, indeferimento de bloqueio de chave PIX via SISBAJUD, cláusula residual e regra condicional dos 8 dias | Criados `fluxos/peticao/auditoria_pesquisas.py` (Python) e `RoboPJE/src/robo/peticao/auditoria-pesquisas.ts` (RoboPJE), expandindo `check.ts` para certidões de devolução/anexos/avulsos; prazos padrão INFOJUD/RENAJUD/ARISP-ONR = 365d, SISBAJUD/Teimosinha = 180d, demais = única vez (`ato_ja_realizados` / `ja realizados`); composição dinâmica pós-Vistos agrupando relatório tagueado incremental + trecho ARGOS adaptado + CCS/CENSEC/SERPJUD/SNIPER + indeferimento contextual de bloqueio de chave PIX via SISBAJUD + parágrafos de indeferimento + cláusula residual (`Demais requerimentos poderão ser reiterados caso infrutífera(s) a(s) medida(s).`) quando há deferido e sobram outros requerimentos + linha de indicação de meios em 8 dias exclusivamente quando nada for deferido; editor **"🔍 Pesquisas & Prazos"** em `modal-ui.ts` |
| 2026-12-17 | Aditamento à inicial em Conhecimento sem reclamada com advogado → `ato_inicialsub` (`aditamento - a`, Despacho, 2d, reclamante) (`1002338-65.2026.5.02.0703`, Python + RoboPJE `v2.5.45`) | Petição `506539751` (`Tipo: Manifestação`, `Descrição: Aditamento da Petição Inicial`, reclamada sem advogado) caía em `nenhuma acao` e a regra anterior só olhava `tipo` sem checar se havia reclamada com advogado | Python: criado `ato_inicialsub` (`Despacho`, `prazo=2`, `marcar_primeiro_destinatario=True`, `modelo_nome='aditamento - a'`) em `wrappers_ato.py`, `alguma_reclamada_tem_adv_api` e `executar_aditamento_conhecimento` em `regras_execucao.py` (cobrindo `tipo`, `desc` e fallback textual em Conhecimento); RoboPJE (`v2.5.45`): criados `mod_despacho_inicialsub` (prazo 2d), `pet_dir_aditamento_sem_adv` e `pet_analise_aditamento_sem_adv` (com `partes_reu_tem_adv = nao`) + atualização de `pet_dir_aditamento` (`partes_reu_tem_adv = sim`) |
| 2026-12-17 | Desvio pré-auditoria por IDPJ em curso (execução suspensa) → `ato_idpjsusp` (`idpjsusp`, Despacho, autor, 5d) (`1000242-14.2025.5.02.0703`, Python + RoboPJE `v2.5.48`) | Petição `506616812` (`Manifestação Teimosinha`) pedia renovação de pesquisas após arresto cautelar negativo de IDPJ instaurado na Decisão `1961ce3`, sem sentença de IDPJ / trânsito em julgado — deferia Teimosinha indevidamente | Python: criado `ato_idpjsusp` (`Despacho`, autor, 5d, modelo `'idpjsusp'`) em `wrappers_ato.py` e `verificar_idpj_suspende_execucao_api` em `auditoria_pesquisas.py` (desviando antes da auditoria quando há decisão instaurando IDPJ sem sentença posterior ou com prazo de sentença ainda em aberto); RoboPJE (`v2.5.48`): criados `verificarIdpjSuspendeExecucao`, `mod_despacho_idpjsusp`, desvio no topo de `mod_auditoria_pesquisas_patrimoniais` e migração de `pet_dir_teimosinha*` para o módulo auditado |
| 2026-12-17 | Apresentação de dados de Espólio / Inventário / Certidão de Testamento → skip explícito (`None` / `acoes: []`, sem disparar `CENSEC`) (`1001195-41.2026.5.02.0703`, Python + RoboPJE `v2.5.52`) | Petição `506705127` (apresentação de dados de inventário/inventariante/meação do Espólio) mencionava `"CENSEC"` na certidão de inexistência de testamento (RCTO/Colégio Notarial) e disparava `ato_censec` no log anterior | Python: adicionados `_RE_ESPOLIO_TERMO` + `_RE_ESPOLIO_CONTEXTO_DADOS` no topo de `_detectar_acao_analise` (`regras_execucao.py`) retornando `None` (skip) e bloqueio de contexto de testamento/RCTO/Colégio Notarial em `auditoria_pesquisas.py`; RoboPJE (`v2.5.52`): criada `pet_analise_espolio_dados_skip` (`acoes: []`, com `tooltip`) em `regras-catalogo.ts` + migração `CHAVE_MIG_ESPOLIO_SKIP_V1` em `coletor-executor.ts` + bloqueio em `auditoria-pesquisas.ts` |
| 2026-12-17 | Comprovante de pagamento direto de acordo vs. depósito judicial + Ata/ato anterior de acordo em Execução/Liquidação → `ato_extiacordo` (`extacor`) / `ExtiAcordo` (`1001876-11.2026.5.02.0703`, Python + RoboPJE `v2.5.40`) | Petição `506603891` (comprovante de pagamento direto de acordo em Execução após Ata de Audiência do CEJUSC homologando o acordo) caía em `GIGS Bruna Liberacao` em vez de sentença de extinção de acordo (`ato_extiacordo`), e a regra anterior só aceitava `Liquidação` + custas + `Despacho` | Criado `ato_anterior_eh_acordo_ou_extincao_api` (inclui `Ata da Audiência`, `Sentença`, `Despacho` e `Decisão`) em `contexto_api.py`; diferenciados pagamento direto do acordo vs. depósito judicial (`_RE_DEPOSITO_JUDICIAL`, `_eh_comprovante_direto_acordo`, `executar_comprovante_acordo_exti`) em `regras_execucao.py` para Execução e Liquidação; no RoboPJE (`v2.5.40`), adicionado suporte a `atoTipo: 'ata'` em `coletor-executor.ts`, criadas `pet_dir_comprovante_acordo_exti` e `pet_analise_comprovante_acordo_exti` (antes de Liberação) e expandidas `pet_dir_custas_exti_acordo`/`pet_analise_custas_exti_acordo` para Execução/Liquidação + Ata de acordo |
| 2026-12-17 | Contrarrazões → `ignorar` / skip imediato sem análise de conteúdo (`1000104-13.2026.5.02.0703`, Python + RoboPJE `v2.5.47`) | Petição `506645996` (`Contrarrazões`) caía no fallback `analise` e disparava `acordo_descump_ou_iniciar_exec` ao ler a síntese da sentença recorrida (*"multa pelo descumprimento do acordo"*) | Adicionada regra `ignorar` para `contrarrazoes`/`contra-razoes`/`contra razoes` (tipo/desc) na precedência máxima de `_regras` + guarda `_RE_CONTRARRAZOES_PECA` no topo de `_detectar_acao_analise` no Python; espelhado no RoboPJE (`v2.5.47`) com `pet_rec_contrarrazoes` (logo abaixo de `pet_rec_emb_decl`) e `pet_analise_contrarrazoes` (`acoes: []`) |
| 2026-12-17 | Manifestação sobre esclarecimentos periciais → skip (`ignorar`) + Justificativa de ausência exige Ata de Audiência com arquivamento (`1000895-79.2026.5.02.0703`, Python + RoboPJE `v2.5.49`) | Petição `506757547` (*Manifestação sobre esclarecimentos periciais*) citava `"atestado médico"` em perícia psiquiátrica e disparava `ato_justif_aus` indevidamente | Criado skip de manifestação sobre esclarecimentos periciais (parte) na Camada 1 (`_RE_MANIF_ESCL_PERICIAIS_DESC`) e guarda textual (`_RE_MANIF_ESCL_PERICIAIS_TEXTO`), além de `ata_anterior_tem_arquivamento_api` + `_eh_justificativa_ausencia` + `executar_justificativa_ausencia` no Python; espelhado no RoboPJE (`v2.5.49`) com `pet_manif_escl_periciais`, `pet_analise_manif_escl_periciais` (`acoes: []`) e `pet_analise_justif_ausencia` exigindo `tl_ultimo_ato_texto` (`atoTipo: 'ata'`) com arquivamento |
| 2026-12-17 | Dilação de prazo para Obrigação de Fazer (baixa CTPS / guias) → `ato_xpdil` / `Dilação curta` (`xpdil`) sem disparar `Obrig. cumprida` (`1001627-60.2026.5.02.0703`, Python + RoboPJE `v2.5.53`) | Petição `506408344` (*"pedido de dilação do prazo por mais 10 dias, para o cumprimento da obrigação de fazer"*) caía em `ato_xpcobf` / `pet_dir_obrig_cumprida` (`Obrig. cumprida`) em vez de deferir a dilação de prazo | Python: bloco de dilação passou a aceitar `(?:dilacao\|prorrogacao)\s+(?:de\|do)\s+prazo` e direcionar dilação de OBF/CTPS/guias para `ato_xpdil`, com exclusão de `dilacao`/`prorrogacao` em `ato_xpcobf`; RoboPJE (`v2.5.53`): `pet_dir_obrig_cumprida` exclui `dilacao`/`prorrogacao` e `pet_analise_dilacao_curta` cobre dilação de OBF/CTPS/guias → `Dilação curta` (`xpdil`) |
| 2026-12-17 | Núcleo semântico de Réplica / Impugnação à defesa / Razões Finais disfarçadas (Conhecimento + Ata de julgamento) → `apagar` sem ação (`1002052-87.2026.5.02.0703`, Python + RoboPJE `v2.5.56`) | Peças protocoladas como `Impugnação` ou `Manifestação` que no mérito são réplica/impugnação à defesa ou razões finais/memoriais após ata designando julgamento caíam em análise sem reconhecimento | Python: criados `ata_anterior_designa_julgamento_api` (`contexto_api.py`), `_eh_replica_ou_razoes_finais_texto` e `executar_replica_ou_razoes_finais_apagar` (`regras_execucao.py`); RoboPJE (`v2.5.56`): criada `pet_analise_replica_razoes_apagar` (`acoes: []`, `fase=conhecimento`, `tl_ultimo_ato_texto` com `atoTipo: 'ata'` designando julgamento/instrução encerrada + núcleo semântico de réplica/razões finais) |
| 2026-12-17 | Impugnação de cálculos em Liquidação com múltiplas reclamadas (adv/PJDP) após despacho de contestar cálculos → `ato_concor` / `Concordar` se todas manifestaram, senão `apagar` (`1001604-23.2023.5.02.0056`, Python + RoboPJE `v2.5.58`) | `_cond_impugnacao_liq` / `pet_dir_impugnacao_liq` só atendiam processos com 1 réu com advogado e não checavam se todas as reclamadas com advogado/PJDP já haviam se manifestado após o despacho de intimação para contestar cálculos | Python: criados `avaliar_impugnacao_calculos_reclamadas_api` (`contexto_api.py`), `_eh_impugnacao_calculos_liq` e `executar_impugnacao_calculos_liq` (`regras_execucao.py`); RoboPJE (`v2.5.58`): adicionado campo `tl_todas_reclamadas_manifestaram` em `regras-motor.ts`/`coletor-executor.ts` e regras `pet_dir_impugnacao_calc_todas_reus` (`Concordar`) + `pet_dir_impugnacao_calc_falta_reu_apagar` (`acoes: []`) |
| 2026-12-17 | Liberação estrita (somente comprovante de depósito judicial + comando anterior de pagamento) + Inversão de polo na Auditoria de Pesquisas (`1001455-89.2024.5.02.0703`, Python + RoboPJE `v2.5.61`) | Dados bancários e menção a valores bloqueados não ensejam Liberação; Liberação exige comprovante de depósito judicial + ato anterior determinando pagamento/homologação de cálculos/valor remanescente; em execuções com polo invertido (reclamada executando reclamante), o texto do despacho agrupado citava `"das executadas"` | Python: `ato_anterior_determina_pagamento_api` (`contexto_api.py`), `_eh_comprovante_deposito_judicial_liberacao` + `executar_liberacao_comprovante_deposito` (`regras_execucao.py`), e `detectar_inversao_polo_execucao` + adaptação de texto em `auditoria_pesquisas.py`; RoboPJE (`v2.5.61`): `pet_dir_comprovante`/`pet_analise_comprovante_exec` exigindo depósito judicial + ato anterior de pagamento (excluindo dados bancários/bloqueios) e `detectarInversaoPoloExecucao` + ajuste textual em `auditoria-pesquisas.ts`/`coletor-executor.ts` |
| 2026-12-17 | Regra Teimosinha (`plano_acao = 'teim'` + GIGS `1,,xs teimosinha`) passa a gerar também GIGS `1,,xs sigilo` (Python + RoboPJE `v2.5.59`) | Deferimento de Teimosinha criava apenas `1,,xs teimosinha` + `ato_teim`/`Teim`, exigindo lançamento manual do GIGS de sigilo | Python: adicionado `gigs_extras=('xs sigilo',)` em `auditoria_pesquisas.py` (`plano_acao='teim'`) e `criar_gigs(driver, '1', '', 'xs sigilo')` em `regras_execucao.py` (`executar_teimosinha_ou_menos1ano`); RoboPJE (`v2.5.59`): adicionado `gigsExtras: ['xs sigilo']` em `auditoria-pesquisas.ts`, loop de criação em `coletor-executor.ts`, tooltips atualizados em `regras-catalogo.ts` e teste em `auditoria-pesquisas.test.ts` |
| 2026-12-17 | Regra SNIPER (`plano_acao = 'sniper'` + GIGS `1,,xs sniper`) passa a gerar também GIGS `1,,xs sigilo` (Python + RoboPJE `v2.5.60`) | Deferimento de SNIPER criava apenas `1,,xs sniper` + `ato_sniper`/`Def SNIPER`, exigindo lançamento manual do GIGS de sigilo | Python: adicionado `gigs_extras=('xs sigilo',)` em `auditoria_pesquisas.py` (`plano_acao='sniper'`) e `_gigs('1', '', 'xs sigilo')` em `regras_execucao.py`; RoboPJE (`v2.5.60`): adicionado `gigsExtras: ['xs sigilo']` em `auditoria-pesquisas.ts`, tooltip atualizado em `regras-catalogo.ts` e teste em `auditoria-pesquisas.test.ts` |
| 2026-12-17 | Correção IDPJ temporal + Penhora concreta de veículos + Deferimento combinado em 3 grupos + GIGS individuais (`1000951-49.2025.5.02.0703`, Python + RoboPJE `v2.5.63`) | IDPJ julgado em 06/2026 disparava `idpjsusp` por expediente alheio posterior; restrição total/penhora de veículos com placas era confundida com reiteração de RENAJUD (`< 365d`); múltiplas pesquisas deferidas repetiam cláusula de sigilo/30d e geravam único GIGS `xs cumprir` | Python (`fluxos/peticao/auditoria_pesquisas.py`) e RoboPJE (`src/robo/peticao/auditoria-pesquisas.ts` + `coletor-executor.ts`, `v2.5.63`): checagem IDPJ passou a ler movimentos da timeline (`procedente`/`improcedente` do incidente), usar a data do julgamento como referência e jamais acusar prazo aberto após `> 30d` sem expediente direto; pedido de penhora/restrição concreta de veículos (com placas, ignorando placa anterior/antiga) separado da repetição de RENAJUD e deferível com texto oficial quando há RENAJUD anterior; deferimento combinado em 3 grupos (ARGOS + complementares + penhora de veículo) sem repetir cláusula de sigilo/30d, indeferindo penhora de imóvel com cláusula de reiteração; GIGS individuais gerados separadamente para cada medida deferida (`xs sniper`, `xs penhora veiculo`, `xs teimosinha`, `xs infojud`, `xs renajud`, `xs arisp`, `xs ccs`, `xs censec`, `xs serp`, etc. + `xs sigilo` quando `sisbajud`/`sniper`) |
| 2026-12-17 | Juntada de ficha JUCESP / retificação do polo de IDPJ após despacho determinando ficha simplificada (`1000249-40.2024.5.02.0703`, Python + RoboPJE `v2.5.70`) | Petição `506753326` (*Manifestação - Jucesp e retificação do polo IDPJ*, com 2 anexos de ficha JUCESP e indicação de sócio suscitado) não casava `_eh_pedido_idpj` porque pedia retificação/readequação do polo em cumprimento ao 2º despacho anterior (`505558644`, ID `9bdb179`) que determinava apresentar ficha JUCESP simplificada | Python: criados `despacho_anterior_pede_ficha_jucesp_api` (lê até 3 últimos despachos/decisões) em `contexto_api.py` e `_eh_juntada_jucesp_idpj` + `executar_juntada_jucesp_idpj` em `regras_execucao.py` (confirma despacho anterior de ficha JUCESP/simplificada e executa `executar_pedido_idpj_ou_jucesp` → `ato_idpjgeral`); RoboPJE (`v2.5.70`): criada regra `pet_analise_juntada_jucesp_idpj` (`tl_ultimo_ato_texto` com `atoTipo: 'despacho'`, `ultimosAtos: 3`) → `IDPJ Geral`, com tooltip e teste em `robo-regras.test.ts` |
| 2026-12-17 | Penhora de > 3 veículos (especificar 03 veículos) + Agrupamento de pesquisas por certidão pai no relatório (`1001155-34.2024.5.02.0055`, Python + RoboPJE `v2.5.71`) | Petição `506524115` pedia penhora de 8 veículos indicados no RENAJUD (`6eb82e5`) e o relatório listava IDs individuais de anexos em vez do ID da certidão de pesquisa pai (`a05b807`), além de tratar `penhora dos oito veículos` como reiteração de RENAJUD | Python (`fluxos/peticao/auditoria_pesquisas.py`) e RoboPJE (`src/robo/peticao/auditoria-pesquisas.ts`, `v2.5.71`): anexos de certidão de pesquisa/devolução herdam o ID e a data da certidão pai (`eh_certidao_pesquisa`) e são agrupados numa única linha (`SISBAJUD, RENAJUD, ARISP, INFOJUD - certidão ID <uid> - <data>`); regex de penhora de veículos passou a aceitar quantificadores (numeral/extenso) e `extrair_qtd_veiculos_penhora` detecta `> 3` veículos emitindo `"Especifique o exequente, inicialmente, 03 (três) veículos para penhora, com a devida qualificação de endereço. Poderá indicar mais, se o total de localidades não ultrapassar três."` sem gerar GIGS `xs penhora veiculo`; filtradas menções a ARISP (penhora de imóvel já indicado) e INFOJUD (fundamento em e-Financeira já juntada) |
| 2026-12-17 | Regra de Contrarrazões em Conhecimento → Remessa 2º Grau via API quando completas, senão apagar (Python + RoboPJE `v2.5.75`) | Contrarrazões em Conhecimento eram sempre ignoradas; precisava verificar sentença + decisão de admissibilidade de RO (`rcte`/`rcda`/`ambas`) e contrarrazões de todas as partes obrigadas (reclamante e/ou todas as reclamadas com advogado + PJDP) para executar Remessa 2º Grau (cancelar audiências marcadas + fechar expedientes em aberto + transitar para `Remeter ao 2o Grau`) | Python: criados `classificar_decisao_admissibilidade_ro`, `avaliar_contrarrazoes_ro_api` e `preparar_remessa_segundo_grau_api` em `fluxos/peticao/api/contexto_api.py` + `executar_contrarrazoes_conhecimento` em `regras_execucao.py` (Camada 1 e Camada 2); RoboPJE (`v2.5.75`): adicionados campo `tl_contrarrazoes_pronta_remessa`, módulo `mod_remessa_2_grau` (`prepararRemessaSegundoGrau`), regras `pet_rec_contrarrazoes_remessa` e `pet_analise_contrarrazoes_remessa` (com tooltips e migração única `CHAVE_MIG_CONTRARRAZOES_REMESSA_V1`) + testes em `robo-regras.test.ts` |
| 2026-12-17 | Registro automático de Custas na tarefa `Aguardando cumprimento de acordo` (462) + `ExtiAcordo` condicional + bloqueio anti-Liberação (`1000551-98.2026.5.02.0703`, Python + RoboPJE `v2.5.81`/`v2.5.82`) | Na tarefa `Aguardando cumprimento de acordo` (462), a regra `apagar` engolia petições de custas de acordo, e na Camada 2 (`analise`) `comprovante_deposito_judicial_liberacao` / `pet_analise_comprovante_exec` rodava antes de `custas_exti_acordo` marcando Liberação em comprovante de recolhimento de custas | Python: adicionado `registrar_custas_acordo_api` em `fluxos/peticao/api/contexto_api.py` (transita para tarefa `462`, `PUT /tarefas/462/`, `PATCH /acordos/id/{id}/obrigacoespagar/cumprimento?codigoAcordoJudicialTipo=A` marcando apenas Custas como `cumprida=True` + `PATCH /obrigacoesfazer/cumprimento`), exceção `'custas'` em `apagar`, precedência de `_eh_juntada_custas` antes de Liberação e exclusão de custas em `_eh_comprovante_deposito_judicial_liberacao` (`regras_execucao.py`); RoboPJE (`v2.5.81`/`v2.5.82`): criado `src/pje-api/acordo.ts` (`registrarCustasAcordo`), handler `mod_custas_acordo_exti` em `coletor-executor.ts`, exceção `custas` em `pet_apagar_aguard_acordo` e `pet_dir_comprovante`, promoção de `pet_analise_custas_exti_acordo` antes de `pet_analise_comprovante_exec` (que agora exclui recolhimento/pagamento/guia de custas) e testes em `robo-regras.test.ts` |
