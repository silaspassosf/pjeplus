# SPEC DE EXECUÇÃO — DEEPSEEK 1214

> **PROTOCOLO OBRIGATÓRIO (DSH / MODO RÁPIDO):**
> 1. Leia TODOS os arquivos listados em "Contexto" em **uma única chamada paralela**.
> 2. **Zero prosa:** não explique o que vai fazer antes de chamar ferramentas; não cole código na resposta final.
> 3. **Edição por patch:** altere apenas o escopo abaixo. Não refatore código vizinho.
> 4. **Parada imediata:** rodou `py -m py_compile` e `tsc --noEmit` e passou? Encerre em no máximo 4 bullets curtos. **NÃO** rode `vitest`, `vite build`, `npm run check`, `git commit`, `git push` ou `git tag`.

## 1. Objetivo (1 frase)
Evitar falso positivo de `sisbajud` (e demais pesquisas) em `extrairPesquisasPedidas` / `extrair_pesquisas_pedidas` (RoboPJE + Python) quando o termo aparece apenas em menção descritiva a bases integradas (ex.: notícia do CNJ sobre o SNIPER em `1000832-88.2025.5.02.0703`) ou sem verbo de pedido na mesma sentença para `sisbajud`.

## 2. Contexto (Ler em paralelo)
- `RoboPJE/src/robo/peticao/auditoria-pesquisas.ts` — linhas 555–585 (regexes `RE_NEGACAO_PEDIDO_PESQ` / `RE_VERBO_PEDIDO_PESQ`) e linhas 1225–1270 (`extrairPesquisasPedidas`)
- `fluxos/peticao/auditoria_pesquisas.py` — linhas 455–495 (regexes equivalentes) e linhas 1040–1095 (`extrair_pesquisas_pedidas`)
- `RoboPJE/tests/auditoria-pesquisas.test.ts` — final do arquivo (últimos 40 linhas)
- `RoboPJE/package.json` — linha 3 (`"version": "2.5.101"`)

## 3. Alterações Exatas
1. Em `RoboPJE/src/robo/peticao/auditoria-pesquisas.ts`:
   - Adicionar constante regex junto às demais `RE_*`:
     ```ts
     const RE_MENCAO_DESCRITIVA_BASES_PESQ =
       /\b(?:entre\s+as\s+bases\s+(?:ja\s+)?integradas|bases\s+(?:de\s+dados\s+)?(?:ja\s+)?integradas|incorpora\s+bases\s+de\s+dados|sistemas?\s+integrad[oa]s?)\b/;
     ```
   - Em `extrairPesquisasPedidas` (linhas ~1242–1262):
     - Logo após `if (RE_NEGACAO_PEDIDO_PESQ.test(sentenca)) continue;`, adicionar:
       `if (RE_MENCAO_DESCRITIVA_BASES_PESQ.test(sentenca)) continue;`
     - Para `cfg.id === 'sisbajud'`, validar `RE_VERBO_PEDIDO_PESQ.test(sentenca)` (na mesma sentença, em vez da janela ampla de ±220 chars que atravessa parágrafos), mantendo a janela `trecho` para os demais convênios.

2. Em `fluxos/peticao/auditoria_pesquisas.py`:
   - Espelhar exatamente a mesma constante `_RE_MENCAO_DESCRITIVA_BASES_PESQ` e as mesmas duas guardas em `extrair_pesquisas_pedidas`:
     - `if _RE_MENCAO_DESCRITIVA_BASES_PESQ.search(sentenca): continue`
     - Para `cfg.id == 'sisbajud'`, exigir `_RE_VERBO_PEDIDO_PESQ.search(sentenca)`.

3. Em `RoboPJE/tests/auditoria-pesquisas.test.ts`:
   - Adicionar teste unitário cobrindo `1000832-88.2025.5.02.0703`:
     - Petição pedindo apenas pesquisa `SNIPER` que cola a notícia do CNJ (*"Entre as bases já integradas estão RenaJud (veículos automotores), AnacJud, SERP/ONR (imóveis) e SisbaJud (instituições financeiras). Além dessa ampliação, a principal novidade é a possibilidade de efetuar diretamente o bloqueio e a constrição de bens... Assim, requer o reclamante a pesquisa SNIPER, na versão atualizada."*) → `extrairPesquisasPedidas` deve retornar `['sniper']` (sem `sisbajud`, `renajud` nem `arisp`).

4. Em `RoboPJE/package.json`:
   - Fazer bump de `"version": "2.5.101"` para `"version": "2.5.102"`.

## 4. Fora de Escopo (NÃO TOCAR)
- Não alterar `regras-catalogo.ts` nem `coletor-executor.ts`.
- Não rodar `vitest`, `vite build`, `npm run check`, `git commit`, `git push` ou `git tag`.

## 5. Validação (Critério de Parada)
Rodar no terminal (PowerShell):
```powershell
py -m py_compile fluxos/peticao/auditoria_pesquisas.py
cd RoboPJE; node .\node_modules\typescript\bin\tsc --noEmit
```
Critério de sucesso: ambos com exit code 0.
