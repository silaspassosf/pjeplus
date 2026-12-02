'use strict';
// Script/pjeactions/config_default.js — Catálogo completo importado do backup +PJe (30/11/2026)

(function () {
    const STORAGE_KEY = 'pjeactions_config_v1';

    const DEFAULT_CONFIG = {
        BackupDe: '30/11/2026',
        aaAnexar: [
            { nm_botao: 'DEVCP', tipo: 'Certidão', descricao: 'CP DEVOLVIDA', sigilo: 'não', modelo: 'XJ2 D', assinar: 'não', cor: '#0080ff', vinculo: 'Movimento|ArqCP,Atualizar Pagina|Atualizar Pagina,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Parcial+Desp', tipo: 'Certidão', descricao: 'BLOQUEIO PARCIAL', sigilo: 'não', modelo: 'XSISBPARCIAL', assinar: 'não', cor: '#ff8000', vinculo: 'Despacho|Parcial,AutoGigs|pec,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'SBJNEG', tipo: 'Certidão', descricao: 'CONSULTA NEGATIVA SISBAJUD', sigilo: 'não', modelo: 'xjSISBNEG', assinar: 'não', cor: '#ff8000', vinculo: 'Despacho|Meios,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Carta', tipo: 'certidão', descricao: 'Rastreamentos E-Carta ', sigilo: 'não', modelo: 'xs carta', assinar: 'não', cor: '#008080', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'SUBS SEM RESERVA', tipo: 'certidão', descricao: 'Retificação da Autuação', sigilo: 'nao', modelo: '.Retificação - Sub', assinar: 'sim', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'juntada 1PDF', tipo: 'Certidão', descricao: '- ', sigilo: 'não', modelo: 'PDF', assinar: 'NÃO', cor: '#ff8000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Aud', tipo: 'Certidão', descricao: 'Gravação e transcrição de audiência', sigilo: 'nao', modelo: 'xgrava', assinar: 'nao', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Siscon', tipo: 'Certidão', descricao: 'Valores disponíveis Siscon', sigilo: 'nao', modelo: 'xsiscon', assinar: 'nao', cor: '#ff8000', vinculo: 'AutoGigs|Lib0,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Devolvida', tipo: 'certidão', descricao: 'Notificacão Devolvida', sigilo: 'nao', modelo: '.Not. D', assinar: 'nao', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'Calc', tipo: 'Planilha de a', descricao: 'Atualização de Cálculos', sigilo: 'nao', modelo: 'PDF', assinar: 'sim', cor: '#008000', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'Extrato', tipo: 'Extrato Bancário', descricao: 'EXTRATO COM VALORES SISCON', sigilo: 'nao', modelo: 'PDF', assinar: 'sim', cor: '#ff8000', vinculo: 'AutoGigs|Lib0,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'ARISP', tipo: 'certidão', descricao: 'Pesquisa ARISP', sigilo: 'não', modelo: 'xjarisp', assinar: 'não', cor: '#c0c0c0', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'teimosinha', tipo: 'Certidão', descricao: 'Teimosinha CONSULTA', sigilo: 'sim[Polo Ativo]', modelo: 'xteim', assinar: 'nao', cor: '#ff8000', vinculo: 'AutoGigs|-tei,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Reg$', tipo: 'certidão', descricao: 'PAGAMENTOS REGISTRADOS', sigilo: 'nao', modelo: 'xsval', assinar: 'sim', cor: '#ff80c0', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'juntadaPROV', tipo: 'Certidão', descricao: 'inéditos juntados na provisória', sigilo: 'não', modelo: 'xspecas', assinar: 'sim', cor: '#ff8040', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Provdocs', tipo: 'Certidão', descricao: 'Docs. inéditos do principal', sigilo: 'não', modelo: 'xprovdocs', assinar: 'não', cor: '#ff8040', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'GENÉRICA', tipo: 'certidão', descricao: 'Juntada', sigilo: 'nao', modelo: 'xjuntada', assinar: 'nao', cor: '#c0c0c0', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Terceiros', tipo: 'certidão', descricao: 'Autuação de Terceiros Interessados - penhora', sigilo: 'não', modelo: 'autuaterc', assinar: 'não', cor: '#ff8000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Desbloq', tipo: 'Certidão', descricao: 'Cancelamento e desbloqueio enviados', sigilo: 'nao', modelo: 'xjdesbl', assinar: 'nao', cor: '#ff8000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'INFOJUD', tipo: 'certidão', descricao: 'PESQUISA INFOJUD', sigilo: 'nao', modelo: 'XINFOJUDJ', assinar: 'nao', cor: '#008080', vinculo: 'Comunicação|DocSigilo,Nenhum', visibilidade: 'não' },
            { nm_botao: 'RENAJUD PDF', tipo: 'Certidão', descricao: 'RENAJUD OK', sigilo: 'nao', modelo: 'PDF', assinar: 'sim', cor: '#004080', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Mail', tipo: 'certidão', descricao: 'e-mail enviado', sigilo: 'nao', modelo: 'xsmail', assinar: 'sim', cor: '#c0c0c0', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Exclusao reclamada', tipo: 'certidão', descricao: 'Exclusão de reclamada', sigilo: 'nao', modelo: 'exclusao de re', assinar: 'sim', cor: '#ff8000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'SisbCancelado', tipo: 'Certidão', descricao: 'cancelamento Sisbajud+Transferência e desbloqueio de sobras', sigilo: 'nao', modelo: 'sisbcancel', assinar: 'nao', cor: '#ff0000', vinculo: 'AutoGigs|checar bloq,Nenhum', visibilidade: 'sim' }
        ],
        aaAutogigs: [
            { nm_botao: 'Pesq', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: 'Ana L', responsavel_processo: '', observacao: 'Argos', salvar: 'sim', cor: '#008000', vinculo: 'AutoGigs|int sigilo,Despacho|-Pesq,Variados|Atualizar Timeline,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'IDPJ', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '09/01/2024', responsavel: 'Silvia Mari', responsavel_processo: '', observacao: 'SILVIA - Mandado de Convênios', salvar: 'sim', cor: '#ff8040', vinculo: 'Despacho|IDPJ,Nenhum', visibilidade: 'não' },
            { nm_botao: 'Homol', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '-1', responsavel: 'Ana L', responsavel_processo: '', observacao: 'Homologação de Cálculos', salvar: 'sim', cor: '#008040', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'pec', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '-1', responsavel: '', responsavel_processo: '', observacao: 'xs pec', salvar: 'sim', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'recado', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs ', salvar: 'nao', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Lib Ana', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: 'Ana L', responsavel_processo: '', observacao: 'Liberação', salvar: 'sim', cor: '#008040', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'CalcArgos', tipo: 'comentario', tipo_atividade: '', prazo: 'LOCAL', responsavel: '', responsavel_processo: '', observacao: 'Bruna Calc Argos', salvar: 'sim', cor: '#ff8000', vinculo: 'Despacho|-Pesq,Nenhum', visibilidade: 'não' },
            { nm_botao: 'Ana Lib', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '-1', responsavel: 'Ana L', responsavel_processo: '', observacao: 'Liberação', salvar: 'sim', cor: '#008040', vinculo: 'AutoGigs|AlvBB,Despacho|Ana Lib,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'SuspINSS', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs sob 24', salvar: 'sim', cor: '#800040', vinculo: 'Despacho|SuspINSS,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Suspf', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs sob 24', salvar: 'sim', cor: '#800040', vinculo: 'AutoGigs|ExequentePessoal,Despacho|SuspSEM,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Carta', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '7', responsavel: '', responsavel_processo: '', observacao: 'xs carta.', salvar: 'sim', cor: '#008080', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Lib0', tipo: 'comentario', tipo_atividade: '', prazo: '', responsavel: '', responsavel_processo: '', observacao: 'Bruna Liberação', salvar: 'sim', cor: '#c0c0c0', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'PZ', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '8', responsavel: '', responsavel_processo: '', observacao: 'xs pz ', salvar: 'Não', cor: '#008080', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Pesq Acordo', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: 'Silvia Mari', responsavel_processo: '', observacao: 'SILVIA - Mandado de Convênios (acordo)', salvar: 'sim', cor: '#ff8000', vinculo: 'Despacho|-Pesq,Atualizar Pagina|Atualizar Pagina,Nenhum', visibilidade: 'não' },
            { nm_botao: 'ciao', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '7', responsavel: '', responsavel_processo: '', observacao: 'xs mdd pendente email enviado', salvar: 'sim', cor: '#400040', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: '-tei', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '23', responsavel: '', responsavel_processo: '', observacao: 'xs resultado', salvar: 'nao', cor: '#000000', vinculo: 'Atualizar Pagina|Atualizar Pagina,Nenhum', visibilidade: 'não' },
            { nm_botao: '-ext', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '3', responsavel: '', responsavel_processo: '', observacao: 'BRUNA liberação extrato bloqueios de ~', salvar: 'não', cor: '#000000', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: '-cejusc', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs remessa cejusc', salvar: 'sim', cor: '#000000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: '-pzARQ', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '7', responsavel: '', responsavel_processo: '', observacao: 'xs arq apos serasa', salvar: 'Sim', cor: '#000000', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'AJUSTAR SOBREST', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs AJUSTAR SOBREST', salvar: 'sim', cor: '#008000', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'PZsisb', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '2', responsavel: '', responsavel_processo: '', observacao: 'xs sisb resp ', salvar: 'Não', cor: '#008080', vinculo: 'Atualizar Pagina|Atualizar Pagina,Nenhum', visibilidade: 'não' },
            { nm_botao: 'Sob mes', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '8', responsavel: '', responsavel_processo: '', observacao: 'xs sob m', salvar: 'sim', cor: '#0080c0', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'carta', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '5', responsavel: '', responsavel_processo: '', observacao: 'xs carta', salvar: 'sim', cor: '#008080', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'Sob', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs sob ', salvar: 'nao', cor: '#008080', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'CHIP', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs sob CHIP', salvar: 'sim', cor: '#008080', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'DelOrd', tipo: 'lembrete', tipo_atividade: 'DomicilioElet', prazo: 'LOCAL', responsavel: '', responsavel_processo: '', observacao: 'Domic Eletronico - citação renovada por correio:', salvar: 'sim', cor: '#800080', vinculo: 'Comunicação|ord-AR,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'DelSum', tipo: 'lembrete', tipo_atividade: 'DomicilioElet', prazo: 'LOCAL', responsavel: '', responsavel_processo: '', observacao: 'Domic Eletronico - citação renovada por correio:', salvar: 'sim', cor: '#800080', vinculo: 'Comunicação|sum-AR,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'DelOrdV', tipo: 'lembrete', tipo_atividade: 'DomicilioElet', prazo: 'LOCAL', responsavel: '', responsavel_processo: '', observacao: 'Domic Eletronico - citação renovada por correio:', salvar: 'sim', cor: '#0000ff', vinculo: 'Comunicação|ord-ARV,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'DelSumV', tipo: 'lembrete', tipo_atividade: 'DomicilioElet', prazo: 'LOCAL', responsavel: '', responsavel_processo: '', observacao: 'Domic Eletronico - citação renovada por correio:', salvar: 'sim', cor: '#0000ff', vinculo: 'Comunicação|sum-ARV,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Pesq p exec', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: 'Ana L', responsavel_processo: '', observacao: 'Argos', salvar: 'sim', cor: '#008000', vinculo: 'AutoGigs|int sigilo,Despacho|Pesq P/Exec,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'presc chip', tipo: 'lembrete', tipo_atividade: 'prescricao', prazo: 'LOCAL', responsavel: '', responsavel_processo: '', observacao: 'sobrestado ou penhora - ', salvar: 'sim', cor: '#008040', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Not', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs sum', salvar: 'sim', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'mover exec', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs exec', salvar: 'sim', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'Exec1', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '2', responsavel: '', responsavel_processo: '', observacao: 'xs exec', salvar: 'sim', cor: '#ff0000', vinculo: 'AutoGigs|Pesq,Despacho|-Pesq,Nenhum', visibilidade: 'não' },
            { nm_botao: 'PZ exec', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '2', responsavel: '', responsavel_processo: '', observacao: 'xs exec', salvar: 'nao', cor: '#008080', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'pec cp', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs pec cp', salvar: 'sim', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'pec idpj', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs pec idpj', salvar: 'sim', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'pec edital', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs pec edital', salvar: 'sim', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'pecdec', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs pec dec', salvar: 'sim', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'int sigilo', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs sigilo', salvar: 'sim', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'Sob24', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs sob 24', salvar: 'nao', cor: '#008080', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'pec DEC', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs pec dec', salvar: 'sim', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'RegC', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: 'Silas ', responsavel_processo: '', observacao: '30/09/2025\nC\nINSS\nAdv\nHP\nCustas', salvar: 'nao', cor: '#008000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Cejusc', tipo: 'lembrete', tipo_atividade: 'Cejusc', prazo: 'LOCAL', responsavel: '', responsavel_processo: '', observacao: 'rcte concorda discorda\nrcda concorda discorda', salvar: 'nao', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'aud', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs audx', salvar: 'sim', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'CSum', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '-1', responsavel: '', responsavel_processo: '', observacao: 'xs csum', salvar: 'sim', cor: '#004040', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'COrd', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '-1', responsavel: '', responsavel_processo: '', observacao: 'xs cord', salvar: 'sim', cor: '#004040', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Mail', tipo: 'comentario', tipo_atividade: '', prazo: 'LOCAL', responsavel: '', responsavel_processo: '', observacao: 'Bom dia!\nEncaminhamos, pelo presente, despacho anexo que solicita informações sobre o ofício previamente enviado.\nO prazo é de 10 dias, sob as penas indicadas no comando judicial.\nAtt.,\n\nSilas Passos Ferreira\nTécnico Judiciário\n3ª Vara do Trabalho da ZONA SUL de São Paulo - TRT2. ', salvar: 'sim', cor: '#c0c0c0', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Ingrid correio', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: 'Ingrid K', responsavel_processo: '', observacao: 'Intimação correio', salvar: 'sim', cor: '#008040', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Ingrid Edital', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: 'Ingrid K', responsavel_processo: '', observacao: 'Edital', salvar: 'sim', cor: '#008040', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'teim', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '07/01/2026', responsavel: '', responsavel_processo: '', observacao: 'xs teimosinha', salvar: 'sim', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Bloq', tipo: 'lembrete', tipo_atividade: 'Bloqueio', prazo: 'LOCAL', responsavel: '', responsavel_processo: '', observacao: 'Bloqueio positivo - processar após IDPJ', salvar: 'sim', cor: '#808000', vinculo: 'Comunicação|IDPJDef,Nenhum', visibilidade: 'sim' },
            { nm_botao: 'pec + SIGILO', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '-1', responsavel: '', responsavel_processo: '', observacao: 'xs sigilo pec', salvar: 'nao', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'pec oficio', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs pec oficio', salvar: 'sim', cor: '#008080', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'citar', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'c.ord c.sum', salvar: 'sim', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'idpj INDEFERIDO', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '9', responsavel: '', responsavel_processo: '', observacao: 'xs IDPJ INDEFERIDO - cumprir sentença se não houve agravo.', salvar: 'sim', cor: '#008b8b', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'checar bloq', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs checar se restou bloqueios', salvar: 'sim', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'MddOK', tipo: 'lembrete', tipo_atividade: 'Mdd positivo', prazo: 'LOCAL', responsavel: '', responsavel_processo: '', observacao: ' - já mudado na autuação', salvar: 'nao', cor: '#808000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'mddposdom', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs mandado apos domicilio', salvar: 'sim', cor: '#ff0000', vinculo: 'Nenhum', visibilidade: 'não' },
            { nm_botao: 'arq', tipo: 'preparo', tipo_atividade: 'Prazo', prazo: '', responsavel: '', responsavel_processo: '', observacao: 'arq', salvar: 'Sim', cor: '#008b8b', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'AlvBB', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '6', responsavel: '', responsavel_processo: '', observacao: 'ANA - Alvará BB', salvar: 'sim', cor: '#008040', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'ExequentePessoal', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs exequente pessoal', salvar: 'sim', cor: '#008040', vinculo: 'Nenhum', visibilidade: 'não' },
            // ── Botões criados a partir do módulo Petição (regras_execucao.py / helpers.py) ──
            { nm_botao: 'Apagar', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '-1', responsavel: '', responsavel_processo: '', observacao: 'pet - apagar', salvar: 'sim', cor: '#dc2626', vinculo: 'Nenhum', visibilidade: 'não', petPreset: true },
            { nm_botao: 'Aud -1', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '-1', responsavel: '', responsavel_processo: '', observacao: 'xs aud', salvar: 'sim', cor: '#0f766e', vinculo: 'Nenhum', visibilidade: 'não', petPreset: true },
            { nm_botao: 'Aud 1', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs aud', salvar: 'sim', cor: '#0f766e', vinculo: 'Nenhum', visibilidade: 'não', petPreset: true },
            { nm_botao: 'Teimosinha', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs teimosinha', salvar: 'sim', cor: '#b45309', vinculo: 'Nenhum', visibilidade: 'não', petPreset: true },
            { nm_botao: 'Homologacao', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: 'Silas', responsavel_processo: '', observacao: 'Homologacao', salvar: 'sim', cor: '#15803d', vinculo: 'Nenhum', visibilidade: 'não', petPreset: true },
            { nm_botao: 'Bruna Lib', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '-1', responsavel: '', responsavel_processo: '', observacao: 'Bruna Liberacao', salvar: 'sim', cor: '#15803d', vinculo: 'Nenhum', visibilidade: 'não', petPreset: true },
            { nm_botao: 'Cumprir', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs cumprir', salvar: 'sim', cor: '#1d4ed8', vinculo: 'Nenhum', visibilidade: 'não', petPreset: true },
            { nm_botao: 'CENSEC', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs censec', salvar: 'sim', cor: '#1d4ed8', vinculo: 'Nenhum', visibilidade: 'não', petPreset: true },
            { nm_botao: 'CCS', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs ccs', salvar: 'sim', cor: '#1d4ed8', vinculo: 'Nenhum', visibilidade: 'não', petPreset: true },
            { nm_botao: 'SERP', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '1', responsavel: '', responsavel_processo: '', observacao: 'xs serp', salvar: 'sim', cor: '#1d4ed8', vinculo: 'Nenhum', visibilidade: 'não', petPreset: true },
            { nm_botao: 'Hab Adv Div', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '-1', responsavel: '', responsavel_processo: '', observacao: 'hab adv diverso', salvar: 'sim', cor: '#7c3aed', vinculo: 'Nenhum', visibilidade: 'não', petPreset: true },
            { nm_botao: 'Hab Exclusao', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '-1', responsavel: '', responsavel_processo: '', observacao: 'hab pede exclusao', salvar: 'sim', cor: '#7c3aed', vinculo: 'Nenhum', visibilidade: 'não', petPreset: true },
            { nm_botao: 'Hab Div+Excl', tipo: 'prazo', tipo_atividade: 'Prazo', prazo: '-1', responsavel: '', responsavel_processo: '', observacao: 'hab adv diverso + exclusao', salvar: 'sim', cor: '#7c3aed', vinculo: 'Nenhum', visibilidade: 'não', petPreset: true }
        ],
        aaComunicacao: [
            { nm_botao: 'Decisão', tipo: 'Intimação', subtipo: 'Intimação', tipo_prazo: 'Dias Úteis', prazo: '10', descricao: 'Intimação', sigilo: 'nao', modelo: 'xs dec reg', salvar: 'nao', cor: '#ff8000', vinculo: 'Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '' },
            { nm_botao: 'IDPJDef', tipo: 'Intimação', subtipo: 'Intimação', tipo_prazo: 'Dias Úteis', prazo: '17', descricao: 'Defesa IDPJ', sigilo: 'nao', modelo: 'xidpj c', salvar: 'nao', cor: '#ff8000', vinculo: 'Movimento|ag pz-,AutoGigs|Carta,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '' },
            { nm_botao: 'Excluir', tipo: 'Mandado', subtipo: 'Mandado', tipo_prazo: 'Dias Úteis', prazo: '1', descricao: 'Exclusão Convênios', sigilo: 'nao', modelo: 'Exclusão SERASA/C', salvar: 'nao', cor: '#0080ff', vinculo: 'AutoGigs|arq,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:não;passivo:sim;primeiro:sim;terceiros:não;assinar:não;trt:sim;autoridade:não;]' },
            { nm_botao: 'Genéricomdd', tipo: 'Mandado', subtipo: 'Mandado', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: 'Mandado', sigilo: 'nao', modelo: '02 - Genérico intimação', salvar: 'nao', cor: '#008000', vinculo: 'Movimento|ag pz-,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '' },
            { nm_botao: 'mdd CPGERAL', tipo: 'Mandado', subtipo: 'Mandado', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: 'Mandado', sigilo: 'nao', modelo: 'mdd cp geral', salvar: 'nao', cor: '#ff8000', vinculo: 'Movimento|ag pz-,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '' },
            { nm_botao: 'MDDAUD', tipo: 'Mandado', subtipo: 'Mandado', tipo_prazo: 'Dias Úteis', prazo: '1', descricao: 'Mandado', sigilo: 'não', modelo: 'XMDD AUD', salvar: 'não', cor: '#0080ff', vinculo: 'Movimento|Ag Aud,Nenhum', visibilidade: 'sim', comandosEspeciais: '' },
            { nm_botao: 'Erro int', tipo: 'Intimação', subtipo: 'Intimação', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: 'Intimação', sigilo: 'nao', modelo: 'xdecsi', salvar: 'nao', cor: '#800080', vinculo: 'Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:sim;passivo:não;terceiros:não;assinar:não;trt:não;autoridade:não;]' },
            { nm_botao: 'DecSigilosa', tipo: 'Intimação', subtipo: 'Intimação', tipo_prazo: 'Dias Úteis', prazo: '30', descricao: 'Intimação doc sigiloso', sigilo: 'sim', modelo: 'xdecsig', salvar: 'sim', cor: '#ff8000', vinculo: 'Movimento|ag pz-,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:sim;passivo:não;terceiros:não;assinar:não;trt:não;autoridade:não;]' },
            { nm_botao: 'Exeq', tipo: 'Intimação', subtipo: 'Intimação', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: 'Intimação pessoal exequente', sigilo: 'nao', modelo: 'xsexeq', salvar: 'sim', cor: '#ff8000', vinculo: 'Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:não;passivo:não;terceiros:não;assinar:não;trt:não;autoridade:não;]' },
            { nm_botao: 'ordD', tipo: 'Notificação Inicial', subtipo: 'Notificação', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: '', sigilo: 'nao', modelo: 'zordd', salvar: 'nao', cor: '#0080ff', vinculo: 'Movimento|Ag Aud,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '' },
            { nm_botao: 'sumD', tipo: 'Notificação Inicial', subtipo: 'Notificação', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: 'Not UNA ', sigilo: 'nao', modelo: 'zsumd', salvar: 'nao', cor: '#0080ff', vinculo: 'Movimento|Ag Aud,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '' },
            { nm_botao: 'ordVD', tipo: 'Notificação Inicial', subtipo: 'Notificação', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: '', sigilo: 'nao', modelo: 'vord.', salvar: 'nao', cor: '#008000', vinculo: 'Movimento|Ag Aud,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:não;passivo:não;terceiros:não;assinar:não;trt:não;autoridade:não;]' },
            { nm_botao: 'sumVD', tipo: 'Notificação Inicial', subtipo: 'Notificação', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: 'Not UNA ', sigilo: 'nao', modelo: 'v.sum', salvar: 'nao', cor: '#008000', vinculo: 'Movimento|Ag Aud,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:não;passivo:não;terceiros:não;assinar:não;trt:não;autoridade:não;]' },
            { nm_botao: 'EDITALDEC [passivo]', tipo: 'Edital', subtipo: 'Edital', tipo_prazo: 'Dias Úteis', prazo: '8', descricao: 'Edital', sigilo: 'nao', modelo: '3DEC', salvar: 'nao', cor: '#0080ff', vinculo: 'Movimento|ag pz-,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:não;passivo:sim;terceiros:não;assinar:não;trt:não;autoridade:não;]' },
            { nm_botao: 'EDITALvirt', tipo: 'Edital', subtipo: 'Edital', tipo_prazo: 'Dias Úteis', prazo: '1', descricao: 'Edital AUD virtual', sigilo: 'nao', modelo: 'edital aud', salvar: 'nao', cor: '#0080ff', vinculo: 'Movimento|Ag Aud,Nenhum', fluxo: 'nao', visibilidade: 'não', comandosEspeciais: '' },
            { nm_botao: 'EDITALaud', tipo: 'Edital', subtipo: 'Edital', tipo_prazo: 'Dias Úteis', prazo: '1', descricao: 'Edital AUD', sigilo: 'não', modelo: '1Cit', salvar: 'não', cor: '#0080ff', vinculo: 'Movimento|Ag Aud,Nenhum', visibilidade: 'sim', comandosEspeciais: '' },
            { nm_botao: 'GAEPP', tipo: 'Mandado', subtipo: 'Mandado', tipo_prazo: 'Dias Úteis', prazo: '1', descricao: 'Pesquisas GAEPP', sigilo: 'sim', modelo: '00-Mandado de Pesquisas', salvar: 'nao', cor: '#008000', vinculo: 'Nenhum', fluxo: 'nao', visibilidade: 'não', comandosEspeciais: '' },
            { nm_botao: 'EDITAL def idpj', tipo: 'Edital', subtipo: 'Edital', tipo_prazo: 'Dias Úteis', prazo: '15', descricao: 'Edital defesa idpj', sigilo: 'não', modelo: 'IDPJ (Edital)', salvar: 'não', cor: '#0080ff', vinculo: 'Movimento|ag pz-,Nenhum', fluxo: 'não', visibilidade: 'sim', comandosEspeciais: '' },
            { nm_botao: 'PgtoDom', tipo: 'Intimação', subtipo: 'Intimação', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: 'Intimação pagamento dom eletronico', sigilo: 'nao', modelo: 'pagtodom', salvar: 'nao', cor: '#ff8000', vinculo: 'Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '' },
            { nm_botao: 'Sigilo', tipo: 'Intimação', subtipo: 'Intimação', tipo_prazo: 'Dias Úteis', prazo: '8', descricao: 'Ciencia doc sigiloso', sigilo: 'não', modelo: 'ENTE - CONCE', salvar: 'não', cor: '#ff8000', vinculo: 'Movimento|ag pz-,Nenhum', fluxo: 'não', visibilidade: 'sim', comandosEspeciais: '' },
            { nm_botao: 'EditalPGTO', tipo: 'Edital', subtipo: 'Edital', tipo_prazo: 'Dias Úteis', prazo: '2', descricao: 'Edital PAGAMENTO', sigilo: 'nao', modelo: 'PagamentoEd', salvar: 'nao', cor: '#0080ff', vinculo: 'Movimento|ag pz-,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:não;passivo:sim;terceiros:não;assinar:não;trt:não;autoridade:não;]' },
            { nm_botao: 'MddPGTO', tipo: 'Mandado', subtipo: 'Mandado', tipo_prazo: 'Dias Úteis', prazo: '2', descricao: 'Mandado PAGAMENTO', sigilo: 'nao', modelo: 'mddpgt', salvar: 'nao', cor: '#0080ff', vinculo: 'Movimento|ag pz-,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:não;passivo:sim;terceiros:não;assinar:não;trt:não;autoridade:não;]' },
            { nm_botao: 'Mdd Sentença', tipo: 'Mandado', subtipo: 'Mandado', tipo_prazo: 'Dias Úteis', prazo: '8', descricao: 'Intimação Sentença', sigilo: 'nao', modelo: 'MandadoSentença', salvar: 'sim', cor: '#008000', vinculo: 'Movimento|ag pz-,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:não;passivo:sim;terceiros:não;assinar:não;trt:não;autoridade:não;]' },
            { nm_botao: 'EditalSentença [passivo]', tipo: 'Edital', subtipo: 'Edital', tipo_prazo: 'Dias Úteis', prazo: '8', descricao: 'Edital de Sentença', sigilo: 'nao', modelo: 'ditalsent', salvar: 'nao', cor: '#0080ff', vinculo: 'Movimento|ag pz-,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:não;passivo:sim;terceiros:não;assinar:não;trt:não;autoridade:não;]' },
            { nm_botao: 'Emolumentos', tipo: 'Intimação', subtipo: 'Intimação', tipo_prazo: 'Dias Úteis', prazo: '1', descricao: 'Emolumentos cnib', sigilo: 'nao', modelo: 'cnib emo', salvar: 'sim', cor: '#ff8000', vinculo: 'Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:não;passivo:sim;terceiros:não;assinar:sim;trt:não;autoridade:não;]' },
            { nm_botao: 'exeq', tipo: 'Intimação', subtipo: 'Intimação', tipo_prazo: 'Dias Úteis', prazo: '0', descricao: 'ciencia pessoal do exequente', sigilo: 'nao', modelo: 'xsexeq', salvar: 'sim', cor: '#ff8000', vinculo: 'Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:sim;passivo:não;terceiros:não;assinar:não;trt:não;autoridade:não;]' },
            { nm_botao: 'IDPJsent', tipo: 'Intimação', subtipo: 'Intimação', tipo_prazo: 'Dias Úteis', prazo: '10', descricao: 'Sentença IDPJ', sigilo: 'nao', modelo: 'sent idpj', salvar: 'sim', cor: '#ff8000', vinculo: 'Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:não;passivo:não;terceiros:não;assinar:não;trt:não;autoridade:não;]' },
            { nm_botao: 'sum-AR', tipo: 'Notificação Inicial', subtipo: 'Notificação', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: 'Not UNA ', sigilo: 'nao', modelo: 'Ar-Sum', salvar: 'nao', cor: '#ff0000', vinculo: 'Movimento|Ag Aud,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '' },
            { nm_botao: 'ord-AR', tipo: 'Notificação Inicial', subtipo: 'Notificação', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: '', sigilo: 'nao', modelo: 'Ar-ord', salvar: 'nao', cor: '#ff0000', vinculo: 'Movimento|Ag Aud,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:não;passivo:não;terceiros:não;assinar:não;trt:não;autoridade:não;]' },
            { nm_botao: 'ord-ARV', tipo: 'Notificação Inicial', subtipo: 'Notificação', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: '', sigilo: 'nao', modelo: 'arvord', salvar: 'nao', cor: '#0000ff', vinculo: 'Movimento|Ag Aud,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:não;passivo:não;terceiros:não;assinar:não;trt:não;autoridade:não;]' },
            { nm_botao: 'sum-ARV', tipo: 'Notificação Inicial', subtipo: 'Notificação', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: 'Not UNA ', sigilo: 'nao', modelo: 'arvsum', salvar: 'nao', cor: '#0000ff', vinculo: 'Movimento|Ag Aud,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:não;passivo:não;terceiros:não;assinar:não;trt:não;autoridade:não;]' },
            { nm_botao: 'Mdd Reit', tipo: 'Mandado', subtipo: 'Mandado', tipo_prazo: 'Dias Úteis', prazo: '5', descricao: 'Reiteração oficio por Mdd', sigilo: 'nao', modelo: 'mddreit', salvar: 'sim', cor: '#008000', vinculo: 'Movimento|ag pz-,Nenhum', fluxo: 'nao', visibilidade: 'sim', comandosEspeciais: '[ativo:não;passivo:não;terceiros:sim;assinar:não;trt:não;autoridade:não;]' }
        ],
        aaDespacho: [
            { nm_botao: 'Genérico', tipo: 'Despacho', descricao: 'Despacho', sigilo: 'nao', modelo: 'xsgen', juiz: '', responsavel: '', assinar: 'nao', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'sim', comandosEspeciais: '[intimar:sim;prazo:5;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'Meios', tipo: '', descricao: 'Indicar meios', sigilo: 'nao', modelo: 'xsmeios', juiz: '', responsavel: '', assinar: 'nao', cor: '#228b22', vinculo: 'Nenhum', visibilidade: 'sim', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Polo Ativo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'EmpreTermo', tipo: 'Despacho', descricao: 'Indicar meios', sigilo: 'nao', modelo: 'xempresatermo', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff8040', vinculo: 'Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Polo Ativo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'SócioTermo', tipo: 'Despacho', descricao: 'Indicar meios', sigilo: 'nao', modelo: 'xsociotermo', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff8040', vinculo: 'Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Polo Ativo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'Meios P/Exec', tipo: 'Homologação de C', descricao: 'indcar meios - mudança para exec', sigilo: 'nao', modelo: 'xsmeios', juiz: '', responsavel: '', assinar: 'nao', cor: '#228b22', vinculo: 'AutoGigs|mover exec,Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Polo Ativo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'Homol', tipo: 'Homologação de C', descricao: 'Homologação de Cálculos', sigilo: 'nao', modelo: 'homol. cálculos', juiz: '', responsavel: '', assinar: 'nao', cor: '#228b22', vinculo: 'Nenhum', visibilidade: 'nao', comandosEspeciais: '[intimar:sim;prazo:15;enviarpec:sim;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'Parcial', tipo: 'Despacho', descricao: 'Despacho', sigilo: 'nao', modelo: 'XSPARCIAL', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff8040', vinculo: 'AutoGigs|pec,Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:5;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'SuspPROV', tipo: 'Sobrestamento /', descricao: 'Sobrestamento', sigilo: 'nao', modelo: 'xsuspPROV', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff8040', vinculo: 'Nenhum', visibilidade: 'sim', comandosEspeciais: '[intimar:sim;prazo:0;enviarpec:não;movimento:272;perito:não;domicilio:não;]' },
            { nm_botao: 'SuspFALENCIA', tipo: 'Sobrestamento /', descricao: 'Sobrestamento', sigilo: 'nao', modelo: 'xsfal', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff8040', vinculo: 'Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:0;enviarpec:não;movimento:50142;perito:não;domicilio:não;]' },
            { nm_botao: 'Rosto sob', tipo: 'Sobrest', descricao: '', sigilo: 'nao', modelo: 'x180', juiz: '', responsavel: '', assinar: 'nao', cor: '#8080ff', vinculo: 'Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:0;enviarpec:não;movimento:272;perito:não;domicilio:não;]' },
            { nm_botao: 'SuspHasta', tipo: 'Sobrestamento', descricao: 'Sobrestamento aguarda leilão', sigilo: 'nao', modelo: 'susphasta', juiz: '', responsavel: '', assinar: 'nao', cor: '#c0c0c0', vinculo: 'Nenhum', visibilidade: 'nao', comandosEspeciais: '[perito:não;domicilio:não;]' },
            { nm_botao: 'IDPJ', tipo: 'IDPJ', descricao: 'Julgamento IDPJ', sigilo: 'nao', modelo: 'IDPJsemdef', juiz: '', responsavel: '', assinar: 'nao', cor: '#0080ff', vinculo: 'AutoGigs|carta,AutoGigs|pec DEC,Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Todos;enviarpec:não;movimento:(219),(7637),POLO ATIVO;perito:não;domicilio:não;]' },
            { nm_botao: 'Pesq P/Exec', tipo: 'Homologação de C', descricao: 'PESQUISAS - mudança para exec', sigilo: 'sim', modelo: 'xsbacen', juiz: '', responsavel: '', assinar: 'sim', cor: '#ff8040', vinculo: 'Nenhum', visibilidade: 'liquidacao', comandosEspeciais: '[intimar:não;prazo:;destinatario:Todos;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'UnaP100', tipo: 'Despacho', descricao: '', sigilo: 'nao', modelo: 'aud100', juiz: '', responsavel: '', assinar: 'nao', cor: '#0080ff', vinculo: 'AutoGigs|Not,Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[perito:não;domicilio:não;]' },
            { nm_botao: 'ato_v100', tipo: 'Despacho', descricao: 'Despacho 100% digital (seg/ter/sex)', sigilo: 'nao', modelo: 'Dr. Victor -Aud p', juiz: '', responsavel: '', assinar: 'nao', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Primeiro;enviarpec:não;perito:não;domicilio:não;]' },
            { nm_botao: 'ato_vpp', tipo: 'Despacho', descricao: 'Despacho audiência (seg/ter/sex)', sigilo: 'nao', modelo: 'Dr. Victor -Aud u', juiz: '', responsavel: '', assinar: 'nao', cor: '#008000', vinculo: 'Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Primeiro;enviarpec:não;perito:não;domicilio:não;]' },
            { nm_botao: 'ato_unap', tipo: 'Despacho', descricao: 'Despacho audiência presencial (qua/qui)', sigilo: 'nao', modelo: 'aud una presenc', juiz: '', responsavel: '', assinar: 'nao', cor: '#008000', vinculo: 'Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Primeiro;enviarpec:não;perito:não;domicilio:não;]' },
            { nm_botao: 'UnaP100%', tipo: 'Despacho', descricao: '', sigilo: 'nao', modelo: 'al 100', juiz: '', responsavel: '', assinar: 'sim', cor: '#800000', vinculo: 'AutoGigs|citar,Nenhum', visibilidade: 'nao', comandosEspeciais: '[perito:não;domicilio:não;]' },
            { nm_botao: 'Infrut', tipo: 'Extinção da', descricao: 'Prescrição Intercorrente', sigilo: 'nao', modelo: 'das infr', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff0000', vinculo: 'AutoGigs|pec,Nenhum', visibilidade: 'não', comandosEspeciais: '[perito:não;domicilio:não;]' },
            { nm_botao: 'Edital', tipo: 'Despacho', descricao: 'Determina Edital', sigilo: 'nao', modelo: 'xsedit', juiz: '', responsavel: '', assinar: 'nao', cor: '#0000a0', vinculo: 'AutoGigs|pec edital,Nenhum', visibilidade: 'sim', comandosEspeciais: '[intimar:sim;prazo:1;destinatario:Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'Edital idpj', tipo: 'Despacho', descricao: 'Determina Edital IDPJ', sigilo: 'nao', modelo: 'xseditid', juiz: '', responsavel: '', assinar: 'nao', cor: '#0000a0', vinculo: 'AutoGigs|pec idpj,Nenhum', visibilidade: 'sim', comandosEspeciais: '[perito:não;domicilio:não;]' },
            { nm_botao: 'EditalAntes', tipo: 'Despacho', descricao: 'Determina Edital concomitante', sigilo: 'nao', modelo: 'editalant', juiz: '', responsavel: '', assinar: 'sim', cor: '#0000a0', vinculo: 'AutoGigs|pec edital,Nenhum', visibilidade: 'sim', comandosEspeciais: '[intimar:não;prazo:;destinatario:Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'RedesEnd', tipo: 'Despacho', descricao: 'Redesigna e indica end', sigilo: 'nao', modelo: 'xsredes e', juiz: '', responsavel: '', assinar: 'nao', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[perito:não;domicilio:não;]' },
            { nm_botao: 'CUMPRIR CP', tipo: 'Despacho', descricao: 'CUMPRIR CP', sigilo: 'nao', modelo: '. depre', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'AutoGigs|pec cp,Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:1;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'Prescrição', tipo: 'Extinção da', descricao: 'Prescrição Intercorrente', sigilo: 'nao', modelo: 'ição-Inter', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff8080', vinculo: 'AutoGigs|Ingrid Edital,Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Todos;enviarpec:sim;movimento:(196),(595);perito:não;domicilio:não;]' },
            { nm_botao: 'Hcc', tipo: 'Homologação de C', descricao: 'Homologação de Cálculos', sigilo: 'nao', modelo: 'hccl.', juiz: '', responsavel: '', assinar: 'nao', cor: '#228b22', vinculo: 'Nenhum', visibilidade: 'liquidacao', comandosEspeciais: '[intimar:sim;prazo:15;destinatario:Todos;enviarpec:sim;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'CALCrcte', tipo: 'Despacho', descricao: 'Reitera Calc Rcte', sigilo: 'nao', modelo: 'xreiteracalcrcte', juiz: '', responsavel: '', assinar: 'nao', cor: '#008080', vinculo: 'Nenhum', visibilidade: 'liquidacao', comandosEspeciais: '[intimar:sim;prazo:8;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'CALCrcda', tipo: 'Despacho', descricao: 'Intima Rcda Calc', sigilo: 'nao', modelo: 'a reclda', juiz: '', responsavel: '', assinar: 'nao', cor: '#008080', vinculo: 'Nenhum', visibilidade: 'liquidacao', comandosEspeciais: '[intimar:sim;prazo:8;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: '-Pesq', tipo: 'BACEN /', descricao: 'Determina Pesquisas', sigilo: 'sim', modelo: 'xsBACEN', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff8000', vinculo: 'Atualizar Pagina|Atualizar Pagina,Nenhum', visibilidade: 'nao', comandosEspeciais: '[intimar:não;prazo:;destinatario:Todos;enviarpec:não;movimento:11382;perito:não;domicilio:não;]' },
            { nm_botao: 'EdiIDPJ', tipo: 'Despacho', descricao: 'Determina Edital IDPJ', sigilo: 'nao', modelo: 'xseditid', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff8040', vinculo: 'AutoGigs|pec,Nenhum', visibilidade: 'não', comandosEspeciais: '[perito:não;domicilio:não;]' },
            { nm_botao: 'Parcela', tipo: 'Despacho', descricao: 'Despacho', sigilo: 'nao', modelo: 'xsparcela', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff8000', vinculo: 'Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:10;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'UnaTele100%', tipo: 'Despacho', descricao: '', sigilo: 'nao', modelo: '-Aud una telep. Juízo 100% Dig', juiz: '', responsavel: '', assinar: 'nao', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[perito:não;domicilio:não;]' },
            { nm_botao: '-Pesq1', tipo: 'Decisão geral', descricao: 'Determina Pesquisas ACORDO', sigilo: 'sim', modelo: 'xsBACEN', juiz: '', responsavel: '', assinar: 'não', cor: '#ff8000', vinculo: 'Atualizar Pagina|Atualizar Pagina,Nenhum', visibilidade: 'não', comandosEspeciais: '[perito:não;domicilio:não;]' },
            { nm_botao: 'IDPJ Defere', tipo: 'BACEN /', descricao: 'Defere IDPJ', sigilo: 'sim', modelo: 'IDPJ - S', juiz: '', responsavel: '', assinar: 'não', cor: '#ff8000', vinculo: 'Atualizar Pagina|Atualizar Pagina,Nenhum', visibilidade: 'não', comandosEspeciais: '[perito:não;domicilio:não;]' },
            { nm_botao: 'extincao mov', tipo: 'Entinção', descricao: 'Extinção - regularizar e-gestão', sigilo: 'nao', modelo: 'xsext', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[perito:não;domicilio:não;]' },
            { nm_botao: 'bacen mov homol', tipo: 'BACEN /', descricao: 'Pesquisas', sigilo: 'sim', modelo: 'xsbacenliq', juiz: '', responsavel: '', assinar: 'nao', cor: '#228b22', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[perito:não;domicilio:não;]' },
            { nm_botao: 'OfREIT', tipo: 'Despacho', descricao: 'deposito pendente', sigilo: 'nao', modelo: 'xsofreit', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff8000', vinculo: 'AutoGigs|pec oficio,Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:11;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'SuspSEM', tipo: 'Sobrestamento', descricao: 'Sobrestamento Frustrada', sigilo: 'nao', modelo: 'suspf', juiz: '', responsavel: '', assinar: 'sim', cor: '#c0c0c0', vinculo: 'Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:0;destinatario:Todos;enviarpec:não;movimento:(276);perito:não;domicilio:não;]' },
            { nm_botao: 'UnaP', tipo: 'Despacho', descricao: '', sigilo: 'nao', modelo: 'AUD UNA PRESENC', juiz: '', responsavel: '', assinar: 'nao', cor: '#c0c0c0', vinculo: 'AutoGigs|Not,Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[perito:não;domicilio:não;]' },
            { nm_botao: 'AMEPLAN', tipo: 'Despacho', descricao: 'hasta imoveis AMEPLAN no 0005717-10.2016.4.03.6144  E 5005575-30.2018.4.03.6182', sigilo: 'nao', modelo: 'xamepl', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff8040', vinculo: 'Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:5;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'indefere IDPJ', tipo: 'IDPJ', descricao: 'IDPJ INDEFERIDO', sigilo: 'nao', modelo: 'teoria maior..', juiz: '', responsavel: '', assinar: 'nao', cor: '#0080ff', vinculo: 'AutoGigs|idpj INDEFERIDO,Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Todos;enviarpec:não;movimento:(220),(7637)-POLO ATIVO;perito:não;domicilio:não;]' },
            { nm_botao: 'Laudo', tipo: 'Despacho', descricao: 'ciência laudo', sigilo: 'nao', modelo: 'Geral - Ciência do laudo pericial', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff8040', vinculo: 'Nenhum', visibilidade: 'sim', comandosEspeciais: '[intimar:sim;prazo:5;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'Teim', tipo: 'Despacho', descricao: 'Teimosinha', sigilo: 'sim', modelo: 'e teim', juiz: '', responsavel: '', assinar: 'sim', cor: '#ff8040', vinculo: 'Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:não;prazo:;destinatario:Todos;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'cejusc', tipo: 'Despacho', descricao: 'interesse cejusc', sigilo: 'nao', modelo: 'e na remessa', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Polo Ativo + Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: '1ano', tipo: 'Despacho', descricao: 'indica meios', sigilo: 'nao', modelo: 'menos1', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Polo Ativo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'AcordoExec', tipo: 'Despacho', descricao: 'informou descumprimento do acordo', sigilo: 'nao', modelo: 'l - informou d', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'sim', comandosEspeciais: '[intimar:sim;prazo:15;destinatario:Polo Ativo + Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'Assist', tipo: 'Despacho', descricao: 'admite assistentes', sigilo: 'nao', modelo: 'de assis', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Polo Ativo + Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'AI em AP', tipo: 'Admiss', descricao: 'Admissibilidade', sigilo: 'nao', modelo: 'to em agr', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Polo Ativo + Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'AI em RO', tipo: 'Admiss', descricao: 'Admissibilidade', sigilo: 'nao', modelo: 'to em rec', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Polo Ativo + Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'Contestar', tipo: 'Despacho', descricao: 'contestar cálculos', sigilo: 'nao', modelo: 'estar calc', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'liquidacao', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'Concordar', tipo: 'Despacho', descricao: 'informar concordância', sigilo: 'nao', modelo: 'cia com os', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'liquidacao', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Polo Ativo + Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'RO Rte', tipo: 'Admiss', descricao: 'Admissibilidade RO', sigilo: 'nao', modelo: 'ro de re', juiz: '', responsavel: '', assinar: 'nao', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Polo Ativo + Polo Passivo;enviarpec:não;movimento:(1059),(69);perito:não;domicilio:não;]' },
            { nm_botao: 'RO Ambas', tipo: 'Admiss', descricao: 'Admissibilidade RO', sigilo: 'nao', modelo: 'ros de ambas', juiz: '', responsavel: '', assinar: 'nao', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Polo Ativo + Polo Passivo;enviarpec:não;movimento:(1059),(69);perito:não;domicilio:não;]' },
            { nm_botao: 'Ratificar', tipo: 'Despacho', descricao: 'ratificar acordo', sigilo: 'nao', modelo: 'ratificar', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Polo Ativo + Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'ExtiExec', tipo: 'Extinção da', descricao: 'Extinta execução', sigilo: 'nao', modelo: 'extexec', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff8080', vinculo: 'Nenhum', visibilidade: 'sim', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Todos;enviarpec:não;movimento:(196),(7642);perito:não;domicilio:não;]' },
            { nm_botao: 'ExtiAcordo', tipo: 'Extinção da', descricao: 'Extinto acordo', sigilo: 'nao', modelo: 'extacor', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff8080', vinculo: 'Nenhum', visibilidade: 'sim', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Todos;enviarpec:não;movimento:(196),(7635);perito:não;domicilio:não;]' },
            { nm_botao: 'Pgto523', tipo: 'Despacho', descricao: 'Intimar para pagamento', sigilo: 'nao', modelo: 'pagar523', juiz: '', responsavel: '', assinar: 'sim', cor: '#008080', vinculo: 'Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:15;destinatario:Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'Pgto523+Arresto', tipo: 'Despacho', descricao: 'Intimar para pagamento+penhora arresto', sigilo: 'nao', modelo: 'pagar523arresto', juiz: '', responsavel: '', assinar: 'sim', cor: '#008080', vinculo: 'AutoGigs|Lib6,Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:15;destinatario:Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'CP DEVOLVE HASTA', tipo: 'Despacho', descricao: 'DEVOLVER CP - HASTA NO DEPRECANTE', sigilo: 'nao', modelo: 'CP DEVOLVE', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:não;prazo:;destinatario:Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'Penhora Alugueis', tipo: 'Despacho', descricao: 'PENHORA DE ALUGUES BAKER SPSYN DOMICILIO ELETRONICO', sigilo: 'nao', modelo: 'eis sp', juiz: '', responsavel: '', assinar: 'nao', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:10;destinatario:Todos;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'Homol Acordo', tipo: 'Homologação de Acordo', descricao: 'Homologa acordo', sigilo: 'nao', modelo: 'homoaco', juiz: '', responsavel: '', assinar: 'nao', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Polo Ativo + Polo Passivo;enviarpec:não;movimento:466;perito:não;domicilio:não;]' },
            { nm_botao: 'AudPresencial', tipo: 'Despacho', descricao: 'mantida aud presencial', sigilo: 'nao', modelo: 'xaudp', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[intimar:sim;prazo:1;destinatario:Polo Ativo + Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'escl rogerio', tipo: 'Despacho', descricao: 'ciência esclarecimentos', sigilo: 'nao', modelo: 'aos esclarecimentos ', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff8040', vinculo: 'Nenhum', visibilidade: 'liquidacao', comandosEspeciais: '[intimar:sim;prazo:5;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'DataPericia', tipo: 'Despacho', descricao: 'data pericia e solicitações', sigilo: 'nao', modelo: 'cia e sol', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'AutoGigs|aud,Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[intimar:sim;prazo:1;destinatario:Polo Ativo + Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'IDPJ Tema 1232', tipo: 'IDPJ', descricao: 'Indefere IDPJ tema 1232', sigilo: 'nao', modelo: 'indefere id', juiz: '', responsavel: '', assinar: 'nao', cor: '#0080ff', vinculo: 'AutoGigs|carta,AutoGigs|pec DEC,Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Todos;enviarpec:não;movimento:(220),(7637),POLO ATIVO;perito:não;domicilio:não;]' },
            { nm_botao: 'esclarec', tipo: 'Despacho', descricao: 'ciencia esclarecimentos', sigilo: 'nao', modelo: 'esclacon', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Polo Ativo + Polo Passivo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'AJUDE', tipo: 'Despacho', descricao: '', sigilo: 'nao', modelo: ' cho de pet', juiz: '', responsavel: '', assinar: 'sim', cor: '#0080ff', vinculo: 'AutoGigs|citar,Nenhum', visibilidade: 'conhecimento', comandosEspeciais: '[perito:não;domicilio:não;]' },
            { nm_botao: 'SuspINSS', tipo: 'Sobrestamento', descricao: 'Sobrestamento Frustrada INSS', sigilo: 'nao', modelo: 'sobinss', juiz: '', responsavel: '', assinar: 'sim', cor: '#c0c0c0', vinculo: 'Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:0;enviarpec:não;movimento:276;perito:não;domicilio:não;]' },
            { nm_botao: 'AgHP', tipo: 'Despacho', descricao: 'Aguardar pagamento da requisição', sigilo: 'nao', modelo: 'aghpx', juiz: '', responsavel: '', assinar: 'nao', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'sim', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Polo Ativo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'AgSisb', tipo: 'Despacho', descricao: 'Aguardar Sisbajud', sigilo: 'nao', modelo: 'agsisbx', juiz: '', responsavel: '', assinar: 'nao', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'sim', comandosEspeciais: '[intimar:sim;prazo:22;destinatario:Polo Ativo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'OficioPosDom', tipo: 'Despacho', descricao: 'deposito pendente', sigilo: 'nao', modelo: 'ofposdom', juiz: '', responsavel: '', assinar: 'nao', cor: '#ff0000', vinculo: 'AutoGigs|mddposdom,Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:10;destinatario:Todos;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'Ana Lib', tipo: 'Despacho', descricao: 'Liberação', sigilo: 'nao', modelo: 'hccl.', juiz: '', responsavel: '', assinar: 'nao', cor: '#228b22', vinculo: 'Nenhum', visibilidade: 'execucao', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Todos;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            { nm_botao: 'Hasta', tipo: 'Despacho', descricao: 'Preparar HASTA', sigilo: 'nao', modelo: 'hasta en', juiz: '', responsavel: '', assinar: 'nao', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'sim', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Todos;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]' },
            // ── Botões criados a partir do módulo Petição (regras_execucao.py / helpers.py) ──
            { nm_botao: 'AI Conhec', tipo: 'Admissibilidade', descricao: 'Recebimento de agravo de Instrumento', sigilo: 'nao', modelo: 'instrumento em r', juiz: '', responsavel: '', assinar: 'nao', cor: '#1d4ed8', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:8;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'AI Liq/Exec', tipo: 'Admissibilidade', descricao: 'Recebimento de agravo de Instrumento', sigilo: 'nao', modelo: 'instrumento em a', juiz: '', responsavel: '', assinar: 'nao', cor: '#1d4ed8', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:8;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Escl Perito', tipo: 'Despacho', descricao: 'Ciencia esclarecimentos', sigilo: 'nao', modelo: 'Conhecimento - Ciencia dos esclarecimentos do Perito', juiz: '', responsavel: '', assinar: 'nao', cor: '#0f766e', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:5;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Data Pericia', tipo: 'Despacho', descricao: 'Ciencia dados pericia', sigilo: 'nao', modelo: 'data da pericia', juiz: '', responsavel: '', assinar: 'nao', cor: '#0f766e', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:5;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Interesse CEJUSC', tipo: 'Despacho', descricao: 'Interesse CEJUSC', sigilo: 'nao', modelo: 'sse na rem', juiz: '', responsavel: '', assinar: 'nao', cor: '#0284c7', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:5;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Resp Calc', tipo: 'Despacho', descricao: 'Contestar Calculos', sigilo: 'nao', modelo: 'xrespcalc', juiz: '', responsavel: '', assinar: 'nao', cor: '#0284c7', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:8;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Contestar Calc', tipo: 'Despacho', descricao: 'Contestar Calculos de Liquidacao', sigilo: 'nao', modelo: '', juiz: '', responsavel: '', assinar: 'nao', cor: '#0284c7', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:8;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Revel Calc', tipo: 'Despacho', descricao: 'Revel - Apresentar Calculos', sigilo: 'nao', modelo: '', juiz: '', responsavel: '', assinar: 'nao', cor: '#0284c7', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Prevjud', tipo: 'Despacho', descricao: 'Defere Previdenciario', sigilo: 'nao', modelo: 'ere prevjud', juiz: '', responsavel: '', assinar: 'nao', cor: '#0284c7', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Nao COAF', tipo: 'Despacho', descricao: 'Indefere COAF', sigilo: 'nao', modelo: 'ere coaf', juiz: '', responsavel: '', assinar: 'nao', cor: '#b45309', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Polo Ativo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Nao SIMBA', tipo: 'Despacho', descricao: 'Indefere Simba', sigilo: 'nao', modelo: 'a - indeferime', juiz: '', responsavel: '', assinar: 'nao', cor: '#b45309', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Polo Ativo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Rec Adesivo', tipo: 'Admissibilidade', descricao: 'Recebimento de Recurso Adesivo', sigilo: 'nao', modelo: 'recebade', juiz: '', responsavel: '', assinar: 'nao', cor: '#1d4ed8', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:8;enviarpec:não;movimento:1059;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'AGP IDPJ', tipo: 'Admissibilidade', descricao: 'Recebimento de agravo de Peticao em IDPJ', sigilo: 'nao', modelo: 'o em idpj', juiz: '', responsavel: '', assinar: 'nao', cor: '#1d4ed8', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:8;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'AGP', tipo: 'Admissibilidade', descricao: 'Recebimento de agravo de Peticao', sigilo: 'nao', modelo: 'recebagp', juiz: '', responsavel: '', assinar: 'nao', cor: '#1d4ed8', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:8;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'AGP Interloc', tipo: 'Admissibilidade', descricao: 'Nao-Recebimento de agravo de Peticao', sigilo: 'nao', modelo: 'o interloc', juiz: '', responsavel: '', assinar: 'nao', cor: '#1d4ed8', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:8;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Hom Acordo', tipo: 'Despacho', descricao: 'Homologacao de Acordo', sigilo: 'nao', modelo: 'homaco', juiz: '', responsavel: '', assinar: 'nao', cor: '#15803d', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Polo Ativo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Uber', tipo: 'Despacho', descricao: 'Oficio Uber', sigilo: 'nao', modelo: 'uberoficio', juiz: '', responsavel: '', assinar: 'nao', cor: '#0284c7', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Polo Ativo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Def CCS', tipo: 'Despacho', descricao: 'defere ccs', sigilo: 'nao', modelo: 'e ccs', juiz: '', responsavel: '', assinar: 'nao', cor: '#1d4ed8', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Polo Ativo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Def CENSEC', tipo: 'Despacho', descricao: 'defere censec', sigilo: 'nao', modelo: 'e censec', juiz: '', responsavel: '', assinar: 'nao', cor: '#1d4ed8', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Polo Ativo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Def SERP', tipo: 'Despacho', descricao: 'defere SERP', sigilo: 'nao', modelo: 'xserp', juiz: '', responsavel: '', assinar: 'nao', cor: '#1d4ed8', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:5;destinatario:Polo Ativo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true },
            { nm_botao: 'Conv Triplo', tipo: 'Despacho', descricao: 'despacho', sigilo: 'nao', modelo: 'xconvx', juiz: '', responsavel: '', assinar: 'nao', cor: '#1d4ed8', vinculo: 'Nenhum', visibilidade: 'não', comandosEspeciais: '[intimar:sim;prazo:8;destinatario:Polo Ativo;enviarpec:não;movimento:nenhum;perito:não;domicilio:não;]', petPreset: true }
        ],
        aaMovimento: [
            { nm_botao: 'IniciaExec', destino: 'Iniciar execução', chip: '', responsavel: '', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'ArqDef', destino: 'Arquivar [Arquivo]', chip: '', responsavel: '', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'cejusc', destino: 'encaminhar ao ce', chip: '', responsavel: '', cor: '#b22222', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Sobrest Liq', destino: 'Sobrestamento[declaração incidente 10/08/2024]', chip: '', responsavel: '', cor: '#800080', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'ag pz-', destino: 'Aguardando Prazo', chip: '', responsavel: '', cor: '#b22222', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Sobrest Frustrada 2A', destino: 'Sobrestamento[Execução Frustada 15/09/2025]', chip: '', responsavel: '', cor: '#ff8000', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Ag Aud', destino: 'Aguardando Audiência', chip: '', responsavel: '', cor: '#b22222', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'Remessa', destino: 'Remeter ao', chip: '', responsavel: '', cor: '#b22222', vinculo: 'Nenhum', visibilidade: 'sim' },
            { nm_botao: 'ArqCP', destino: 'Arquivar [Arquivar carta]', chip: '', responsavel: '', cor: '#0080ff', vinculo: 'Nenhum', visibilidade: 'sim' }
        ],
        aaFerramentas: [
            { id: 'Guardar Dados Partes', nm_botao: 'Guardar Partes', cor: '#0f766e', visibilidade: 'sim' },
            { id: 'Juizo 100 Digital', nm_botao: '100% Digital (Toggle)', cor: '#1d4ed8', visibilidade: 'sim' },
            { id: 'Juizo 100 Digital On', nm_botao: '100% Digital (Ativar)', cor: '#0284c7', visibilidade: 'sim' },
            { id: 'Abrir PJeCalc', nm_botao: 'Abrir PJe-Calc', cor: '#7c3aed', visibilidade: 'sim' },
            { id: 'Atualizacao Rapida', nm_botao: 'Atualização Rápida', cor: '#9333ea', visibilidade: 'sim' },
            { id: 'Incluir BNDT', nm_botao: 'Incluir BNDT', cor: '#b91c1c', visibilidade: 'sim' },
            { id: 'Excluir BNDT', nm_botao: 'Excluir BNDT', cor: '#15803d', visibilidade: 'sim' },
            { id: 'Abrir BNDT', nm_botao: 'Abrir BNDT', cor: '#475569', visibilidade: 'sim' },
            { id: 'Aplicar Sigilo', nm_botao: 'Sigilo + Visib. Autor', cor: '#6d28d9', visibilidade: 'sim' },
            { id: 'Remover Sigilo', nm_botao: 'Remover Sigilo', cor: '#7e22ce', visibilidade: 'sim' },
            { id: 'Cancelar Conclusao', nm_botao: 'Cancelar Conclusão', cor: '#d97706', visibilidade: 'sim' },
            { id: 'Encerrar Sobrestamento', nm_botao: 'Encerrar Sobrest.', cor: '#ea580c', visibilidade: 'sim' },
            { id: 'Limpar GIGS Vencidos', nm_botao: 'Limpar GIGS Venc.', cor: '#dc2626', visibilidade: 'sim' },
            { id: 'Limpar Gigs Silas', nm_botao: 'Limpar Gigs Silas', cor: '#b91c1c', visibilidade: 'sim' },
            { id: 'Fechar Prazos Abertos', nm_botao: 'Fechar Prazos', cor: '#0284c7', visibilidade: 'sim' },
            { id: 'Remover Chip Prazo', nm_botao: 'Remover Chip Prazo', cor: '#be185d', visibilidade: 'sim' },
            { id: 'Argos Poupa', nm_botao: 'Argos Poupa', cor: '#0f766e', visibilidade: 'sim' }
        ],
        aaVariados: [
            { id: 'Atualizar Timeline', nm_botao: 'Atualizar Timeline', cor: '#0284c7' },
            { id: 'Atualizar Pagina', nm_botao: 'Atualizar Página', cor: '#0369a1' },
            { id: 'Fechar Pagina', nm_botao: 'Fechar Página', cor: '#475569' },
            { id: 'Retificar Excluir Partes', nm_botao: 'Excluir Partes', cor: '#dc2626', visibilidade: 'sim', petPreset: true },
            { id: 'Retificar Incluir PF', nm_botao: 'Incluir PF', cor: '#1d4ed8', visibilidade: 'sim', petPreset: true },
            { id: 'Retificar Incluir PJ', nm_botao: 'Incluir PJ', cor: '#0f766e', visibilidade: 'sim', petPreset: true },
            { id: 'Retificar Incluir Uniao INSS', nm_botao: 'Incluir União (INSS)', cor: '#7c3aed', visibilidade: 'sim', petPreset: true },
            { id: 'Retificar Incluir MPT', nm_botao: 'Incluir MPT', cor: '#6d28d9', visibilidade: 'sim', petPreset: true }
        ]
    };

    const GRUPOS_PADRAO_META = [
        { id: 'despacho', nome: 'Despacho', legacyKey: 'aaDespacho', acaoTipo: 'despacho' },
        { id: 'autogigs', nome: 'GIGS', legacyKey: 'aaAutogigs', acaoTipo: 'autogigs' },
        { id: 'anexar', nome: 'Anexar', legacyKey: 'aaAnexar', acaoTipo: 'anexar' },
        { id: 'comunicacao', nome: 'PEC', legacyKey: 'aaComunicacao', acaoTipo: 'comunicacao' },
        { id: 'movimento', nome: 'Mov.', legacyKey: 'aaMovimento', acaoTipo: 'movimento' },
        { id: 'ferramentas', nome: 'Ferram.', legacyKey: 'aaFerramentas', acaoTipo: 'ferramentas' },
        { id: 'variados', nome: 'Outros', legacyKey: 'aaVariados', acaoTipo: 'variados' },
    ];

    const TIPOS_ACAO_VALIDOS = new Set([
        'despacho', 'autogigs', 'anexar', 'comunicacao', 'movimento', 'ferramentas', 'variados'
    ]);

    function _slugId(nome, fallback) {
        const s = String(nome || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '')
            .toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
        return s || fallback || ('grupo_' + Math.random().toString(36).slice(2, 7));
    }

    function _normalizarItem(item, tipoPadrao) {
        const c = Object.assign({}, item || {});
        const t = String(c.acaoTipo || tipoPadrao || 'despacho').trim().toLowerCase();
        c.acaoTipo = TIPOS_ACAO_VALIDOS.has(t) ? t : (tipoPadrao || 'despacho');
        if (!c.nm_botao) c.nm_botao = c.id || 'Sem nome';
        return c;
    }

    function _legacyParaGrupos(src, fallbackDef) {
        const def = fallbackDef || DEFAULT_CONFIG;
        const grupos = [];
        for (const meta of GRUPOS_PADRAO_META) {
            let lista;
            if (Array.isArray(src[meta.legacyKey])) {
                lista = src[meta.legacyKey];
            } else if ((meta.legacyKey === 'aaFerramentas' || meta.legacyKey === 'aaVariados') && Array.isArray(def[meta.legacyKey])) {
                lista = def[meta.legacyKey];
            } else {
                lista = [];
            }
            grupos.push({
                id: meta.id,
                nome: meta.nome,
                legacyKey: meta.legacyKey,
                itens: lista.map(it => _normalizarItem(it, meta.acaoTipo)),
            });
        }
        return grupos;
    }

    function _normalizarConfig(raw) {
        const def = JSON.parse(JSON.stringify(DEFAULT_CONFIG));
        if (!raw || typeof raw !== 'object') {
            return {
                versao: 2,
                BackupDe: def.BackupDe,
                grupos: _legacyParaGrupos(def, def),
            };
        }
        if (Array.isArray(raw.grupos)) {
            const vistos = new Set();
            const grupos = raw.grupos
                .filter(g => g && typeof g === 'object')
                .map((g, idx) => {
                    const nome = String(g.nome || g.label || `Grupo ${idx + 1}`).trim();
                    let id = String(g.id || _slugId(nome, `grupo_${idx + 1}`)).trim();
                    while (vistos.has(id)) id = `${id}_${idx + 1}`;
                    vistos.add(id);
                    const meta = GRUPOS_PADRAO_META.find(m => m.id === id || m.legacyKey === g.legacyKey);
                    const tipoDefault = meta ? meta.acaoTipo : 'despacho';
                    const itens = Array.isArray(g.itens)
                        ? g.itens.map(it => _normalizarItem(it, tipoDefault))
                        : [];
                    const grp = { id, nome, itens };
                    if (g.legacyKey || (meta && meta.legacyKey)) grp.legacyKey = g.legacyKey || meta.legacyKey;
                    return grp;
                });
            // Auto-merge seguro dos botões petPreset faltantes (sem sobrescrever customizações do usuário)
            const mergeMap = [
                { grpId: 'autogigs', legacyKey: 'aaAutogigs', acaoTipo: 'autogigs' },
                { grpId: 'despacho', legacyKey: 'aaDespacho', acaoTipo: 'despacho' },
                { grpId: 'variados', legacyKey: 'aaVariados', acaoTipo: 'variados' },
            ];
            for (const mm of mergeMap) {
                const alvoGrp = grupos.find(g => g.id === mm.grpId || g.legacyKey === mm.legacyKey);
                if (!alvoGrp || !Array.isArray(def[mm.legacyKey])) continue;
                const existentes = new Set(alvoGrp.itens.map(i => String(i.nm_botao || '').trim().toLowerCase()));
                for (const itDef of def[mm.legacyKey]) {
                    if (!itDef || !itDef.petPreset) continue;
                    const k = String(itDef.nm_botao || '').trim().toLowerCase();
                    if (!existentes.has(k)) {
                        alvoGrp.itens.push(_normalizarItem(itDef, mm.acaoTipo));
                        existentes.add(k);
                    }
                }
            }
            return {
                versao: 2,
                BackupDe: raw.BackupDe || new Date().toLocaleDateString('pt-BR'),
                grupos: grupos.length ? grupos : _legacyParaGrupos(def, def),
            };
        }
        return {
            versao: 2,
            BackupDe: raw.BackupDe || def.BackupDe,
            grupos: _legacyParaGrupos(raw, def),
        };
    }

    function _validarImportacao(parsed) {
        if (!parsed || typeof parsed !== 'object') {
            throw new Error('JSON inválido: objeto esperado.');
        }
        const ehModular = Array.isArray(parsed.grupos) && parsed.grupos.length > 0;
        const ehLegacy = ['aaDespacho', 'aaAutogigs', 'aaAnexar', 'aaComunicacao', 'aaMovimento']
            .some(k => Array.isArray(parsed[k]));
        if (!ehModular && !ehLegacy) {
            throw new Error('JSON não reconhecido (esperado formato PJeActions "grupos" ou backup +PJe com aaDespacho/aaAutogigs/aaAnexar/aaComunicacao/aaMovimento).');
        }
        return _normalizarConfig(parsed);
    }

    window.PjeActionsConfig = {
        STORAGE_KEY,
        GRUPOS_PADRAO_META,
        getDefault() {
            return _normalizarConfig(null);
        },
        normalizar: _normalizarConfig,
        importar(parsed) {
            const norm = _validarImportacao(parsed);
            localStorage.setItem(STORAGE_KEY, JSON.stringify(norm));
            return norm;
        },
        exportar(cfg) {
            const norm = _normalizarConfig(cfg || this.load());
            norm.BackupDe = new Date().toLocaleDateString('pt-BR');
            return norm;
        },
        load() {
            try {
                const raw = localStorage.getItem(STORAGE_KEY);
                if (raw) {
                    const parsed = JSON.parse(raw);
                    if (parsed && (Array.isArray(parsed.grupos) || parsed.aaDespacho || parsed.aaAnexar || parsed.aaAutogigs)) {
                        return _normalizarConfig(parsed);
                    }
                }
            } catch (e) {
                console.warn('[PjeActions] Falha ao ler config do localStorage:', e);
            }
            return this.getDefault();
        },
        save(cfg) {
            const norm = _normalizarConfig(cfg);
            localStorage.setItem(STORAGE_KEY, JSON.stringify(norm));
            return norm;
        },
        reset() {
            localStorage.removeItem(STORAGE_KEY);
            return this.getDefault();
        }
    };
})();
