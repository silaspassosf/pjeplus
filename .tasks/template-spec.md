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
