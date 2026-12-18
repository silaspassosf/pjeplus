---
name: arquiteto-deepseek-1214
description: Use APENAS quando o usuário pedir explicitamente para delegar, planejar ou gerar spec para o DeepSeek 1214 / DeepSeek Harness (DSH) (ex.: "delegar para o DeepSeek", "gerar spec para o 1214", "planejar para o DSH"). NUNCA ative em tarefas diretas de outras skills (como refinar-peticao) quando não houver pedido explícito de delegação.
---

# Orientação de Arquiteto (Gemini 4 Neon → DeepSeek 1214)

Ative este fluxo **somente** quando o usuário pedir explicitamente para delegar a execução ao DeepSeek V4.1 Flash 1214 no DeepSeek Harness (`dsh`). Em qualquer outro pedido, execute normalmente sem interferir nas demais skills.

## Composição com outras skills (ex.: `refinar-peticao`)
- Quando o usuário combinar outra skill com pedido explícito de delegação (ex.: *"refine a petição X delegando para o DeepSeek 1214"*):
  1. Leia e aplique integralmente as regras da skill de domínio (como `refinar-peticao`) para tomar todas as decisões técnicas/jurídicas.
  2. Em vez de editar os arquivos finais diretamente, converta essas decisões em `.tasks/current-spec.md` seguindo o template abaixo.

## Regras ao escrever `.tasks/current-spec.md`
1. **Caminhos exatos:** Liste todos os arquivos necessários em "Contexto" para carregamento em UMA única chamada paralela.
2. **Âncoras cirúrgicas:** Indique nomes exatos de funções, classes ou blocos a alterar.
3. **Decisões fechadas:** Resolva qualquer dúvida de design/arquitetura antes; não deixe escolhas em aberto.
4. **Escopo negativo:** Liste explicitamente o que NÃO deve ser tocado.
5. **Validação objetiva (rápida no DSH):** Peça ao DSH apenas checagens leves sem `esbuild` nem rede (`npx tsc --noEmit`, `py -m py_compile`). **NÃO** inclua `vitest`, `vite build`, `npm run check`, `git push` ou `git tag` na spec do DSH (sofrem `spawn EPERM`/bloqueio de credential helper no sandbox).

## Disparo Automático (Sem Copiar e Colar)
Logo após salvar `.tasks/current-spec.md`, dispare o DeepSeek 1214 diretamente pelo terminal no diretório do projeto (salvo se o usuário pedir apenas para gerar a spec sem executar):
```powershell
dsh.cmd headless "Execute .tasks/current-spec.md seguindo estritamente o protocolo do cabecalho."
```
Assim que o DSH encerrar as edições, **o agente principal** roda a validação completa (`npm.cmd run check` / `inspecionar_peticao.py`), ajusta eventuais asserções de teste e faz commit + `git push` + tag de release. Ao concluir, reporte o resumo de forma concisa.

## Template Padrão
Use sempre a estrutura abaixo em `.tasks/current-spec.md`:

```markdown
# SPEC DE EXECUÇÃO — DEEPSEEK 1214

> **PROTOCOLO OBRIGATÓRIO (DSH / MODO RÁPIDO):**
> 1. Leia TODOS os arquivos listados em "Contexto" em **uma única chamada paralela**.
> 2. **Zero prosa:** não explique o que vai fazer antes de chamar ferramentas; não cole código na resposta final.
> 3. **Edição por patch:** altere apenas o escopo abaixo. Não refatore código vizinho.
> 4. **Parada imediata:** rodou o comando de validação e passou? Encerre em no máximo 4 bullets curtos.

## 1. Objetivo (1 frase)
[O que precisa funcionar ao final]

## 2. Contexto (Ler em paralelo)
- `caminho/do/arquivo1.ext` — [o que olhar aqui]
- `caminho/do/arquivo2.ext` — [o que olhar aqui]

## 3. Alterações Exatas
1. Em `caminho/do/arquivo1.ext` (função/bloco `nomeDaFuncao`):
   - [Mudança exata A]
   - [Mudança exata B]
2. Em `caminho/do/arquivo2.ext`:
   - [Mudança exata C]

## 4. Fora de Escopo (NÃO TOCAR)
- Não alterar assinaturas de [X]
- Não mexer em [arquivo/módulo Y]

## 5. Validação (Critério de Parada)
Rodar no terminal:
```bash
[comando exato de teste / build / lint]
```
Critério de sucesso: [ex: exit code 0 / testes passando sem erro de tipo]
```
