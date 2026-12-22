---
name: refinar-peticao
description: >-
  Refina regras do fluxo Petição em paralelo no PJePlus Python (fluxos/peticao/)
  e no RoboPJE (RoboPJE/src/robo/peticao/) a partir de um processo, logs VT
  Headless e inspeção real das petições via API/sessão ativa. Use quando o
  usuário informar um processo com petição classificada errado, conflito semântico
  entre regras ou quebra de lógica com múltiplas petições.
---

# Refinamento de Regras — Fluxo Petição (Python + RoboPJE)

Você atua no refinamento sincronizado das regras do fluxo **Petição** em `pw.py` (`fluxos/peticao/`) e no **RoboPJE** (`RoboPJE/src/robo/peticao/`), que seguem a mesma lógica decisória.

## Regras de operação e economia de tokens
1. **Leia primeiro a referência viva:** consulte `docs/PETICAO_REGRAS_REFERENCIA.md` antes de varrer código — ele já contém a ordem vigente de `_regras`, `_detectar_acao_analise`, as 140 regras do RoboPJE (`v2.5.129`) e os conflitos conhecidos.
2. **Prefira subagentes Helium (`Model: "flash_lite"`) e dispense o DSH:** quando o agente principal (**Neon** em esforço alto) for chamado, delegue pesquisas, varreduras em logs/backups e explorações de código preferencialmente para subagentes `research` em `flash_lite` (Helium, mais eficiente — usando `flash`/Hydrogen apenas se necessário) para economizar recursos; concentre arquitetura, diagnóstico semântico e edições sincronizadas (Python + RoboPJE + documentação) no fluxo principal, sem depender do DSH.
3. **Não edite `fluxos/peticao/buscador_padroes/matcher_peticao.py`:** a análise e o refinamento acontecem em tempo real sobre os casos reportados; `buscador_padroes/` serve apenas como referência eventual de consulta, sem necessidade de incrementá-lo.

---

## Etapa 1 — Diagnóstico via logs (VT Headless / Petição)
1. Identifique o **número do processo** e o problema apontado pelo usuário:
   - Petição individual classificada na regra errada; **ou**
   - Conjunto de **múltiplas petições** no mesmo processo cuja lógica de solução quebrou (`BUCKETS_ORDEM = ['execucao_direta', 'analise', 'apagar']`, `_executar_processo_unificado`, `estado_por_proc`, `teve_acao_superior`, `teve_ato_judicial` em `fluxos/peticao/runtime_pet.py`).
2. Busque o processo no log mais recente em `logs_execucao/x_VT_Headless_*.log`.
3. Se o comportamento não ficar claro no log mais recente, consulte os logs anteriores do mesmo processo para o fluxo Petição **desde segunda-feira da semana corrente**.

---

## Etapa 2 — Camada de inspeção e teste real da petição (barata e direta)
Antes de propor qualquer ajuste de regra (e novamente depois de editar para validar!), **leia a(s) petição(ões) real(is) do processo** usando o script pronto:

```powershell
py .agents/skills/refinar-peticao/scripts/inspecionar_peticao.py <CNJ> --limite 4
```

Opções úteis:
- `--id-doc <ID>` para focar em uma petição específica.
- `--max-chars 6000` se precisar ler mais texto do PDF.
- `--json` para saída estruturada.
- O script já executa automaticamente um **dry-run puro** das regras atuais do Python (`explicar` + `_detectar_acao_analise`) sobre a petição real, sem mutar nada no PJe.

### Sessão ativa e renovação simples (manter ambiente de checagem vivo)
O script segue automaticamente a cascata mais barata:
1. `cookies_sessoes/cookies_sessao*.json` (HTTP puro, custo zero de browser);
2. Cookies da sessão BiDi ativa na porta `9222` (`tools/cdp_lab.py`);
3. **Renovação automática headless:** se a sessão tiver expirado, ele executa `py tools/cdp_lab.py abrir --headless` (auto-login CPF/senha + TOTP do Windows Credential Manager), mantendo o Firefox Dev Edition headless vivo na porta `9222` para todas as próximas checagens.

Para testar ou forçar a renovação da sessão manualmente a qualquer momento:
```powershell
py .agents/skills/refinar-peticao/scripts/inspecionar_peticao.py --status-sessao
py .agents/skills/refinar-peticao/scripts/inspecionar_peticao.py --status-sessao --renovar
```
Para renovação direta pelo usuário (ou se a renovação automática precisar de login/OTP visível), use o atalho direto na Área de Trabalho:
- `C:\Users\s164283\Desktop\PJePlus_Renovar_Sessao.bat` (duplo clique renova o Firefox headless na porta `9222`, faz fallback para janela visível se o login automático falhar e exporta cookies frescos para `cookies_sessoes/`; aceita `/visivel` e `/silencioso`).

---

## Etapa 3 — Resolução de conflito de núcleo semântico
Quando ficar evidente um **conflito de núcleo semântico** (uma regra ampla ou restrita demais atropelando outra que deveria ser a correta):
1. Analise **as duas regras** (gatilhos, ordem de precedência e exceções) tanto em `fluxos/peticao/regras_execucao.py` quanto em `RoboPJE/src/robo/peticao/regras-catalogo.ts`.
2. Proponha **contextos mais claros para ambas** (palavras-chave de núcleo, proximidade, fronteiras `\b`, exclusões mútuas ou reordenação de precedência) resolvendo o conflito no sentido indicado pelo usuário sem quebrar outros casos.
3. **Pergunte dúvidas extras** sempre que houver ambiguidade sobre fase, polo, ação esperada, exceções ou interação entre múltiplas petições antes de aplicar a edição.

---

## Etapa 4 — Edição sincronizada, validação e publicação
1. **Python (`fluxos/peticao/`):**
   - Aplicar a edição em `fluxos/peticao/regras_execucao.py` (e `runtime_pet.py` / `helpers/helpers.py` quando aplicável).
   - Validar com `py -m py_compile` nos arquivos editados e **re-executar** `py .agents/skills/refinar-peticao/scripts/inspecionar_peticao.py <CNJ>` confirmando no dry-run que a petição real agora cai na regra/ação esperada.
2. **RoboPJE (`RoboPJE/src/robo/peticao/`):**
   - Espelhar a mesma lógica em `regras-catalogo.ts` (e `regras-motor.ts` / `coletor-executor.ts` se necessário).
   - **Tooltip obrigatório em regras novas (e atualizado em regras editadas):** preencher o campo `tooltip` em linguagem clara e sucinta explicando quando a regra dispara e o que ela executa.
   - Atualizar ou adicionar caso de teste em `RoboPJE/tests/robo-regras.test.ts` (que já valida automaticamente que nenhuma regra do catálogo fica sem `tooltip`).
   - Seguir o fluxo obrigatório de publicação de `RoboPJE/`:
     1. Bump da versão em `RoboPJE/package.json`.
     2. Validar com `npm.cmd run check` (apontando `TEMP`/`TMP` para `RoboPJE/.scratch/tmp` se necessário).
     3. Commitar (sem `dist/` nem rascunhos) e `git push origin main` em `RoboPJE/`.
     4. Criar e enviar a tag `v<versao>` (`git tag v<versao>; git push origin v<versao>`).
3. **Documentação viva:**
   - Atualizar `docs/PETICAO_REGRAS_REFERENCIA.md` (tabela de regras, matriz de conflitos e Seção 7 — Registro Evolutivo).
