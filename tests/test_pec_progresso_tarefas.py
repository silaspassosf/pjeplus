# -*- coding: utf-8 -*-
"""Testes unitários para o controle de progresso por tarefa no fluxo PEC."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

from fluxos.pec.runtime_pec import (
    AtividadePEC,
    obter_chave_tarefa_pec,
    tarefa_ja_executada_pec,
    marcar_tarefa_executada_pec,
    processo_ja_executado_pec,
)


class TestPECProgressoTarefas(unittest.TestCase):

    def setUp(self):
        self.atv_sob = AtividadePEC(
            numero_processo="1000886-64.2019.5.02.0703",
            observacao="xs sob 24",
            status="PENDENTE",
            data_prazo="2026-10-15",
            tipo_gigs="Sobrestamento",
            id_processo=2716938,
        )
        self.atv_exeq = AtividadePEC(
            numero_processo="1000886-64.2019.5.02.0703",
            observacao="xs pec exequente pessoal",
            status="PENDENTE",
            data_prazo="2026-10-15",
            tipo_gigs="Intimação",
            id_processo=2716938,
        )

    def test_obter_chave_tarefa_pec_formatacao(self):
        """Chave de tarefa deve combinar número CNJ formatado e observação normalizada."""
        chave_sob = obter_chave_tarefa_pec(self.atv_sob)
        self.assertEqual(chave_sob, "1000886-64.2019.5.02.0703::xs sob 24")

        chave_exeq = obter_chave_tarefa_pec(self.atv_exeq)
        self.assertEqual(chave_exeq, "1000886-64.2019.5.02.0703::xs pec exequente pessoal")

    def test_obter_chave_tarefa_com_id_atividade(self):
        """Quando id_atividade estiver presente, deve ser incluído na chave."""
        atv_com_id = AtividadePEC(
            numero_processo="10008866420195020703",
            observacao="xs pec exequente pessoal",
            status="PENDENTE",
            data_prazo="2026-10-15",
            tipo_gigs="Intimação",
            id_processo=2716938,
            id_atividade=998877,
        )
        chave = obter_chave_tarefa_pec(atv_com_id)
        self.assertEqual(chave, "1000886-64.2019.5.02.0703::id:998877::xs pec exequente pessoal")

    def test_multiplas_tarefas_mesmo_processo_nao_pulam(self):
        """Executar uma tarefa (ex: xs sob 24) NÃO deve fazer o PEC pular outra tarefa (ex: xs pec exequente pessoal)."""
        progresso = {
            "processos_executados": [],
            "processos_com_erro": [],
            "tarefas_executadas": [],
            "tarefas_com_erro": [],
            "datas_execucao": {},
        }

        # Inicialmente nenhuma tarefa foi executada
        self.assertFalse(tarefa_ja_executada_pec(self.atv_sob, progresso))
        self.assertFalse(tarefa_ja_executada_pec(self.atv_exeq, progresso))

        # Executa e marca a primeira tarefa (xs sob 24)
        with patch('fluxos.pec.runtime_pec.salvar_progresso_pec'):
            marcar_tarefa_executada_pec(self.atv_sob, progresso, status="SUCESSO")

        # Agora xs sob 24 está executada, mas xs pec exequente pessoal NÃO!
        self.assertTrue(tarefa_ja_executada_pec(self.atv_sob, progresso))
        self.assertFalse(tarefa_ja_executada_pec(self.atv_exeq, progresso))

        # Executa e marca a segunda tarefa (xs pec exequente pessoal)
        with patch('fluxos.pec.runtime_pec.salvar_progresso_pec'):
            marcar_tarefa_executada_pec(self.atv_exeq, progresso, status="SUCESSO")

        # Agora ambas constam como executadas
        self.assertTrue(tarefa_ja_executada_pec(self.atv_sob, progresso))
        self.assertTrue(tarefa_ja_executada_pec(self.atv_exeq, progresso))

    def test_tarefa_executada_ontem_nao_e_pulada_hoje(self):
        """Entrada de ONTEM (mesmo id_atividade e observação) não pode bloquear a execução de hoje.

        Regressão: um atalho `if chave in tarefas_executadas: return True` antes do guard de
        data pulava a tarefa mesmo com data de execução de ontem.
        """
        atv = AtividadePEC(
            numero_processo="1001439-72.2023.5.02.0703",
            observacao="SILAS - Teimosinha",
            status="PENDENTE",
            data_prazo="2026-11-05",
            tipo_gigs="Intimação",
            id_processo=25246033,
            id_atividade=25246033,
        )
        chave = obter_chave_tarefa_pec(atv)
        ontem = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
        hoje = datetime.now().strftime('%Y-%m-%d')

        progresso = {
            "processos_executados": [],
            "processos_com_erro": [],
            "tarefas_executadas": [chave],
            "tarefas_com_erro": [],
            "datas_execucao": {chave: ontem},
        }
        # Executada ontem -> deve rodar de novo hoje
        self.assertFalse(tarefa_ja_executada_pec(atv, progresso))

        # Executada hoje -> não repete
        progresso["datas_execucao"][chave] = hoje
        self.assertTrue(tarefa_ja_executada_pec(atv, progresso))

    def test_protocolo_inconclusivo_fica_bloqueado_para_conferencia(self):
        import re
        from fluxos.pec import runtime_pec as runtime

        self.atv_sob.observacao = 'xs teimosinha'
        self.atv_sob.id_atividade = 123
        progresso = {'tarefas_executadas': [], 'tarefas_com_erro': [],
                     'processos_executados': [], 'processos_com_erro': [], 'datas_execucao': {}}
        resposta = {'status': 'pendente_conferencia',
                    'minuta_1': {'salva': True, 'codigo_minuta': 101},
                    'minuta_2': {'salva': True, 'codigo_minuta': 102},
                    'protocolos': {'minuta_1': 'P1'}}
        acao = MagicMock(return_value=resposta)
        orquestrador = runtime.PECOrquestrador(MagicMock())
        orquestrador.api.fetch_atividades_vencidas = MagicMock(return_value=[self.atv_sob])

        def lote(drv, items, spec):
            item = items[0]
            self.assertFalse(spec.should_skip(item))
            resultado = spec.executar(drv, item)
            self.assertFalse(resultado['ok'])
            spec.persist_result(item, resultado)
            self.assertTrue(spec.should_skip(item))
            return {'processados': 0, 'erro': 1}

        with patch.object(runtime, 'carregar_progresso_pec', return_value=progresso), \
             patch.object(runtime, 'salvar_progresso_pec'), \
             patch.object(runtime, 'marcar_processo_executado_unificado'), \
             patch.object(runtime, 'determinar_regra', return_value=(re.compile('teimosinha'), 'sisbajud_teimosinha', acao)), \
             patch('Fix.motor_fluxo.executar_fluxo_lote', side_effect=lote):
            orquestrador.executar(filtro_d1=False)
        self.assertIn('1000886-64.2019.5.02.0703::xs teimosinha', progresso['tarefas_sisb_pendentes'])
        self.assertEqual(acao.call_count, 1)
        self.assertTrue(runtime.tarefa_sisb_pendente_conferencia_pec(self.atv_sob, progresso))
        self.atv_sob.id_atividade = 456
        self.assertTrue(runtime.tarefa_sisb_pendente_conferencia_pec(self.atv_sob, progresso))

    def test_marcar_tarefa_com_erro(self):
        """Tarefa com erro deve ser registrada em tarefas_com_erro e não bloquear execução futura."""
        progresso = {
            "processos_executados": [],
            "processos_com_erro": [],
            "tarefas_executadas": [],
            "tarefas_com_erro": [],
            "datas_execucao": {},
        }

        with patch('fluxos.pec.runtime_pec.salvar_progresso_pec'):
            marcar_tarefa_executada_pec(self.atv_exeq, progresso, status="ERRO", detalhes="Timeout de rede")

        self.assertIn("1000886-64.2019.5.02.0703::xs pec exequente pessoal", progresso["tarefas_com_erro"])
        self.assertNotIn("1000886-64.2019.5.02.0703::xs pec exequente pessoal", progresso["tarefas_executadas"])
        # Como não teve sucesso, tarefa_ja_executada_pec retorna False permitindo retry
        self.assertFalse(tarefa_ja_executada_pec(self.atv_exeq, progresso))


if __name__ == '__main__':
    unittest.main()
