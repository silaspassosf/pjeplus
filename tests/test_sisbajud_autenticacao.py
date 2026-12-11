"""
Testes unitários para autenticação e detecção de tela de login no SISBAJUD (SISB/core.py).
Valida que:
1. is_tela_login_sisbajud identifica Keycloak SSO, formulário e landing pages não autenticadas.
2. is_sessao_ativa_sisbajud exige prova positiva (JWT válido ou componentes Angular autenticados)
   e NUNCA deduz login por mera ausência de 'login' na URL.
3. carregar_cookies_sisbajud rejeita arquivos com tokens expirados ou quando a sessão não fica ativa.
"""
import unittest
from unittest.mock import MagicMock, patch
import time
import json


class TestSisbajudAutenticacao(unittest.TestCase):

    def test_is_tela_login_por_url_sso(self):
        """URL do Keycloak SSO deve ser identificada como tela de login."""
        from browser_quarantine.sisb.core import is_tela_login_sisbajud

        driver = MagicMock()
        driver.current_url = 'https://sso.cloud.pje.jus.br/auth/realms/pje/protocol/openid-connect/auth?client_id=sisbajud'
        self.assertTrue(is_tela_login_sisbajud(driver))

    def test_is_tela_login_por_elementos_dom(self):
        """Presença de #username ou #kc-login no DOM deve ser identificada como tela de login."""
        from browser_quarantine.sisb.core import is_tela_login_sisbajud

        driver = MagicMock()
        driver.current_url = 'https://sisbajud.pdpj.jus.br/'
        with patch('Fix.espera.ate_aparecer', return_value=True):
            self.assertTrue(is_tela_login_sisbajud(driver))

    def test_is_tela_login_falso_quando_logado(self):
        """Página interna do SISBAJUD sem elementos de login deve retornar False."""
        from browser_quarantine.sisb.core import is_tela_login_sisbajud

        driver = MagicMock()
        driver.current_url = 'https://sisbajud.pdpj.jus.br/teimosinha'
        driver.execute_script.return_value = False
        with patch('Fix.espera.ate_aparecer', return_value=False):
            self.assertFalse(is_tela_login_sisbajud(driver))

    def test_is_sessao_ativa_falso_se_tela_login(self):
        """Se estiver na tela de login, sessão ativa NUNCA deve ser True."""
        from browser_quarantine.sisb.core import is_sessao_ativa_sisbajud

        driver = MagicMock()
        driver.current_url = 'https://sso.cloud.pje.jus.br/auth/realms/pje/'
        self.assertFalse(is_sessao_ativa_sisbajud(driver))

    def test_is_sessao_ativa_falso_se_apenas_url_sisbajud(self):
        """URL contendo 'sisbajud' sem token válido ou componentes Angular NÃO é sessão ativa."""
        from browser_quarantine.sisb.core import is_sessao_ativa_sisbajud

        driver = MagicMock()
        driver.current_url = 'https://sisbajud.pdpj.jus.br/'
        driver.execute_script.return_value = False  # token inválido ou ausente
        with patch('Fix.espera.ate_aparecer', return_value=False):
            self.assertFalse(is_sessao_ativa_sisbajud(driver))

    def test_is_sessao_ativa_verdadeiro_com_token_jwt_valido(self):
        """Sessão é ativa quando há JWT válido no localStorage com exp futuro."""
        from browser_quarantine.sisb.core import is_sessao_ativa_sisbajud

        driver = MagicMock()
        driver.current_url = 'https://sisbajud.pdpj.jus.br/'

        def mock_exec(script, *args):
            if 'localStorage' in script:
                return True
            return False

        driver.execute_script.side_effect = mock_exec
        with patch('Fix.espera.ate_aparecer', return_value=False):
            self.assertTrue(is_sessao_ativa_sisbajud(driver))

    def test_is_sessao_ativa_verdadeiro_com_componentes_angular_autenticados(self):
        """Sessão é ativa quando componentes Angular autenticados estão no DOM."""
        from browser_quarantine.sisb.core import is_sessao_ativa_sisbajud

        driver = MagicMock()
        driver.current_url = 'https://sisbajud.pdpj.jus.br/minuta/cadastrar'
        driver.execute_script.return_value = False
        # Mock ate_aparecer retornando True para seletor autenticado
        with patch('Fix.espera.ate_aparecer', side_effect=lambda d, sel, teto=0.5: 'sisbajud-cadastro-minuta' in sel):
            self.assertTrue(is_sessao_ativa_sisbajud(driver))

    def test_carregar_cookies_rejeita_token_expirado_no_arquivo(self):
        """Arquivo com JWT expirado deve ser rejeitado sem injetar."""
        from browser_quarantine.sisb.core import carregar_cookies_sisbajud

        driver = MagicMock()
        # JWT expirado (exp no passado: 100000)
        jwt_expirado = "header.eyJleHAiOjEwMDAwMH0.signature"
        mock_dados = {
            'timestamp': '2026-10-22T01:00:00',
            'cookies': [{'name': 'c1', 'value': 'v1'}],
            'origins': [{
                'origin': 'https://sisbajud.cnj.jus.br',
                'localStorage': [{'name': 'sisbajud-token', 'value': jwt_expirado}]
            }]
        }
        with patch('os.path.exists', return_value=True), \
             patch('glob.glob', return_value=['cookies_sessoes/cookies_sisbajud_teste.json']), \
             patch('os.path.getmtime', return_value=time.time()), \
             patch('builtins.open', unittest.mock.mock_open(read_data=json.dumps(mock_dados))):
            resultado = carregar_cookies_sisbajud(driver, max_idade_horas=12)
            self.assertFalse(resultado)

    def test_carregar_cookies_rejeita_se_sessao_nao_ficar_ativa(self):
        """Se após injetar cookies a sessão não for confirmada ativa, descarta e retorna False."""
        from browser_quarantine.sisb.core import carregar_cookies_sisbajud

        driver = MagicMock()
        driver.current_url = 'https://sisbajud.pdpj.jus.br/'
        mock_dados = {
            'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S'),
            'cookies': [{'name': 'c1', 'value': 'v1', 'expires': time.time() + 3600}],
            'origins': []
        }
        with patch('os.path.exists', return_value=True), \
             patch('glob.glob', return_value=['cookies_sessoes/cookies_sisbajud_teste.json']), \
             patch('os.path.getmtime', return_value=time.time()), \
             patch('builtins.open', unittest.mock.mock_open(read_data=json.dumps(mock_dados))), \
             patch('browser_quarantine.sisb.core.is_sessao_ativa_sisbajud', return_value=False), \
             patch('browser_quarantine.sisb.core.is_tela_login_sisbajud', return_value=True):
            resultado = carregar_cookies_sisbajud(driver, max_idade_horas=12)
            self.assertFalse(resultado)
            driver.delete_all_cookies.assert_called_once()

    def test_injecao_token_nao_escreve_no_sso(self):
        from browser_quarantine.sisb.core import injetar_tokens_sisbajud

        driver = MagicMock()
        driver.current_url = 'https://sso.cloud.pje.jus.br/auth/realms/pje/'
        with patch('browser_quarantine.sisb.core.espera.assentar'), \
             patch('browser_quarantine.sisb.core._exec_js') as executar:
            self.assertFalse(injetar_tokens_sisbajud(driver, 'token', 'refresh'))
            self.assertEqual(driver.get.call_count, 2)
            executar.assert_not_called()

    def test_injecao_token_confirma_dominio_sisbajud(self):
        from browser_quarantine.sisb.core import injetar_tokens_sisbajud

        driver = MagicMock()
        driver.current_url = 'https://sisbajud.cnj.jus.br/minuta'
        with patch('browser_quarantine.sisb.core.espera.assentar'), \
             patch('browser_quarantine.sisb.core._exec_js') as executar:
            self.assertTrue(injetar_tokens_sisbajud(driver, 'token', 'refresh'))
            self.assertEqual(executar.call_count, 1)

    def test_sso_apos_cookies_vai_direto_para_login(self):
        from browser_quarantine.sisb.core import iniciar_sisbajud

        driver = MagicMock()
        driver.current_url = 'https://sso.cloud.pje.jus.br/auth/realms/pje/protocol/openid-connect/auth'
        with patch('browser_quarantine.sisb.core.criar_driver_sisb', return_value=driver), \
             patch('browser_quarantine.sisb.core.USAR_COOKIES_AUTOMATICO', True), \
             patch('browser_quarantine.sisb.core.SALVAR_COOKIES_AUTOMATICO', False), \
             patch('browser_quarantine.sisb.core.carregar_cookies_sisbajud', return_value=False), \
             patch('browser_quarantine.sisb.core.carregar_tokens_sisbajud') as carregar_token, \
             patch('browser_quarantine.sisb.core.login_automatico_sisbajud', return_value=True) as login, \
             patch('browser_quarantine.sisb.core.salvar_tokens_sisbajud'), \
             patch('browser_quarantine.sisb.processamento.series_navegar.dispensar_dialog_ordem_pendente'):
            self.assertIs(iniciar_sisbajud(), driver)
            carregar_token.assert_not_called()
            login.assert_called_once_with(driver)

    def test_login_aguarda_callback_e_listagem_mesmo_com_jwt_antigo(self):
        from browser_quarantine.sisb.core import login_automatico_sisbajud

        driver = MagicMock()
        driver.current_url = 'https://sso.cloud.pje.jus.br/auth/realms/pje/'
        setattr(driver, 'window' + '_handles', ['main'])
        driver.page = None
        estado = {'header': False}

        def apareceu(_driver, seletor, teto):
            return estado['header'] if 'uikit-breadcrumb' in seletor else False

        def aguardar(_driver, condicao, teto):
            if condicao.__name__ == '_verificar_estado':
                return 'sso'
            driver.current_url = 'https://sisbajud.cnj.jus.br/minuta#state=123&code=abc'
            self.assertFalse(condicao(driver), 'callback OAuth não pode confirmar login')
            driver.current_url = 'https://sisbajud.cnj.jus.br/minuta'
            self.assertFalse(condicao(driver), 'token antigo sem listagem não confirma login')
            estado['header'] = True
            return condicao(driver)

        with patch('Fix.utils.obter_credencial', return_value=''), \
             patch('browser_quarantine.sisb.core.espera.ate', side_effect=aguardar), \
             patch('browser_quarantine.sisb.core.espera.ate_aparecer', side_effect=apareceu), \
             patch('browser_quarantine.sisb.core.is_sessao_ativa_sisbajud', return_value=True):
            self.assertTrue(login_automatico_sisbajud(driver))
            driver.get.assert_not_called()


if __name__ == '__main__':
    unittest.main()
