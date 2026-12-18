# SPEC DE EXECUÇÃO — DEEPSEEK 1214

> **PROTOCOLO OBRIGATÓRIO (DSH / MODO RÁPIDO):**
> 1. Leia TODOS os arquivos listados em "Contexto" em **uma única chamada paralela**.
> 2. **Zero prosa:** não explique o que vai fazer antes de chamar ferramentas; não cole código na resposta final.
> 3. **Edição por patch:** altere apenas o escopo abaixo. Não refatore código vizinho.
> 4. **Parada imediata:** rodou o comando de validação e passou? Encerre em no máximo 4 bullets curtos.

## 1. Objetivo (1 frase)
Atualizar a tarefa do processo e o cabeçalho no topo de `/detalhe` (`['timeline', 'cabecalho', 'tarefa']`) ao executar `cancelar_conclusao` dentro de `limparRascunhosProcesso` (botão apagar rascunhos) no RoboPJE (`v2.5.109`).

## 2. Contexto (Ler em paralelo)
- `RoboPJE/src/app/executor-acoes.ts` — linhas 550–565 (`if (escolha.tipo === 'cancelar_conclusao')`).
- `RoboPJE/package.json` — linha 3 (`"version"`).

## 3. Alterações Exatas
1. Em `RoboPJE/src/app/executor-acoes.ts` (linha ~556, dentro de `if (escolha.tipo === 'cancelar_conclusao')`):
   - Trocar:
     `await atualizarDomParcial(['timeline'], ctx.idProcesso, pjeClientPadrao);`
   - Por:
     `await atualizarDomParcial(['timeline', 'cabecalho', 'tarefa'], ctx.idProcesso, pjeClientPadrao);`
2. Em `RoboPJE/package.json`:
   - Atualizar `"version"` de `"2.5.108"` para `"2.5.109"`.

## 4. Fora de Escopo (NÃO TOCAR)
- Não alterar outros fluxos de `executor-acoes.ts` nem `pje-refresh.ts`.
- Não rodar `vitest`, `vite build`, `npm run check`, `git commit`, `git push` ou `git tag`.

## 5. Validação (Critério de Parada)
Rodar no terminal:
```powershell
Push-Location RoboPJE; npx.cmd tsc --noEmit; Pop-Location
```
Critério de sucesso: exit code 0 sem erros de tipos TypeScript.
