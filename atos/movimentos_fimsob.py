from datetime import datetime, timezone
from typing import Any, Optional
import logging
import unicodedata
from Fix import espera
from Fix.selectors_pje import BTN_TAREFA_PROCESSO
from Fix.core import safe_click, safe_click_no_scroll
from Fix.browser_suporte import abrir_em_nova_aba, forcar_fechamento_abas_extras

logger = logging.getLogger(__name__)

GIGS_MOV_REATIVADO_OBS = 'xs Abrir chamado - movimento reativado faltante'


def _norm_mov(texto: Any) -> str:
    s = unicodedata.normalize('NFD', str(texto or ''))
    return ''.join(c for c in s if unicodedata.category(c) != 'Mn').lower().strip()


def _tem_movimento_reativado_hoje(itens: list) -> bool:
    agora_local = datetime.now()
    hoje_local = agora_local.strftime('%Y-%m-%d')
    hoje_utc = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    for idx, item in enumerate(itens):
        if not isinstance(item, dict):
            continue
        txt = _norm_mov(item.get('titulo') or item.get('descricao') or item.get('texto') or '')
        if 'reativado o processo' not in txt:
            continue
        dt_str = str(item.get('data') or item.get('dataHora') or item.get('dataInclusao') or '').strip()[:10]
        if not dt_str:
            if idx < 3:
                return True
        elif dt_str in (hoje_local, hoje_utc):
            return True
    return False


def verificar_movimento_reativado_pos_fimsob(
    driver: Any,
    id_processo: Optional[Any] = None,
    *,
    api_tarefas: Any = None,
) -> Optional[bool]:
    """Verifica via API da timeline se o movimento 'Reativado o processo' foi lançado hoje.

    Se não foi lançado, cria GIGS `-1,,xs Abrir chamado - movimento reativado faltante`.
    Retorna True (encontrado), False (ausente -> GIGS acionado) ou None (falha na consulta).
    """
    try:
        from pje_api.gigs import criar_gigs_api, _resolver_client_e_processo

        pid = id_processo or (getattr(api_tarefas, 'id', None) if api_tarefas is not None else None)
        client = None
        if api_tarefas is None or not pid:
            client, pid_res = _resolver_client_e_processo(driver, pid)
            if not pid:
                pid = pid_res

        def _buscar_movimentos() -> Optional[list]:
            if api_tarefas is not None:
                dados = api_tarefas._chamar('GET', '/timeline?buscarDocumentos=false&buscarMovimentos=true')
                return dados if isinstance(dados, list) else None
            if client and pid:
                dados = client.timeline(str(pid), buscarDocumentos=False, buscarMovimentos=True)
                return dados if isinstance(dados, list) else None
            return None

        itens = _buscar_movimentos()
        if itens is None:
            logger.warning('[FIMSOB][REATIVADO] Timeline de movimentos indisponível (proc=%s)', pid)
            return None

        if _tem_movimento_reativado_hoje(itens):
            logger.debug('[FIMSOB][REATIVADO] Movimento "Reativado o processo" confirmado (proc=%s)', pid)
            return True

        espera.pausa(driver, 0.5, 'confirmar movimento reativado na timeline')
        itens_retry = _buscar_movimentos()
        if isinstance(itens_retry, list) and _tem_movimento_reativado_hoje(itens_retry):
            logger.debug('[FIMSOB][REATIVADO] Movimento "Reativado o processo" confirmado na 2a checagem (proc=%s)', pid)
            return True

        res = criar_gigs_api(
            driver,
            -1,
            None,
            GIGS_MOV_REATIVADO_OBS,
            id_processo=pid,
        )
        if res.get('ok'):
            logger.warning(
                '[FIMSOB][REATIVADO] Movimento "Reativado o processo" ausente (proc=%s) — GIGS criado id=%s',
                pid,
                res.get('id'),
            )
        else:
            logger.error(
                '[FIMSOB][REATIVADO] Movimento ausente (proc=%s), mas falhou ao criar GIGS: %s',
                pid,
                res.get('error') or res.get('motivo'),
            )
        return False
    except Exception as e:
        logger.warning('[FIMSOB][REATIVADO] Erro ao verificar movimento reativado: %s', e)
        return None


def mov_fimsob(driver: Any, debug: bool = False, timeout: int = 15) -> bool:
    try:
        url_atual = getattr(driver, 'current_url', '') or ''
        tarefa_aberta = False
        aba_detalhe = None

        if '/aguardandofinal' not in url_atual:
            aba_detalhe = getattr(driver, 'current_window_handle', None)
            btn_abrir_tarefa = espera.elemento(driver, BTN_TAREFA_PROCESSO, teto=timeout)
            if not btn_abrir_tarefa:
                return False

            nova_aba = abrir_em_nova_aba(driver, lambda: safe_click(driver, btn_abrir_tarefa), timeout=timeout)
            if nova_aba:
                driver.switch_to.window(nova_aba)
                if not espera.ate_url(driver, '/aguardandofinal', teto=6):
                    return False
                tarefa_aberta = True
            else:
                if not espera.ate_url(driver, '/aguardandofinal', teto=3):
                    return False

        btn_encerrar = espera.elemento(
            driver,
            'button[mattooltip="Encerrar sobrestamento"][aria-label="Encerrar todos os motivos de sobrestamento"]',
            teto=timeout
        )
        if not btn_encerrar:
            btn_encerrar = espera.elemento(
                driver,
                '//button[contains(.//div[@class="texto-botao-skinny"], "Encerrar sobrestamento")]',
                teto=timeout
            )
        if not btn_encerrar:
            return False

        safe_click_no_scroll(driver, btn_encerrar)
        espera.ate_aparecer(driver, "//span[contains(text(),'Sim')]", teto=timeout)

        btn_sim = espera.elemento(driver, '//button[.//span[contains(text(), "Sim")]]', teto=timeout)
        if not btn_sim:
            btn_sim = espera.elemento(driver, 'button[mat-button][color="primary"] span.mat-button-wrapper', teto=timeout)
        if not btn_sim:
            return False

        safe_click_no_scroll(driver, btn_sim)
        espera.ate_sumir(driver, "//span[contains(text(),'Sim')]", teto=timeout)

        if tarefa_aberta and aba_detalhe:
            try:
                forcar_fechamento_abas_extras(driver, aba_detalhe)
                try:
                    driver.refresh()
                except Exception:
                    pass
            except Exception as e_close:
                logger.warning("[FIMSOB][FECHAR_ABA] falha ao retornar para aba principal: %s", e_close)

        verificar_movimento_reativado_pos_fimsob(driver)
        return True
    except Exception as e:
        logger.warning("[FIMSOB][FALHA] erro ao encerrar sobrestamento: %s", e)
        return False
