---
name: dsh
description: Atalho rápido (/dsh) para executar o fluxo de refinar-peticao delegando a execução automaticamente ao DeepSeek V4.1 Flash 1214 via DeepSeek Harness (dsh headless). Use quando o usuário invocar /dsh (ex.: "/dsh processo diagnostico").
---

# Atalho `/dsh` — Refinar Petição Delegando ao DeepSeek 1214

Quando o usuário invocar `/dsh <argumentos>` (ex.: `/dsh processo diagnostico`):

1. **Aplique a skill `refinar-peticao`** integralmente sobre os argumentos/arquivos informados para fazer a análise jurídica, o diagnóstico e fechar todas as decisões de texto/estrutura.
2. **Aplique a skill `arquiteto-deepseek-1214`** em modo Arquiteto:
   - Em vez de editar os arquivos finais diretamente, grave todas as alterações exatas e fechadas em `.tasks/current-spec.md`.
   - Dispare imediatamente o executor no terminal:
     ```powershell
     dsh.cmd headless "Execute .tasks/current-spec.md seguindo estritamente o protocolo do cabecalho."
     ```
3. **Reporte o resultado** retornado pelo DSH de forma concisa.
