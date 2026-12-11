"""PEC - Regras de Execucao"""

import logging
import math
import re
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from atos.judicial import ato_fal, ato_prov, ato_termoS
from atos.movimentos import def_chip, mov_sob, mov_fimsob
from core.rule_registry import RuleRegistry, adapt_action as _w
from Fix.browser_suporte import _sub_elemento
from Fix.abas import aguardar_nova_aba
from Fix.extracao import extrair_direto, extrair_documento, extrair_pdf, criar_gigs, bndt
from Fix.core import (
    aguardar_renderizacao_nativa,
    esperar_elemento,
    safe_click,
    safe_click_no_scroll,
)
from Fix.facade_publica import carregar_js
from Fix.selectors_pje import BTN_TAREFA_PROCESSO
from Fix.utils import normalizar_texto
from Fix import espera

logger = logging.getLogger(__name__)


# xs sigilo: bucket próprio, processado antes de todas as outras observações
# Sobrestamento vencido deve ser processado por ÚLTIMO, imediatamente antes de SISBAJUD
BUCKET_ORDEM = ['xs_sigilo', 'xs_sob', 'carta', 'comunicacoes', 'outros', 'sobrestamento', 'sisbajud_teimosinha', 'sisbajud_resultado']


def _atv_get(atv: Any, chave: str, default: Any = None) -> Any:
    """Lê atributo de `AtividadePEC` ou chave de `dict` sem assumir tipo."""
    if atv is None:
        return default
    if isinstance(atv, dict):
        return atv.get(chave, default)
    return getattr(atv, chave, default)


def _normalizar_resultado_acao(resultado: Any) -> Any:
    """Converte sucesso implicito em retorno explicito sem esconder False."""
    if resultado is None:
        return True
    if isinstance(resultado, tuple):
        # wrappers de ato retornam (sucesso, sigilo_ativado): só o 1º item indica sucesso
        return len(resultado) > 0 and bool(resultado[0])
    return resultado


def _executar_passos(*passos) -> Any:
    """Executa passos em sequencia, interrompendo em False explicito."""
    ultimo_resultado: Any = True
    for passo in passos:
        raw = passo()
        if isinstance(raw, tuple):
            if not (len(raw) > 0 and bool(raw[0])):
                return False
            continue
        resultado = _normalizar_resultado_acao(raw)
        if resultado is False:
            return False
        if resultado is not True:
            ultimo_resultado = resultado
    return ultimo_resultado

def _xs_ord(driver, atv=None):
    """xs ord: notificação inicial (modelo zordd). O wrapper indicado é sempre usado;"""
    from atos.wrappers_pec import pec_ord
    from atos.wrappers_mov import mov_aud
    from atos.comunicacao_destinatarios import detectar_pjdp_processo
    pjdp_on = bool(detectar_pjdp_processo(driver))
    if pjdp_on:
        logger.info('[xs_ord] PJDP detectada no polo passivo -> flag pjdp=True no pec_ord')
    return _executar_passos(
        lambda: pec_ord(driver, pjdp=pjdp_on),
        lambda: mov_aud(driver),
    )


def _xs_sum(driver, atv=None):
    """xs sum: notificação inicial (modelo zsumd). O wrapper indicado é sempre usado;"""
    from atos.wrappers_pec import pec_sum
    from atos.wrappers_mov import mov_aud
    from atos.comunicacao_destinatarios import detectar_pjdp_processo
    pjdp_on = bool(detectar_pjdp_processo(driver))
    if pjdp_on:
        logger.info('[xs_sum] PJDP detectada no polo passivo -> flag pjdp=True no pec_sum')
    return _executar_passos(
        lambda: pec_sum(driver, pjdp=pjdp_on),
        lambda: mov_aud(driver),
    )


def _xs_ordv(driver, atv=None):
    """xs ordv: notificação inicial vara com detecção de PJDP."""
    from atos.wrappers_pec import pec_ordv
    from atos.comunicacao_destinatarios import detectar_pjdp_processo
    pjdp_on = bool(detectar_pjdp_processo(driver))
    if pjdp_on:
        logger.info('[xs_ordv] PJDP detectada no polo passivo -> flag pjdp=True no pec_ordv')
    return pec_ordv(driver, pjdp=pjdp_on)


def _xs_sumv(driver, atv=None):
    """xs sumv: notificação inicial vara com detecção de PJDP."""
    from atos.wrappers_pec import pec_sumv
    from atos.comunicacao_destinatarios import detectar_pjdp_processo
    pjdp_on = bool(detectar_pjdp_processo(driver))
    if pjdp_on:
        logger.info('[xs_sumv] PJDP detectada no polo passivo -> flag pjdp=True no pec_sumv')
    return pec_sumv(driver, pjdp=pjdp_on)


def _def_sob(driver, atv):
    """Sobrestamento vencido — requer numero_processo e observacao do atv."""
    return def_sob(driver, _atv_get(atv, 'numero_processo'), _atv_get(atv, 'observacao'))


def _pz_idpj(driver, atv):
    """pz idpj: cria gigs xs pec id + ato IDPJ."""
    from atos.judicial import ato_idpj
    def _run_idpj():
        r = ato_idpj(driver)
        return r[0] if isinstance(r, tuple) else r

    return _executar_passos(
        lambda: criar_gigs(driver, "1", "", "xs pec id"),
        _run_idpj
    )


def _mddid(driver, atv):
    """mdd id: pec_mddsent + pec_editalsent."""
    from atos.wrappers_pec import pec_mddsent, pec_editalsent
    ok = _normalizar_resultado_acao(pec_mddsent(driver))
    if ok is False:
        return False
    # fechar a aba de minutas do mandado — sem ela o Angular ainda
    aguardar_renderizacao_nativa(driver, timeout=10)
    return _normalizar_resultado_acao(pec_editalsent(driver))


def _mdd_pgto(driver, atv=None):
    """mandado pgto / mdd pgto: pec_mddpg + GIGS (1, '', 'xs edital pgto') + ato_antes."""
    from atos.wrappers_pec import pec_mddpg
    from atos.wrappers_ato import ato_antes

    def _run_pec():
        ok = _normalizar_resultado_acao(pec_mddpg(driver))
        if ok is False:
            return False
        aguardar_renderizacao_nativa(driver, timeout=10)
        return ok

    def _run_ato_antes():
        r = ato_antes(driver)
        return r[0] if isinstance(r, tuple) else r

    return _executar_passos(
        _run_pec,
        lambda: criar_gigs(driver, "1", "", "xs edital pgto"),
        _run_ato_antes,
    )


def _xs_meios(driver, atv):
    """xs meios: ato meios + inclusao BNDT."""
    from atos.judicial import ato_meios
    return _executar_passos(
        lambda: ato_meios(driver),
        lambda: bndt(driver, inclusao=True),
    )


def _xs_dev_cp(driver, atv=None):
    """xs dev cp: baixarCP (criar PDF) + anex_devcp (anexar devolução de carta precatória)."""
    from Fix.core import baixarCP
    from Fix.browser_suporte import forcar_fechamento_abas_extras
    from atos.anexos.anexos_wrappers import anex_devcp

    numero_processo = _atv_get(atv, 'numero_processo')

    if not baixarCP(driver, log=True, numero_processo=numero_processo):
        logger.error('[PEC][XS_DEV_CP] baixarCP() retornou False para %s — abortando', numero_processo)
        return False

    aba_processo = driver.current_window_handle
    try:
        sucesso_juntada = anex_devcp(driver, numero_processo=numero_processo, debug=True)
    finally:
        try:
            forcar_fechamento_abas_extras(driver, aba_processo)
        except Exception as e_aba:
            logger.error('[PEC][XS_DEV_CP] Falha ao normalizar abas após anex_devcp(): %s', e_aba)

    return _normalizar_resultado_acao(sucesso_juntada)


def _reitmdd(driver, atv=None):
    """reitmdd / xs reitmdd: cria GIGS (1, '', 'xs mdd pos dom') + ato_reitmd."""
    from atos.wrappers_ato import ato_reitmd

    def _run_ato():
        r = ato_reitmd(driver)
        return r[0] if isinstance(r, tuple) else r

    return _executar_passos(
        lambda: criar_gigs(driver, "1", "", "xs mdd pos dom"),
        _run_ato,
    )


def _xs_socio(driver, atv):
    """xs socio: termo socio + inclusao BNDT."""
    from atos.wrappers_ato import ato_termoS
    return _executar_passos(
        lambda: ato_termoS(driver),
        lambda: bndt(driver, inclusao=True),
    )


def _empresa_termo(driver, atv):
    """empresa termo: termo empresa + inclusao BNDT."""
    from atos.wrappers_ato import ato_termoE
    return _executar_passos(
        lambda: ato_termoE(driver),
        lambda: bndt(driver, inclusao=True),
    )


def _ato_pagto(driver, atv=None):
    """pagto desp: ato_pagto (Despacho pagamento após IDPJ)."""
    from atos.wrappers_ato import ato_pagto
    r = ato_pagto(driver)
    return r[0] if isinstance(r, tuple) else (True if r is None else r)


def _sob_n(driver, atv):
    """sob/xs N: def_chip + mov_sob com propagação de falha."""
    from atos.movimentos import def_chip, mov_sob
    import logging
    _log = logging.getLogger("fluxos.pec._sob_n")

    try:
        def_chip(driver)
    except Exception as e:
        _log.warning(f'[SOB] def_chip falhou (não crítico): {e}')

    num_proc = _atv_get(atv, 'numero_processo')
    obs = _atv_get(atv, 'observacao')
    try:
        ok = mov_sob(driver, num_proc, obs, debug=True)
        if not ok:
            _log.error(f'[SOB] mov_sob FALHOU para {num_proc} com obs="{obs}"')
            return False
        apagar_gigs_alvo(driver, atv)
        return True
    except Exception as e:
        _log.error(f'[SOB] mov_sob EXCEÇÃO para {num_proc}: {e}')
        import traceback
        _log.error(traceback.format_exc())
        return False


_shared_driver_sisb = None

def _executar_sisbajud(driver, atv, fn_sisb):
    """Executa o fluxo completo PJE -> SISBAJUD para acoes SISBAJUD usando driver compartilhado."""
    global _shared_driver_sisb
    # (NameError: extrair_dados_processo). O import aqui evita depender do topo.
    from Fix.extracao import extrair_dados_processo
    from browser_quarantine.sisb.core import iniciar_sisbajud

    dados_processo = extrair_dados_processo(driver)
    if not dados_processo:
        logger.error('[SISBAJUD] Falha ao extrair dados do processo')
        raise RuntimeError('Falha ao extrair dados do processo para SISBAJUD')

    if _shared_driver_sisb is None:
        logger.info('[SISBAJUD] Inicializando novo driver compartilhado')
        _shared_driver_sisb = iniciar_sisbajud(driver_pje=driver, extrair_dados=False)
    else:
        try:
            _ = getattr(_shared_driver_sisb, 'window_handles', None)
        except Exception:
            logger.info('[SISBAJUD] Driver compartilhado morto. Reinicializando...')
            _shared_driver_sisb = iniciar_sisbajud(driver_pje=driver, extrair_dados=False)

    if not _shared_driver_sisb:
        raise RuntimeError('Falha ao iniciar o driver SISBAJUD')

    try:
        logger.info('[SISBAJUD] Iniciando ação %s para o processo %s',
                    getattr(fn_sisb, '__name__', type(fn_sisb).__name__),
                    _atv_get(atv, 'numero_processo', '?'))
        resultado = fn_sisb(
            _shared_driver_sisb,
            dados_processo=dados_processo,
            driver_pje=driver,
            log=True,
            fechar_driver=False
        )
    except Exception as e:
        logger.error(f'[SISBAJUD] Exceção durante a execução de {fn_sisb.__name__}: {e}')
        raise

    # LACO PJe -> SISB -> PJe: o callback roda no driver SISBAJUD, mas a juntada e
    try:
        logger.info('[SISBAJUD][LACO] fim do item %s — PJe em: %s',
                    _atv_get(atv, 'numero_processo', '?'), getattr(driver, 'current_url', ''))
    except Exception:
        pass

    if isinstance(resultado, dict) and resultado.get('status') == 'erro':
        raise RuntimeError(f'SISBAJUD falhou: {resultado.get("erros")}')

    return resultado


def fechar_driver_sisbajud_compartilhado():
    """Fecha o driver compartilhado do SISBAJUD de forma segura ao final do fluxo."""
    global _shared_driver_sisb
    if _shared_driver_sisb:
        logger.info('[SISBAJUD] Encerrando driver compartilhado do SISBAJUD.')
        try:
            _shared_driver_sisb.quit()
        except Exception as e:
            logger.debug(f'[SISBAJUD] Erro ignorado ao fechar driver: {e}')
        finally:
            _shared_driver_sisb = None


def _obs_da_atividade(atv) -> str:
    return str(_atv_get(atv, 'observacao', '') or '')


def _minuta_bloqueio_api_first(driver, atv, prazo_dias):
    from browser_quarantine.sisb.api_series import (
        _dados_sem_calculo,
        filtrar_reus_teimosinha,
        interpretar_observacao_teimosinha,
        minuta_bloqueio_via_api,
    )
    from browser_quarantine.sisb.core import minuta_bloqueio_amanha

    obs = _obs_da_atividade(atv)
    regra_obs = interpretar_observacao_teimosinha(obs)
    protocolar_auto = bool(regra_obs.get('protocolar', True))

    def _fn(d, dados_processo, driver_pje, log, fechar_driver):
        dados_alvo = dict(dados_processo or {})
        reus_orig = list(dados_alvo.get('reu') or [])
        autores_orig = list(dados_alvo.get('autor') or [])
        dados_alvo['_reus_orig'] = reus_orig

        if regra_obs.get('alvo_autor') and autores_orig:
            # Quando parâmetro da teimosinha é "autor", o autor vira executado e a 1ª reclamada vira exequente
            dados_alvo['reu'] = autores_orig
            if reus_orig:
                dados_alvo['autor'] = [reus_orig[0]]
            logger.info(
                '[SISBAJUD][OBS] obs=%r alvo_autor=True -> invertendo polos (executado=autor, exequente=1ª reclamada)',
                obs,
            )
            reus_filtrados = autores_orig
        else:
            reus_filtrados = filtrar_reus_teimosinha(reus_orig, regra_obs)
            excluidos_obs = [r for r in reus_orig if r not in reus_filtrados]
            resto_obs = str((regra_obs or {}).get('resto') or '')
            if excluidos_obs and re.search(r'\b(?:falid[ao]s?|falencia|massa\s+falida|recuperacao\s+judicial)\b', resto_obs):
                dados_alvo['_reus_excluidos_falencia'] = excluidos_obs
            if not regra_obs.get('regra_direta', True):
                logger.info(
                    '[SISBAJUD][OBS] obs=%r regra_direta=False protocolar=%s motivo=%s reus=%d->%d',
                    obs, protocolar_auto, regra_obs.get('motivo'), len(reus_orig), len(reus_filtrados),
                )
                if (
                    (regra_obs.get('indices_incluir') is not None or regra_obs.get('indices_excluir'))
                    and not reus_filtrados
                    and not dados_alvo.get('_reus_excluidos_falencia')
                ):
                    return {
                        'status': 'erro',
                        'erros': [f"Filtro de observação ({regra_obs.get('motivo')}) resultou em 0 réus (total={len(reus_orig)})"],
                    }
            dados_alvo['reu'] = reus_filtrados

        sem_calculo = _dados_sem_calculo(dados_alvo)
        protocolar_efetivo = protocolar_auto and not sem_calculo
        if sem_calculo:
            logger.warning('[SISBAJUD][OBS] Sem cálculo ou valor padrão 33,33 — minuta será salva sem protocolo/assinatura')
        res_api = minuta_bloqueio_via_api(
            driver=d, dados_processo=dados_alvo, driver_pje=driver_pje,
            log=log, prazo_dias=prazo_dias, protocolar=protocolar_efetivo, observacao=obs,
        )
        if isinstance(res_api, dict) and res_api.get('status') == 'concluido':
            return res_api
        salvou_alguma = False
        if isinstance(res_api, dict):
            salvou_alguma = any((res_api.get(k) or {}).get('salva') for k in ('minuta_1', 'minuta_2'))
        if salvou_alguma:
            logger.info('[SISBAJUD][API] Minuta parcial via API — sem fallback DOM para evitar duplicidade')
            return res_api
        logger.info('[SISBAJUD][API] Minuta via API não concluída (%s) — fallback DOM',
                    res_api.get('erros') if isinstance(res_api, dict) else res_api)
        return minuta_bloqueio_amanha(d, dados_alvo, driver_pje, log, fechar_driver, prazo_dias=prazo_dias)

    return _executar_sisbajud(driver, atv, _fn)


def _sisbajud_minuta(driver, atv):
    return _minuta_bloqueio_api_first(driver, atv, 30)


def _sisbajud_minuta_60(driver, atv):
    return _minuta_bloqueio_api_first(driver, atv, 60)


def _sisbajud_processar_ordem(driver, atv):
    from browser_quarantine.sisb.api_series import processar_ordem_via_api
    return _executar_sisbajud(driver, atv, processar_ordem_via_api)


def _sisbajud_extrair_dados(driver, atv):
    from browser_quarantine.sisb.api_dados import executar_extracao_dados_sisb_api
    obs = _obs_da_atividade(atv)
    return _executar_sisbajud(
        driver, atv,
        lambda d, dados_processo, driver_pje, log, fechar_driver:
            executar_extracao_dados_sisb_api(
                d, dados_processo, driver_pje=driver_pje,
                observacao=obs, log=log, fechar_driver=fechar_driver,
            ),
    )


def _audx_mov_int(driver, atv):
    """audx: movimenta diretamente para destino Audiencia via API."""
    from atos.movimentos_fluxo import movimentar_inteligente
    return _normalizar_resultado_acao(movimentar_inteligente(driver, 'Audiencia'))


def _carta_exec(driver, atv):
    """xs carta: carrega a implementação real sob demanda."""
    from fluxos.pec.carta_execucao import carta
    return bool(carta(driver))


def _xs_parcial(driver, atv):
    """xs parcial: carrega ato_bloq via export público atual."""
    from atos import ato_bloq
    return _normalizar_resultado_acao(ato_bloq(driver))


def _norm_obs_gigs(texto: Any) -> str:
    """Normaliza observação de GIGS (sem acentos, minúscula, espaços colapsados)."""
    import unicodedata
    s = unicodedata.normalize('NFKD', str(texto or ''))
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r'\s+', ' ', s).strip().lower()


def apagar_gigs_alvo(
    driver: Any,
    atv: Any = None,
    observacao: Optional[str] = None,
    *,
    apenas_exato: bool = False,
    dry_run: bool = False,
    log: bool = True,
) -> bool:
    """Apaga via API SOMENTE o GIGS que casa com a observação alvo da regra.

    Estratégia segura (nunca apaga GIGS de outras observações):
    1. Se `atv` traz `id_atividade` e sua `observacao` casa com `observacao` alvo
       (ou nenhuma `observacao` diferente foi passada), exclui diretamente esse
       `id_atividade` via `DELETE /pje-gigs-api/api/atividade/{id}`.
    2. Caso contrário, lista `atividades_gigs(id_processo)` via API, prioriza
       match exato da observação normalizada (ou substring se `apenas_exato=False`),
       e exclui exclusivamente as atividades casadas.
    """
    from Fix.core import extrair_id_processo
    from Fix.variaveis import cliente_para

    id_atv = _atv_get(atv, 'id_atividade') or (_atv_get(atv, 'id') if isinstance(atv, dict) else None)
    id_proc = _atv_get(atv, 'id_processo')
    obs_atv = str(_atv_get(atv, 'observacao', '') or '')

    obs_alvo_bruta = observacao if observacao is not None else obs_atv
    obs_alvo = _norm_obs_gigs(obs_alvo_bruta)
    if not obs_alvo:
        if log:
            logger.warning('[PEC][GIGS] apagar_gigs_alvo abortado: observação alvo vazia.')
        return False

    try:
        client = cliente_para(driver)
    except Exception as e:
        if log:
            logger.error(f'[PEC][GIGS] Falha ao obter cliente API para apagar GIGS: {e}')
        return False

    obs_atv_norm = _norm_obs_gigs(obs_atv)
    casa_atv = bool(
        obs_atv_norm
        and (
            obs_atv_norm == obs_alvo
            or (not apenas_exato and (obs_alvo in obs_atv_norm or obs_atv_norm in obs_alvo))
        )
    )

    if id_atv is not None and (observacao is None or casa_atv):
        if dry_run:
            if log:
                logger.info(f'[PEC][GIGS][DRY-RUN] Excluiria id_atividade={id_atv} (obs={obs_atv!r})')
            return True
        try:
            res = client.excluir_atividade_gigs(id_atv)
            if res.get('ok'):
                if log:
                    logger.info(
                        f'[PEC][GIGS] GIGS alvo excluído via API: id={id_atv} (obs={obs_atv or obs_alvo_bruta!r})'
                    )
                return True
            if log:
                logger.warning(
                    f'[PEC][GIGS] Falha ao excluir id={id_atv} (status={res.get("status")}): {res.get("error")}'
                )
            return False
        except Exception as e:
            if log:
                logger.error(f'[PEC][GIGS] Erro ao excluir id={id_atv} via API: {e}')
            return False

    if not id_proc:
        id_proc = extrair_id_processo(driver)
    if not id_proc:
        m = re.search(r'/processo/(\d+)', getattr(driver, 'current_url', '') or '')
        if m:
            id_proc = m.group(1)
    if not id_proc:
        if log:
            logger.warning(f'[PEC][GIGS] id_processo indisponível para buscar GIGS alvo ({obs_alvo_bruta!r}).')
        return False

    atividades = client.atividades_gigs(str(id_proc))
    if not atividades:
        if log:
            logger.info(f'[PEC][GIGS] Nenhuma atividade GIGS encontrada no processo {id_proc}.')
        return False

    abertas = [
        a for a in atividades
        if isinstance(a, dict)
        and not any(s in str(a.get('statusAtividade') or '').upper() for s in ('CONCLU', 'CANCELA'))
    ]

    exatas = [a for a in abertas if _norm_obs_gigs(a.get('observacao')) == obs_alvo]
    candidatas = exatas
    if not candidatas and not apenas_exato:
        candidatas = [a for a in abertas if obs_alvo in _norm_obs_gigs(a.get('observacao'))]

    if not candidatas:
        if log:
            logger.info(
                f'[PEC][GIGS] Nenhum GIGS aberto casou com observação alvo {obs_alvo_bruta!r} '
                f'(proc={id_proc}, abertas={len(abertas)}).'
            )
        return False

    ok_todas = True
    for item in candidatas:
        aid = item.get('id')
        if aid is None:
            continue
        if dry_run:
            if log:
                logger.info(
                    f'[PEC][GIGS][DRY-RUN] Excluiria id={aid} (obs={item.get("observacao")!r})'
                )
            continue
        try:
            res = client.excluir_atividade_gigs(aid)
            if res.get('ok'):
                if log:
                    logger.info(
                        f'[PEC][GIGS] GIGS alvo excluído via API: id={aid} '
                        f'(obs={item.get("observacao")!r}, alvo={obs_alvo_bruta!r})'
                    )
            else:
                ok_todas = False
                if log:
                    logger.warning(
                        f'[PEC][GIGS] Falha ao excluir id={aid} (status={res.get("status")}): {res.get("error")}'
                    )
        except Exception as e:
            ok_todas = False
            if log:
                logger.error(f'[PEC][GIGS] Erro ao excluir id={aid} via API: {e}')

    return ok_todas


def _xs_sigilo(driver, atv):
    """xs sigilo: aplica comunicação de sigilo, move para Aguardando Prazo e apaga o GIGS alvo via API."""
    from atos.wrappers_pec import pec_sigilo
    from atos.movimentos_fluxo import movimentar_inteligente

    return _executar_passos(
        lambda: pec_sigilo(driver),
        lambda: movimentar_inteligente(driver, 'Aguardando Prazo'),
        lambda: apagar_gigs_alvo(driver, atv, observacao='xs sigilo'),
    )


def _xs_exequente_pessoal(driver, atv):
    """xs exequente pessoal: aplica pec_exeq e apaga o GIGS alvo via API."""
    from atos.wrappers_pec import pec_exeq

    return _executar_passos(
        lambda: pec_exeq(driver),
        lambda: apagar_gigs_alvo(driver, atv),
    )


def _mov_exec(driver, atv):
    """mov exec: mov_int iniciar execução, mov_int aguardando prazo."""
    from atos.movimentos_fluxo import movimentar_inteligente
    return _executar_passos(
        lambda: movimentar_inteligente(driver, 'Iniciar Execução'),
        lambda: movimentar_inteligente(driver, 'Aguardando Prazo'),
    )


def _xs_pesq(driver, atv):
    """xs pesq: cria GIGS Argos + sigilo, tenta iniciar execução e roteia ato —
    reutiliza a função completa que já existe no fluxo p2b (Prazo/p2b_gateway)."""
    from fluxos.prazo.p2b_gateway import inicar_exec
    return inicar_exec(driver)


def _xs_saldo_alvara(driver, atv):
    """xs + parcela / xs + saldo / xs + vencimento prazo (em qualquer ordem):
    consulta saldo no Alvará Eletrônico (SISCONDJ) via API e executa Siscon+Lib0 (com saldo)
    ou Despacho Parcela xsparcela (sem saldo), 100% via camada API."""
    from fluxos.pec.saldo_alvara import executar_saldo_alvara_api
    num_proc = _atv_get(atv, 'numero_processo')
    return executar_saldo_alvara_api(driver, numero_processo=num_proc)


try:
    from atos import wrappers_pec as w
except ImportError:
    w = None
try:
    from atos.movimentos import def_chip
except ImportError:
    def_chip = None
try:
    from atos.judicial import mov_aud, ato_bloq
except ImportError:
    mov_aud = ato_bloq = None
try:
    from fluxos.pec.carta_execucao import carta
except ImportError:
    carta = None
try:
    from browser_quarantine.sisb.core import minuta_bloqueio, minuta_bloqueio_60, processar_ordem_sisbajud
except ImportError:
    minuta_bloqueio = minuta_bloqueio_60 = processar_ordem_sisbajud = None


def _a(mod, name):
    return getattr(mod, name, None) if mod else None


registry = RuleRegistry("pec", BUCKET_ORDEM)

# ── SISBAJUD ──────────────────────────────────────────────────────────────────
registry.register(r'(?:teimosinha|t2)[\s\-_/:(]*60|(?:teimosinha|t2)[\s\-_/:(]*sessenta|\b60\s*d\b|60\s+dias|sessenta\s+dias?',    'sisbajud_teimosinha', _sisbajud_minuta_60)
registry.register(r'\bteimosinha\b|\bt2\b',                             'sisbajud_teimosinha', _sisbajud_minuta)
registry.register(r'\b(?:xs\s+)?resultado\b|\bsisbajud\s+resultado\b|\bresultado\s+teimosinha\b', 'sisbajud_resultado', _sisbajud_processar_ordem)
registry.register(r'\binff(?:o)?\b', 'sisbajud_resultado', _sisbajud_extrair_dados)
registry.register(r'\bxs[\s\-–—_:/]+carta\b',                           'carta',    _carta_exec)
registry.register(r'\bsob\s+chip\b',                                    'xs_sob',   _w(def_chip))
registry.register(r'\bsobrestamento\s+vencido\b',                       'sobrestamento', _def_sob)
registry.register(r'\b(?:xs\s+)?sob\s+\d+|\bxs\s+\d+$',                  'xs_sob',   _sob_n)
registry.register(r'exclu[ei]r?.*(?:convenios?|serasa|cnib)|(?:convenios?|serasa|cnib).*exclu[ei]r?|mandado\s+de\s+exclus|\b(?:xs\s+|pec\s+)?excluiargos\b',
                  'comunicacoes', _w(_a(w, 'pec_excluiargos')))
registry.register(r'\b(?:xs\s+ordva|xs\s+ordv\s+a)\b',                          'comunicacoes', _w(_a(w, 'pec_arordv')))
registry.register(r'\b(?:xs\s+sumva|xs\s+sumv\s+a)\b',                          'comunicacoes', _w(_a(w, 'pec_arsumv')))
registry.register(r'\bxs\s+ordv\b',                                               'comunicacoes', _xs_ordv)
registry.register(r'\bxs\s+sumv\b',                                               'comunicacoes', _xs_sumv)
registry.register(r'\b(?:xs\s+ordcv|xs\s+ordc|c\.ord\.ar)\b',                    'comunicacoes', _w(_a(w, 'pec_arord')))
registry.register(r'\b(?:xs\s+sumcv|xs\s+sumc|c\.sum\.ar)\b',                    'comunicacoes', _w(_a(w, 'pec_arsum')))
registry.register(r'\b(?:xs\s+ord|c\.ord)\b',                                    'comunicacoes', _xs_ord)
registry.register(r'\b(?:xs\s+sum|c\.sum)\b',                                    'comunicacoes', _xs_sum)
registry.register(r'\bedital\s+aud\b|\bpec\s+aud\b',                    'comunicacoes', _w(_a(w, 'pec_editalaud')))
registry.register(r'\bpz\s+idpj\b|\bidpjd\b|\bpzi\b',                 'comunicacoes', _pz_idpj)
registry.register(r'\bpec\s+cp\b|\bxs\s+pec\s+cp\b|\bmdd\s+cp\b|\bcp\s+geral\b',                   'comunicacoes', _w(_a(w, 'pec_cpgeral')))
registry.register(r'\b(?:mandado|mdd)\s+(?:de\s+)?pgto\b',              'comunicacoes', _mdd_pgto)
registry.register(r'\b(?:xs\s+)?(?:mandado|mdd)\s+pos\s+dom\b',          'comunicacoes', _w(_a(w, 'pec_mddreit')))
registry.register(r'\bmdd\s*2\b',                                    'comunicacoes', _w(_a(w, 'pec_mddgeral')))
registry.register(r'\b(?:xs\s+)?pec\s+id\b|\b(?:xs\s+)?pecid\b',          'comunicacoes', _w(_a(w, 'pec_sid')))
registry.register(r'\bedital\s+(?:de\s+)?pgto\b|\bpec\s+edital\s+(?:de\s+)?pgto\b', 'comunicacoes', _w(_a(w, 'pec_editalpg')))
registry.register(r'\bxs\s+edital\b|\bpec\s+edital\b|\bxs\s+pec\s+edital\b|\bedital\b',
                  'comunicacoes', _w(_a(w, 'pec_editaldec')))
registry.register(r'\bpec\s+dec\b|\bxs\s+pec\s+dec\b',                 'comunicacoes', _w(_a(w, 'pec_decisao')))
registry.register(r'\bpec\s+idpj\b|\bxs\s+pec\s+idpj\b',               'comunicacoes', _w(_a(w, 'pec_editalidpj')))
registry.register(r'\bxs\s+bloq\b|\bpec\s+bloq\b',                     'comunicacoes', _w(_a(w, 'pec_bloqueio')))
registry.register(r'\bxs\s+sigilo\b',                                   'xs_sigilo', _xs_sigilo)
registry.register(r'\bexequente\s+pessoal\b|\bpessoal\s+exequente\b',    'comunicacoes', _xs_exequente_pessoal)
registry.register(r'\bxs\s+audx\b|\baudx\b|\baud\s+x\b',               'outros',   _audx_mov_int)
registry.register(r'\bxs\s+parcial\b',                                  'outros',   _xs_parcial)
registry.register(r'\bmeios\b',                                         'outros',   _xs_meios)
registry.register(r'\bxs\s+socio\b',                                    'outros',   _xs_socio)
registry.register(r'\bsociot\b',                                       'outros',   _xs_socio)
registry.register(r'\bempresa\s*termo\b|\btermoempresa\b',              'outros',   _empresa_termo)
registry.register(r'\bmov\s+exec\b',                                    'outros',   _mov_exec)
registry.register(r'\bxs\s+(?:pesq|pesquisa)\b',                        'outros',   _xs_pesq)
registry.register(
    r'(?:\bxs\b.*\bparcela\b|\bparcela\b.*\bxs\b|\bxs\b.*\bsaldo\b|\bsaldo\b.*\bxs\b|\bxs\b.*\bvencimento\b.*\bprazo\b|\bvencimento\b.*\bprazo\b.*\bxs\b)',
    'outros',
    _xs_saldo_alvara,
)
registry.register(r'\b(?:xs\s+)?p(?:ag|g)to\s+desp(?:acho)?\b|\b(?:xs\s+)?desp(?:acho)?\s+p(?:ag|g)to\b', 'outros', _ato_pagto)
registry.register(r'\b(?:xs\s+)?dev\s+cp\b',                               'outros', _xs_dev_cp)
registry.register(r'\b(?:xs\s+)?reitmdd\b',                                'outros', _reitmdd)

REGRAS = registry.all_rules()


def determinar_regra(observacao: str):
    # Lazy import to break circular dependency with runtime_pec
    from .runtime_pec import normalizar_texto

    obs = normalizar_texto(observacao)
    if not obs:
        return None
    pattern, bucket, action = registry.match_rule(obs)
    if bucket is None:
        return None
    return pattern, bucket, action


DEF_SOB_PATTERNS = {
    'retorno_feito_principal': re.compile(r'retorno do feito principal|retorno\s+do\s+feito|volta dos autos', re.IGNORECASE),
    'penhora_rosto': re.compile(r'penhora no rosto|penhora\s+no\s+rosto|sobre\s+os\s+bens', re.IGNORECASE),
    'precatorio': re.compile(r'precatorio|RPV|pequeno valor|saldo\s+devedor|até\s+.*\s+UFRGS|beneficiario do FGTS', re.IGNORECASE),
    'juizo_universal': re.compile(r'juizo\s+universal', re.IGNORECASE),
    'prescricao': re.compile(r'prazo prescricional|prescricao|prescricional', re.IGNORECASE),
    'autos_principais': re.compile(r'autos principais|processo principal|retorno\s+ao\s+processo', re.IGNORECASE),
}

DEF_SOB_TERMOS = {
    'retorno_feito_principal': ['retorno do feito principal'],
    'penhora_rosto': ['penhora no rosto'],
    'precatorio': ['precatório', 'RPV', 'pequeno valor'],
    'juizo_universal': ['juízo universal'],
    'prescricao': ['prazo prescricional'],
    'autos_principais': ['autos principais', 'processo principal'],
}

_MESES_ABREV = {
    'jan': '01', 'fev': '02', 'mar': '03', 'abr': '04', 'mai': '05', 'jun': '06',
    'jul': '07', 'ago': '08', 'set': '09', 'out': '10', 'nov': '11', 'dez': '12',
}

_RELEVANTE_DOC_RE = re.compile(r'despacho|decis[ãa]o|senten[çc]a|conclus[ãa]o', re.IGNORECASE)


def _data_para_numerico(data_texto: Optional[str]) -> Optional[str]:
    """Converte 'DD/MM/AAAA', 'DD-MM-AAAA' ou 'DD mar. AAAA' em 'DD/MM/AAAA'."""
    if not data_texto:
        return None
    match = re.search(r'(\d{1,2})\s+([A-Za-zÀ-ÿ]{3})\.?\s+(\d{4})', data_texto)
    if match:
        mes = _MESES_ABREV.get(match.group(2).lower()[:3])
        if mes:
            return f'{match.group(1).zfill(2)}/{mes}/{match.group(3)}'
    match = re.search(r'(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})', data_texto)
    if match:
        return f'{match.group(1).zfill(2)}/{match.group(2).zfill(2)}/{match.group(3)}'
    return None


def _data_decisao_do_item(item) -> Optional[str]:
    """Data da decisão no item da timeline (title do .tl-item-hora, LEGADO.md 30830-30845)."""
    try:
        hora = _sub_elemento(item, '.tl-item-hora')
        if not hora:
            return None
        titulo = (getattr(hora, 'get_attribute', lambda a: '')('title') or
                  (getattr(hora, 'text_content', None) and hora.text_content()) or
                  getattr(hora, 'text', '') or '')
    except Exception:
        return None
    return _data_para_numerico(titulo)


def _selecionar_decisao_timeline(driver):
    """Seleciona a decisão relevante da timeline e devolve (link, data_decisao_str)."""
    try:
        itens = espera.elementos(driver, 'li.tl-item-container', teto=2)
    except Exception:
        itens = []
    if not itens:
        logger.warning('[DEF_SOB] Nenhum item encontrado na timeline')
        return None, None

    fallback = None
    for item in itens:
        link = _sub_elemento(item, 'a.tl-documento:not([target="_blank"])')
        if not link:
            continue
        link_texto = (getattr(link, 'text_content', None) and link.text_content()) or getattr(link, 'text', '') or ''
        if not _RELEVANTE_DOC_RE.search(link_texto):
            continue
        if fallback is None:
            fallback = (link, _data_decisao_do_item(item))
        magistrado_icon = _sub_elemento(item, 'div.tl-icon[aria-label*="Magistrado"]')
        if not magistrado_icon:
            continue
        logger.debug(f"[DEF_SOB] Decisão assinada por magistrado: '{link_texto}'")
        return link, _data_decisao_do_item(item)

    if fallback is not None:
        fallback_texto = (getattr(fallback[0], 'text_content', None) and fallback[0].text_content()) or getattr(fallback[0], 'text', '') or ''
        logger.debug(f"[DEF_SOB] Documento relevante (sem ícone de magistrado): '{fallback_texto}'")
    return fallback if fallback is not None else (None, None)


def _data_sobrestamento_na_tarefa(driver) -> Optional[datetime]:
    """Data do sobrestamento na tabela da tarefa (LEGADO.md 31088-31137)."""
    seletores = (
        'td.centralizado.td-class.ng-star-inserted',
        'td[class*="data"]',
        'td[class*="prazo"]',
        '.data-sobrestamento',
    )
    for seletor in seletores:
        try:
            celulas = espera.elementos(driver, seletor, teto=1)
        except Exception:
            continue
        for celula in celulas:
            celula_texto = (getattr(celula, 'text_content', None) and celula.text_content()) or getattr(celula, 'text', '') or ''
            data_str = _data_para_numerico(celula_texto)
            if not data_str:
                continue
            try:
                return datetime.strptime(data_str, '%d/%m/%Y')
            except ValueError:
                continue
    return None


def _match_def_sob(texto_norm: str, chave: str) -> bool:
    """Casa a regra pelo padrão compilado ou pelos termos do legado."""
    if DEF_SOB_PATTERNS[chave].search(texto_norm):
        return True
    from .runtime_pec import gerar_regex_geral
    return any(gerar_regex_geral(termo).search(texto_norm) for termo in DEF_SOB_TERMOS[chave])


def _formatar_data_item_timeline_api(doc: Any, texto_fallback: Optional[str] = None) -> Optional[str]:
    """Extrai data em formato 'dd/mm/yyyy' de um item da timeline da API do PJe (ou do texto da decisão)."""
    if isinstance(doc, dict):
        for campo in ('data', 'dataJuntada', 'dataAssinatura', 'dataInclusao', 'dataHora', 'dataCriacao'):
            val = doc.get(campo)
            if val is None or val == '':
                continue
            if isinstance(val, (int, float)) and val > 0:
                try:
                    ts = val / 1000.0 if val > 10_000_000_000 else float(val)
                    return datetime.fromtimestamp(ts).strftime('%d/%m/%Y')
                except Exception:
                    continue
            s = str(val).strip()
            m_iso = re.match(r'^(\d{4})-(\d{2})-(\d{2})', s)
            if m_iso:
                return f'{m_iso.group(3)}/{m_iso.group(2)}/{m_iso.group(1)}'
            m_br = re.search(r'(\d{2})/(\d{2})/(\d{4})', s)
            if m_br:
                return m_br.group(0)

    if texto_fallback:
        meses = {
            'janeiro': '01', 'fevereiro': '02', 'marco': '03', 'março': '03',
            'abril': '04', 'maio': '05', 'junho': '06', 'julho': '07',
            'agosto': '08', 'setembro': '09', 'outubro': '10',
            'novembro': '11', 'dezembro': '12',
        }
        m_ext = re.search(
            r'(\d{1,2})\s+de\s+(janeiro|fevereiro|mar[çc]o|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)\s+de\s+(\d{4})',
            texto_fallback,
            re.IGNORECASE,
        )
        if m_ext:
            mes = meses.get(m_ext.group(2).lower())
            if mes:
                return f'{int(m_ext.group(1)):02d}/{mes}/{m_ext.group(3)}'
        m_br = re.search(r'\b(\d{2})/(\d{2})/(\d{4})\b', texto_fallback)
        if m_br:
            return m_br.group(0)

    return None


def _extrair_decisao_sobrestamento_api(
    driver: Any,
    timeout: int = 10,
    retornar_data: bool = False,
) -> Any:
    """Extrai conteúdo (e opcionalmente data dd/mm/yyyy) da decisão de sobrestamento via API REST + pdfplumber."""
    def _vazio():
        return (None, None) if retornar_data else None

    try:
        from Fix.variaveis import session_from_driver

        m = re.search(r'/processo/(\d+)', driver.current_url)
        if not m:
            logger.warning('[DEF_SOB_API] id_processo não detectado na URL')
            return _vazio()
        id_processo = m.group(1)

        sess, host = session_from_driver(driver)
        base = f'https://{host}'

        url_timeline = (
            f'{base}/pje-comum-api/api/processos/id/{id_processo}/timeline'
            '?buscarDocumentos=true&buscarMovimentos=false'
        )
        try:
            r = sess.get(url_timeline, timeout=timeout)
            if r.status_code == 401:
                logger.warning('[DEF_SOB_API] Sessão expirada (401)')
                return _vazio()
            r.raise_for_status()
            timeline = r.json()
        except Exception as e:
            logger.warning(f'[DEF_SOB_API] timeline HTTP error: {e}')
            return _vazio()

        doc = None
        for item in timeline:
            tipo = (item.get('tipo') or '').lower().strip()
            if 'decis' in tipo and 'sobrest' in tipo:
                doc = item
                logger.debug(f'[DEF_SOB_API] Encontrado: {item.get("titulo", "?")}')
                break

        if not doc:
            for item in timeline:
                tipo = (item.get('tipo') or '').lower().strip()
                if 'decis' in tipo:
                    doc = item
                    logger.debug(f'[DEF_SOB_API] Fallback decisão: {item.get("titulo", "?")}')
                    break

        if not doc:
            logger.warning('[DEF_SOB_API] Nenhuma decisão encontrada na timeline')
            return _vazio()

        data_api = _formatar_data_item_timeline_api(doc)
        id_doc = str(doc.get('id') or doc.get('idDocumento') or '')

        url_conteudo = f'{base}/pje-comum-api/api/processos/id/{id_processo}/documentos/id/{id_doc}/conteudo'
        try:
            r = sess.get(url_conteudo, timeout=timeout, stream=True)
            r.raise_for_status()
            pdf_bytes = r.content
        except Exception as e:
            logger.warning(f'[DEF_SOB_API] /conteudo download error: {e}')
            return (None, data_api) if retornar_data else None

        if not pdf_bytes or not pdf_bytes.startswith(b'%PDF'):
            logger.warning(f'[DEF_SOB_API] Não é PDF válido')
            return (None, data_api) if retornar_data else None

        from fluxos.mandado.apoio_fluxos import _extrair_texto_pdf_bytes
        texto = _extrair_texto_pdf_bytes(pdf_bytes, log=True)
        if texto:
            if not data_api:
                data_api = _formatar_data_item_timeline_api(doc, texto_fallback=texto)
            logger.debug(f'[DEF_SOB_API] Texto extraído: {len(texto)} chars | data={data_api}')
            return (texto, data_api) if retornar_data else texto

        return (None, data_api) if retornar_data else None
    except Exception as e:
        logger.error(f'[DEF_SOB_API] Erro geral: {e}')
        return _vazio()


def def_sob(driver: Any, numero_processo: str, observacao: str, debug: bool = False, timeout: int = 10) -> bool:
    """Analisa a decisão de sobrestamento e executa a ação da regra casada."""
    logger.debug(f"[DEF_SOB] Iniciando para {numero_processo}")
    if not driver or not numero_processo:
        logger.error("[DEF_SOB] Driver ou numero_processo inválidos")
        return False
    if not observacao or not isinstance(observacao, str):
        logger.error("[DEF_SOB] observacao inválida ou não fornecida")
        return False
    if timeout <= 0:
        logger.error("[DEF_SOB] timeout deve ser positivo")
        return False

    doc_link, data_decisao_str = _selecionar_decisao_timeline(driver)
    if data_decisao_str:
        logger.debug(f'[DEF_SOB] Data da decisão: {data_decisao_str}')

    texto = None
    try:
        texto, data_api_str = _extrair_decisao_sobrestamento_api(driver, timeout=timeout, retornar_data=True)
        if not data_decisao_str and data_api_str:
            data_decisao_str = data_api_str
            logger.info(f'[DEF_SOB] Data da decisão obtida via API: {data_decisao_str}')
        if texto and len(texto.strip()) > 50:
            logger.info(f'[DEF_SOB] Extração via API bem-sucedida ({len(texto)} chars)')
    except Exception as e:
        logger.warning(f'[DEF_SOB] Extração via API falhou: {e}')

    if not texto or len((texto or '').strip()) < 50:
        if doc_link is None:
            logger.error('[DEF_SOB] Nenhum documento relevante encontrado na timeline')
            return False
        logger.debug('[DEF_SOB] Tentando fallback DOM...')
        meio_timeout = max(1, timeout // 2)
        try:
            if safe_click_no_scroll(driver, doc_link, log=debug):
                aguardar_renderizacao_nativa(driver, 'div.conteudo-principal', timeout=meio_timeout)
                resultado = extrair_direto(driver, timeout=meio_timeout, debug=False, formatar=True)
                if resultado and resultado.get('sucesso'):
                    texto = resultado.get('conteudo')
                    if texto:
                        logger.debug(f'[DEF_SOB] Extração DOM bem-sucedida ({len(texto)} chars)')
        except Exception as e:
            logger.warning(f'[DEF_SOB] Extração DOM falhou: {e}')

    if not texto or len(texto.strip()) < 10:
        logger.warning(f"[DEF_SOB] Texto muito curto (len={len(texto) if texto else 0})")
        return False

    texto_norm = normalizar_texto(texto)
    logger.debug(f"[DEF_SOB] Texto normalizado (200): {texto_norm[:200]}")

    def _remover_chips():
        """def_chip é não-crítico: falha não deve abortar a regra."""
        try:
            chips_padrao = ["Prazo vencido", "Prazo vencido pos sentenca", "SISBAJUD"]
            def_chip(driver, numero_processo=numero_processo, observacao=observacao,
                     chips_para_remover=chips_padrao, debug=debug, timeout=timeout)
        except Exception as e:
            logger.debug(f'[DEF_SOB] def_chip falhou (não crítico): {e}')

    def _criar_gigs_xs1_antes_ato():
        """Cria GIGS 1,,xs1 via API antes de executar ato_* no fluxo def_sob."""
        try:
            from pje_api.gigs import criar_gigs_api
            res = criar_gigs_api(driver, 1, '', 'xs1', id_processo=numero_processo, log=True)
            if not (res and res.get('ok')):
                logger.warning(f'[DEF_SOB][GIGS] criar_gigs_api 1,,xs1 não confirmou ok: {res}')
        except Exception as e:
            logger.warning(f'[DEF_SOB][GIGS] Falha ao criar GIGS 1,,xs1 via API: {e}')

    def executar_retorno_feito():
        try:
            return mov_sob(driver, numero_processo, "sob 4", debug=debug, timeout=timeout)
        except Exception as e:
            logger.error(f'[DEF_SOB] mov_sob (retorno do feito) falhou: {e}')
            return False

    def executar_penhora_rosto():
        """def_chip + GIGS '-1/xs rosto' + mov_sob 1 (LEGADO.md 31370-31427)."""
        _remover_chips()
        ok_gigs = False
        try:
            ok_gigs = bool(criar_gigs(driver, '-1', '', 'xs rosto'))
        except Exception as e:
            logger.warning(f'[DEF_SOB] criar_gigs xs rosto falhou: {e}')
        try:
            if mov_sob(driver, numero_processo, "sob 1", debug=debug, timeout=timeout):
                return True
            logger.error('[DEF_SOB] mov_sob (penhora no rosto) retornou False')
        except Exception as e:
            logger.error(f'[DEF_SOB] mov_sob (penhora no rosto) falhou: {e}')
        return ok_gigs

    def executar_precatorio():
        """Precatório/RPV/pequeno valor (LEGADO.md 30938-31013)."""
        _remover_chips()
        hoje = datetime.now()
        if hoje.year == 2026 and hoje.month == 7:
            logger.info('[DEF_SOB] JULHO/2026 — criando GIGS -1/silas/precatorio')
            try:
                return bool(criar_gigs(driver, '-1', 'silas', 'precatorio'))
            except Exception as e:
                logger.error(f'[DEF_SOB] criar_gigs precatorio falhou: {e}')
                return False

        meses_necessarios = 1
        if data_decisao_str:
            try:
                data_decisao_dt = datetime.strptime(data_decisao_str, '%d/%m/%Y')
                alvo = datetime(2026, 7, 1)
                meses_necessarios = max(1, (alvo.year - data_decisao_dt.year) * 12 + (alvo.month - data_decisao_dt.month))
                logger.debug(f'[DEF_SOB] decisão {data_decisao_str} → {meses_necessarios} meses até 07/2026')
            except Exception as e:
                logger.warning(f'[DEF_SOB] Falha ao calcular meses até 07/2026 ({data_decisao_str}): {e}')
        else:
            logger.warning('[DEF_SOB] Data da decisão indisponível — usando 1 mês')
        try:
            return mov_sob(driver, numero_processo, f"sob {meses_necessarios}", debug=debug, timeout=timeout)
        except Exception as e:
            logger.error(f'[DEF_SOB] mov_sob {meses_necessarios} meses falhou: {e}')
            return False

    def executar_juizo_universal():
        """Juízo universal (LEGADO.md 31015-31265)."""
        if not data_decisao_str:
            logger.error('[DEF_SOB][JUIZO] Data da decisão indisponível — abortando regra')
            return False
        try:
            data_decisao_dt = datetime.strptime(data_decisao_str, '%d/%m/%Y')
        except Exception as e:
            logger.error(f'[DEF_SOB][JUIZO] Data da decisão inválida ({data_decisao_str}): {e}')
            return False

        btn_tarefa = esperar_elemento(driver, BTN_TAREFA_PROCESSO, timeout=15)
        if not btn_tarefa:
            logger.error('[DEF_SOB][JUIZO] Botão "Abrir tarefa do processo" não encontrado')
            return False
        aba_processo = driver.current_window_handle
        if not safe_click(driver, btn_tarefa):
            logger.error('[DEF_SOB][JUIZO] Falha no clique da tarefa do processo')
            return False
        try:
            driver.switch_to.window(aguardar_nova_aba(driver, aba_processo, timeout=timeout))
        except Exception:
            logger.warning('[DEF_SOB][JUIZO] Nenhuma nova aba detectada — seguindo na aba atual')
        aguardar_renderizacao_nativa(driver)

        meses_decorridos = (datetime.now() - data_decisao_dt).days / 30.44
        data_sobrestamento = _data_sobrestamento_na_tarefa(driver)
        logger.info(
            f'[DEF_SOB][JUIZO] decisão={data_decisao_dt:%d/%m/%Y} | decorrido={meses_decorridos:.1f} meses | '
            f'sobrestamento={data_sobrestamento.strftime("%d/%m/%Y") if data_sobrestamento else "não lido"}'
        )

        if data_sobrestamento and meses_decorridos < 8:
            meses_necessarios = max(1, math.ceil(9 - meses_decorridos))
            logger.info(f'[DEF_SOB][JUIZO] Ajustando sobrestamento para {meses_necessarios} meses')
            try:
                if mov_sob(driver, numero_processo, f"sob {meses_necessarios}", debug=debug, timeout=timeout):
                    return True
                logger.warning('[DEF_SOB][JUIZO] Ajuste falhou — executando fluxo completo')
            except Exception as e:
                logger.warning(f'[DEF_SOB][JUIZO] Erro no ajuste ({e}) — executando fluxo completo')

        if not mov_fimsob(driver, debug=debug):
            logger.error('[DEF_SOB][JUIZO] mov_fimsob falhou')
            return False
        if aba_processo in getattr(driver, 'window_handles', []):
            driver.switch_to.window(aba_processo)
        _criar_gigs_xs1_antes_ato()
        return bool(ato_fal(driver, debug=debug))

    def executar_prescricao():
        try:
            logger.info(f"[DEF_SOB][PRESCRICAO] Iniciando def_presc para {numero_processo}")
            from fluxos.pec.prescricao import def_presc
            resultado = def_presc(driver, numero_processo, texto, data_decisao_str, debug=debug)
            logger.info(f"[DEF_SOB][PRESCRICAO] def_presc retornou: {resultado}")
            return resultado
        except Exception as e:
            logger.error(f"[DEF_SOB][PRESCRICAO] Exceção em def_presc: {e}")
            import traceback
            logger.error(f"[DEF_SOB][PRESCRICAO] Traceback:\n{traceback.format_exc()}")
            return False

    def executar_autos_principais():
        """mov_fimsob + ato_prov, voltando à aba do processo para o ato (LEGADO.md 31310-31365)."""
        aba_processo = driver.current_window_handle
        try:
            if not mov_fimsob(driver, debug=debug):
                return False
            if aba_processo in getattr(driver, 'window_handles', []):
                driver.switch_to.window(aba_processo)
            _criar_gigs_xs1_antes_ato()
            return bool(ato_prov(driver, debug=debug))
        except Exception as e:
            logger.error(f'[DEF_SOB] autos principais falhou: {e}')
            return False

    # ── Step 5: Testar e executar regras (ordem do legado) ──
    regras = [
        ('retorno_feito_principal', executar_retorno_feito, 'Retorno do feito principal'),
        ('penhora_rosto', executar_penhora_rosto, 'Penhora no rosto'),
        ('precatorio', executar_precatorio, 'Precatorio/RPV/Pequeno valor'),
        ('juizo_universal', executar_juizo_universal, 'Juízo universal'),
        ('prescricao', executar_prescricao, 'Prazo prescricional'),
        ('autos_principais', executar_autos_principais, 'Autos principais'),
    ]

    for chave, acao, descricao in regras:
        if not _match_def_sob(texto_norm, chave):
            logger.debug(f"[DEF_SOB] Padrão '{descricao}': não")
            continue
        logger.info(f"[DEF_SOB] Regra '{descricao}' ativada")
        try:
            if acao():
                logger.info(f"[DEF_SOB] Execução OK para '{descricao}'")
                return True
            logger.error(f"[DEF_SOB] Execução falhou para '{descricao}' (retornou False)")
            return False
        except Exception as e:
            logger.error(f"[DEF_SOB] Exceção ao executar '{descricao}': {e}")
            import traceback
            logger.error(f"[DEF_SOB] Traceback:\n{traceback.format_exc()}")
            return False

    logger.warning("[DEF_SOB] Nenhum padrão correspondeu ao texto")
    return False

