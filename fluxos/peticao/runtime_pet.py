"""Peticao/runtime_pet.py — Runtime consolidado do fluxo G (Peticao)"""

from Fix.log import getmodulelogger
logger = getmodulelogger(__name__)


import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Any

import Fix.espera as espera
from Fix.core import esperar_elemento, aguardar_renderizacao_nativa as _aguardar_renderizacao
from Fix.extracao import extrair_dados_processo
from Fix.monitoramento_progresso_unificado import (
    carregar_progresso_unificado,
    marcar_processo_executado_unificado,
    processo_ja_executado_unificado,
    salvar_progresso_unificado,
)
from Fix.abas import fechar_abas_extras as _fechar_abas_extras


# Nota: core/extracao e regras sao importados abaixo via lazy para evitar
# circular import com core/utils/utils.py e core/utils/observer.py via

from fluxos.peticao.core.extracao import criar_gigs, extrair_direto, extrair_documento
from fluxos.peticao.core.utils.observer import aguardar_renderizacao_nativa
from fluxos.peticao.core.utils.utils import criar_driver_e_logar
from fluxos.peticao.regras_execucao import (
    _Dados,
    _dados,
    _detectar_acao_analise,
    _executar_acao,
    classificar,
    explicar,
    normalizar_texto,
    resolver_acao,
)


from utilitarios_processamento import resultado_falha, resultado_ok


ESCANINHO_URL = "https://pje.trt2.jus.br/pjekz/escaninho/peticoes-juntadas"
BUCKETS_ORDEM = ['execucao_direta', 'analise', 'apagar']


def _run_pet_ok():
    """Resultado de sucesso padronizado + compatibilidade com _executar_fluxo de x.py."""
    r = resultado_ok()
    r["sucesso"] = True
    return r


def _run_pet_falha(erro: str):
    """Resultado de falha padronizado + compatibilidade com _executar_fluxo de x.py."""
    r = resultado_falha(erro)
    r["sucesso"] = False
    return r


def _abrir_documento_peticao(driver: Any, peticao) -> Optional[object]:
    """Localiza o link viewer pelo id_item (definitivo — sem fallback)."""
    id_doc = getattr(peticao, 'id_item', '') or ''
    if not id_doc:
        logger.error('[PET_ANALISE] id_item ausente — nao e possivel localizar o documento')
        return None

    _aguardar_renderizacao(driver, 'mat-card', modo='aparecer', timeout=8)
    card_xpath = f'//mat-card[.//a[contains(@href, "/documento/{id_doc}/")]]'
    card = esperar_elemento(
        driver,
        card_xpath,
        timeout=10,
    )
    if not card:
        logger.error(f'[PET_ANALISE] mat-card para documento/{id_doc} nao encontrado na timeline')
        return None

    for sel_xpath in (
        f'{card_xpath}//a[contains(@class, "tl-documento") and @accesskey="v"]',
        f'{card_xpath}//a[contains(@class, "tl-documento") and @role="button"]',
        f'{card_xpath}//a[contains(@class, "tl-documento") and not(@target="_blank")]',
    ):
        try:
            link = espera.elemento(driver, sel_xpath, teto=1)
            if link:
                return link
        except Exception:
            continue
    logger.error(f'[PET_ANALISE] Link viewer nao encontrado no card de documento/{id_doc}')
    return None


def _extrair_texto_doc_pet(driver: Any, link) -> Optional[str]:
    """Clica no link, aguarda renderizacao e extrai texto via extrair_direto / extrair_documento."""
    link.click()
    try:
        aguardar_renderizacao_nativa(driver, '.timeline, .document-viewer, div.tl-item-container', timeout=2)
    except Exception:
        pass

    try:
        resultado = extrair_direto(driver, timeout=10, debug=False, formatar=True)
        if resultado and resultado.get('sucesso'):
            if resultado.get('conteudo'):
                texto = resultado['conteudo'].lower()
            elif resultado.get('conteudo_bruto'):
                texto = resultado['conteudo_bruto'].lower()
            else:
                texto = None
        else:
            texto_tuple = extrair_documento(driver, regras_analise=None, timeout=10, log=False)
            if texto_tuple and texto_tuple[0]:
                texto = texto_tuple[0].lower()
            else:
                texto = None
    except Exception as e:
        logger.error(f'Erro ao extrair texto da peticao: {e}')
        texto = None

    return texto


def extrair_texto_peticao_via_api(driver: Any, peticao) -> Optional[str]:
    """Extrai o texto da peticao (HTML, PDF nativo, PDF escaneado com OCR e anexos) via API PJe."""
    id_doc = str(getattr(peticao, 'id_item', '') or '').strip()
    if not id_doc:
        logger.debug('[PET_API] id_item ausente — sem extracao via API')
        return None

    try:
        from fluxos.peticao.api.contexto_api import (
            extrair_texto_peticao_com_anexos_api,
            remover_artefatos_pje,
            resolver_cliente_e_processo,
        )
        client, id_proc = resolver_cliente_e_processo(driver, peticao)
        if not client or not id_proc:
            logger.debug('[PET_API] cliente ou id_processo indisponivel — sem extracao via API')
            return None
        texto = extrair_texto_peticao_com_anexos_api(
            client,
            id_proc,
            id_doc,
            timeout=45,
            usar_ocr=True,
            max_paginas_ocr=6,
            max_anexos=2,
        )
        texto_util = remover_artefatos_pje(texto or '')
        if len(texto_util) < 15:
            logger.debug('[PET_API] Conteudo vazio/apenas assinatura via API (doc=%s)', id_doc)
            return None
        logger.info(
            '[PET_API] Texto extraido via API: %d chars (%d uteis, doc=%s)',
            len(texto),
            len(texto_util),
            id_doc,
        )
        return texto.lower()
    except Exception as e:
        logger.debug(f'[PET_API] Falha na extracao via API: {e}')
        return None


def _assinatura_subacao(fn: Any, item: Any = None, fallback_id: str = '') -> str:
    """Retorna assinatura estavel de uma subacao para deduplicacao por processo no run."""
    args_gigs = getattr(fn, '_gigs_args', None)
    if args_gigs:
        dias, resp, obs = args_gigs
        return f"gigs:{str(dias).strip().lower()}:{str(resp).strip().lower()}:{str(obs).strip().lower()}"
    interno = getattr(fn, '__wrapped__', None) or getattr(fn, 'f', None) or fn
    nome = getattr(interno, '__name__', None) or getattr(fn, '__name__', '') or ''
    if nome == 'finalizar_pericia':
        id_per = (
            str(getattr(item, 'id_usuario', '') or '').strip()
            or str(getattr(item, 'nome_usuario', '') or '').strip().lower()
            or str(getattr(item, 'id_item', '') or '').strip()
        )
        return f"finalizar_pericia:{id_per}"
    if nome and nome != '<lambda>':
        return f"fn:{nome}"
    if fallback_id:
        return f"regra:{fallback_id}"
    return f"id:{id(fn)}"


def _eh_subacao_gigs(fn: Any) -> bool:
    return bool(getattr(fn, '_gigs_args', None))


def _obter_estado_processo(estado_por_proc: Optional[Dict[str, dict]], numero_processo: str) -> dict:
    if estado_por_proc is None:
        return {'acoes_executadas': set(), 'teve_ato_judicial': False, 'teve_acao_superior': False}
    return estado_por_proc.setdefault(
        numero_processo,
        {'acoes_executadas': set(), 'teve_ato_judicial': False, 'teve_acao_superior': False},
    )


def _filtrar_acoes_pendentes(acao: Any, item: Any, st_proc: dict, fallback_id: str = '') -> tuple:
    """Filtra subacoes ja executadas no mesmo processo. Retorna (tupla_pendente, assinaturas_novas)."""
    if not acao:
        return (), []
    lista = acao if isinstance(acao, tuple) else (acao,)
    pendentes = []
    novas_sigs = []
    executadas = st_proc['acoes_executadas']
    for fn in lista:
        sig = _assinatura_subacao(fn, item=item, fallback_id=fallback_id)
        if sig in executadas:
            continue
        pendentes.append(fn)
        novas_sigs.append(sig)
    return tuple(pendentes), novas_sigs


def _executar_com_contexto_minuta(driver: Any, st_proc: dict, fn_exec):
    """Executa callback sinalizando anexacao de 2o+ ato na minuta quando o processo ja recebeu ato."""
    anterior_anexar = getattr(driver, '_pje_anexar_ato_minuta', False)
    try:
        driver._pje_anexar_ato_minuta = bool(st_proc.get('teve_ato_judicial', False))
        driver._pje_api_gravou_minuta = None
    except Exception:
        pass
    try:
        ok = fn_exec()
        gravou_minuta = bool(getattr(driver, '_pje_api_gravou_minuta', None))
        return ok, gravou_minuta
    finally:
        try:
            driver._pje_anexar_ato_minuta = anterior_anexar
        except Exception:
            pass


def analise_pet(driver: Any, peticao, st_proc: Optional[dict] = None, dados_ja_extraidos: bool = False) -> bool:
    """Analise de peticao com deduplicacao de acoes e anexacao de 2o+ ato na minuta."""
    logger.info('[PET_ANALISE] Iniciando analise_pet — %s', peticao.numero_processo)
    st = st_proc if st_proc is not None else {'acoes_executadas': set(), 'teve_ato_judicial': False, 'teve_acao_superior': False}

    if not dados_ja_extraidos:
        try:
            extrair_dados_processo(driver, caminho_json='dadosatuais.json', debug=False)
        except Exception as e:
            logger.warning('[PET_ANALISE] Falha ao extrair dados: %s', e)

    texto = extrair_texto_peticao_via_api(driver, peticao)

    if not texto:
        logger.info('[PET_ANALISE] Fallback DOM')
        link = _abrir_documento_peticao(driver, peticao)
        if not link:
            logger.error('[PET_ANALISE] Nenhum documento encontrado')
            return False
        texto = _extrair_texto_doc_pet(driver, link)

    if not texto:
        logger.error('[PET_ANALISE] Falha na extracao de conteudo')
        return False

    dados = _dados()
    acao_analise = _detectar_acao_analise(texto, dados, item=peticao, driver=driver)
    if acao_analise == 'flag_apagar':
        if st.get('teve_acao_superior'):
            logger.info('[PET_CONFLITO] %s: flag_apagar ignorado (processo ja recebeu acao prioritaria)', peticao.numero_processo)
            return True
        logger.info('[PET_ANALISE] %s: flag_apagar — separado como apagar (sem marcar GIGS)', peticao.numero_processo)
        return True

    if acao_analise:
        pendentes, novas_sigs = _filtrar_acoes_pendentes(acao_analise, peticao, st)
        if not pendentes:
            logger.info('[PET_DEDUP] %s: acao de analise ja executada no run — pulando duplicata', peticao.numero_processo)
            return True
        try:
            ok, gravou_minuta = _executar_com_contexto_minuta(
                driver, st, lambda: _executar_acao(driver, peticao, pendentes)
            )
            if ok:
                st['acoes_executadas'].update(novas_sigs)
                st['teve_acao_superior'] = True
                if gravou_minuta or any(not _eh_subacao_gigs(fn) for fn in pendentes):
                    st['teve_ato_judicial'] = True
                return True
        except Exception as e:
            logger.error('[PET_ANALISE] Erro ao executar acao: %s', e)

    logger.info('[PET_ANALISE] %s: sem filtro reconhecido — separado sem marcar GIGS', peticao.numero_processo)
    return True


def run_pet(driver=None):
    """Cria driver, faz login e executa o pipeline completo de peticoes."""
    from Fix.utils import driver_pc as _driver_pc, login_cpf as _login_cpf, configurar_recovery_driver, handle_exception_with_recovery

    configurar_recovery_driver(_driver_pc, _login_cpf)

    drv = criar_driver_e_logar(driver)
    if not drv:
        logger.error('[PET] Falha ao obter driver (abortando)')
        return _run_pet_falha("Falha ao obter driver")

    logger.info(f'[PET] Navegando para {ESCANINHO_URL}')
    try:
        drv.get(ESCANINHO_URL)
    except Exception:
        try:
            drv.quit()
        except Exception:
            pass
        logger.warning('[PET] Driver caiu ao navegar; recriando sessao...')
        drv = criar_driver_e_logar()
        if not drv:
            logger.error('[PET] Falha ao recuperar driver')
            return _run_pet_falha("Falha ao recuperar driver")
        drv.get(ESCANINHO_URL)

    try:
        ok = executar_fluxo_pet(drv)
        return _run_pet_ok() if ok else _run_pet_falha("executar_fluxo_pet retornou False")
    except Exception as e:
        novo_drv = handle_exception_with_recovery(e, drv, 'PET_RUN')
        if novo_drv:
            logger.warning('[PET] Acesso negado detectado; driver recuperado, reiniciando fluxo...')
            try:
                ok = executar_fluxo_pet(novo_drv)
                return _run_pet_ok() if ok else _run_pet_falha("executar_fluxo_pet retornou False apos recuperacao")
            except Exception as e2:
                logger.error(f'[PET] Falha ao reiniciar fluxo apos recuperacao: {e2}')
                return _run_pet_falha(str(e2))
        logger.error(f'[PET] Erro geral no run_pet: {e}')
        return _run_pet_falha(str(e))


def _classificar(itens: List) -> Dict[str, list]:
    buckets: Dict[str, list] = {nome: [] for nome in BUCKETS_ORDEM}
    for item in itens:
        bucket = classificar(item)
        buckets.setdefault(bucket, []).append(item)
    return buckets


_BUCKETS_QUE_ABREM = {'execucao_direta', 'analise'}


def montar_relatorio_dry_run(itens: List, gravar_arquivo: bool = True) -> Dict[str, Any]:
    """Classifica os itens e devolve o relatorio das regras aplicaveis."""
    linhas = []
    for item in itens:
        exp = explicar(item)
        bucket = exp['bucket']
        abre = bucket in _BUCKETS_QUE_ABREM
        linhas.append({
            'processo': getattr(item, 'numero_processo', '') or '?',
            'id_processo': getattr(item, 'id_processo', '') or '',
            'tipo_peticao': getattr(item, 'tipo_peticao', '') or '',
            'descricao': getattr(item, 'descricao', '') or '',
            'tarefa': getattr(item, 'tarefa', '') or '',
            'fase': getattr(item, 'fase', '') or '',
            'data_juntada': getattr(item, 'data_juntada', '') or '',
            'eh_perito': bool(getattr(item, 'eh_perito', False)),
            'parte': getattr(item, 'parte', '') or '',
            'polo': getattr(item, 'polo', '') or '',
            'bucket': bucket,
            'regra': exp['indice_regra'],
            'regras_total': exp['total_regras'],
            'acao': exp['nome_acao'],
            'abre_processo': abre,
            'efeito': 'ABRE PROCESSO e executa a acao' if abre else 'nao abre processo',
        })

    por_bucket: Dict[str, int] = {}
    for ln in linhas:
        por_bucket[ln['bucket']] = por_bucket.get(ln['bucket'], 0) + 1
    abre = sum(1 for ln in linhas if ln['abre_processo'])

    relatorio = {
        'total': len(linhas),
        'por_bucket': por_bucket,
        'abririam_processo': abre,
        'sem_abrir_processo': len(linhas) - abre,
        'linhas': linhas,
    }

    logger.info('')
    logger.info('=' * 100)
    logger.info('[PET_DRY_RUN] %d peticao(oes) no escaninho', len(linhas))
    logger.info('=' * 100)
    for ln in linhas:
        logger.info(
            '[PET_DRY_RUN] %-22s | %-9s | regra %-9s | %s',
            ln['processo'], ln['bucket'],
            f"{ln['regra']}/{ln['regras_total']}" if ln['regra'] else '-',
            ln['acao'],
        )
        logger.info(
            "[PET_DRY_RUN]   tipo=%r desc=%r tarefa=%r fase=%r -> %s",
            ln['tipo_peticao'], ln['descricao'], ln['tarefa'], ln['fase'], ln['efeito'],
        )
    logger.info('-' * 100)
    for nome in ['ignorar'] + BUCKETS_ORDEM:
        qtd = por_bucket.get(nome, 0)
        if qtd:
            logger.info('[PET_DRY_RUN]   %-10s %d', nome, qtd)
    logger.info('[PET_DRY_RUN] Abririam processo: %d | Sem abrir: %d',
                abre, len(linhas) - abre)
    logger.info('=' * 100)

    if gravar_arquivo:
        try:
            import csv
            import json as _json
            from datetime import datetime as _dt
            base = Path('logs')
            base.mkdir(parents=True, exist_ok=True)
            stamp = _dt.now().strftime('%Y%m%d_%H%M%S')
            p_json = base / f'pet_dry_run_{stamp}.json'
            p_csv = base / f'pet_dry_run_{stamp}.csv'
            p_json.write_text(_json.dumps(relatorio, ensure_ascii=False, indent=2),
                              encoding='utf-8')
            campos = ['processo', 'bucket', 'regra', 'regras_total', 'acao', 'efeito',
                      'abre_processo', 'tipo_peticao', 'descricao', 'tarefa', 'fase',
                      'data_juntada', 'id_processo', 'eh_perito', 'parte', 'polo']
            with open(p_csv, 'w', encoding='utf-8-sig', newline='') as f:
                w = csv.DictWriter(f, fieldnames=campos, extrasaction='ignore')
                w.writeheader()
                w.writerows(linhas)
            relatorio['json'] = str(p_json)
            relatorio['csv'] = str(p_csv)
            logger.info('[PET_DRY_RUN] Relatorio gravado em %s e %s', p_json, p_csv)
        except Exception as e:
            logger.error('[PET_DRY_RUN] Falha ao gravar relatorio: %s', e)

    return relatorio


def executar_dry_run_pet(driver=None) -> Dict[str, Any]:
    """Le o escaninho e indica as regras, sem abrir processo nem tocar em delete.js."""
    drv = criar_driver_e_logar(driver)
    if not drv:
        logger.error('[PET_DRY_RUN] Falha ao obter driver')
        return {'erro': 'Falha ao obter driver', 'total': 0}

    logger.info('[PET_DRY_RUN] Navegando para %s', ESCANINHO_URL)
    drv.get(ESCANINHO_URL)
    _aguardar_renderizacao(drv, timeout=10)

    itens = PeticaoAPIClient().fetch(drv)
    if not itens:
        logger.info('[PET_DRY_RUN] Nenhuma peticao no escaninho')
        return {'total': 0, 'linhas': [], 'por_bucket': {}}

    return montar_relatorio_dry_run(itens)


def _abrir_processo(driver: Any, item) -> bool:
    id_proc = getattr(item, 'id_processo', None) or getattr(item, 'numero_processo', '')
    numero_limpo = ''.join(filter(str.isdigit, str(id_proc)))
    url = (f"https://pje.trt2.jus.br/pjekz/processo/{numero_limpo}/detalhe"
           if len(numero_limpo) == 20
           else f"https://pje.trt2.jus.br/pjekz/processo/{id_proc}/detalhe")
    driver.get(url)
    _aguardar_renderizacao(driver, timeout=15)
    if 'acesso-negado' in (driver.current_url or '').lower():
        raise RuntimeError(f"RESTART_PET: acesso negado - {getattr(item, 'numero_processo', '?')}")
    return True


def _executar_bucket_normal(driver: Any, nome: str, itens: list,
                            progresso: dict,
                            estado_por_proc: Optional[Dict[str, dict]] = None) -> Dict[str, int]:
    """Buckets que requerem abertura individual do processo, com resolucao de conflitos por processo."""
    stats = {'sucesso': 0, 'erro': 0}

    for item in itens:
        num_proc = getattr(item, 'numero_processo', '') or ''
        chave = _chave_peticao(item)
        if processo_ja_executado_pet(chave, progresso):
            logger.info(f"[SKIP] {chave}")
            stats['sucesso'] += 1
            continue

        st_proc = _obter_estado_processo(estado_por_proc, num_proc)
        if nome == 'apagar' and st_proc.get('teve_acao_superior'):
            logger.info(f"[PET_CONFLITO] {chave}: pulando 'apagar' (processo ja recebeu acao prioritaria)")
            marcar_processo_executado_pet(chave, progresso)
            stats['sucesso'] += 1
            continue

        exp = explicar(item, driver)
        acao = exp.get('acao') if exp else resolver_acao(item, driver)
        if not acao:
            logger.warning(f"[PET_EXEC] Sem acao para {num_proc or '?'} em '{nome}'")
            continue

        fallback_id = f"{nome}:{exp.get('indice_regra')}" if exp and exp.get('indice_regra') else nome
        pendentes, novas_sigs = _filtrar_acoes_pendentes(acao, item, st_proc, fallback_id=fallback_id)
        if not pendentes:
            logger.info(f"[PET_DEDUP] {chave}: mesma acao ja executada no processo neste run")
            marcar_processo_executado_pet(chave, progresso)
            stats['sucesso'] += 1
            continue

        logger.info(f"[PET_EXEC] {nome} | {num_proc or '?'} | {getattr(item, 'tipo_peticao', '?')}")
        try:
            _abrir_processo(driver, item)
            extrair_dados_processo(driver, caminho_json='dadosatuais.json', debug=False)
            ok, gravou_minuta = _executar_com_contexto_minuta(
                driver, st_proc, lambda: _executar_acao(driver, item, pendentes)
            )
            if ok:
                st_proc['acoes_executadas'].update(novas_sigs)
                if nome != 'apagar':
                    st_proc['teve_acao_superior'] = True
                if gravou_minuta or any(
                    not _eh_subacao_gigs(fn) and getattr(fn, '__name__', '') != 'finalizar_pericia'
                    for fn in pendentes
                ):
                    st_proc['teve_ato_judicial'] = True
                marcar_processo_executado_pet(chave, progresso)
                stats['sucesso'] += 1
            else:
                stats['erro'] += 1
        except RuntimeError:
            raise
        except Exception as e:
            logger.error(f"[PET_EXEC] {num_proc or '?'}: {e}")
            stats['erro'] += 1
        finally:
            _fechar_abas_extras(driver)

    return stats


def _executar_bucket_analise(driver: Any, itens: list,
                             progresso: dict,
                             estado_por_proc: Optional[Dict[str, dict]] = None) -> Dict[str, int]:
    """Analise: sempre chama analise_pet, compartilhando estado de acoes por processo."""
    stats = {'sucesso': 0, 'erro': 0}
    for item in itens:
        num_proc = getattr(item, 'numero_processo', '') or ''
        chave = _chave_peticao(item)
        if processo_ja_executado_pet(chave, progresso):
            logger.info(f"[SKIP] {chave}")
            stats['sucesso'] += 1
            continue
        st_proc = _obter_estado_processo(estado_por_proc, num_proc)
        logger.info(f"[PET_EXEC] analise | {num_proc or '?'} | {getattr(item, 'tipo_peticao', '?')}")
        try:
            _abrir_processo(driver, item)
            extrair_dados_processo(driver, caminho_json='dadosatuais.json', debug=False)
            ok = analise_pet(driver, item, st_proc=st_proc)
            if ok:
                marcar_processo_executado_pet(chave, progresso)
                stats['sucesso'] += 1
            else:
                stats['erro'] += 1
        except RuntimeError:
            raise
        except Exception as e:
            logger.error(f"[PET_EXEC] analise {num_proc or '?'}: {e}")
            stats['erro'] += 1
        finally:
            _fechar_abas_extras(driver)
    return stats


def _prioridade_bucket(bucket: str) -> int:
    """Ordem dentro do mesmo processo: execucao_direta -> analise -> apagar."""
    if bucket == 'execucao_direta':
        return 0
    if bucket == 'analise':
        return 1
    return 2


def _executar_processo_unificado(
    driver: Any,
    num_proc: str,
    entradas: List[tuple],
    progresso: dict,
    estado_por_proc: Dict[str, dict],
) -> Dict[str, int]:
    """Executa todas as peticoes de um processo em uma unica abertura, com controle de conflitos e minuta."""
    stats = {'sucesso': 0, 'erro': 0}
    st_proc = _obter_estado_processo(estado_por_proc, num_proc)

    # Ordena: execucao_direta -> analise -> apagar (preservando ordem original dentro de cada grupo)
    ordenadas = [
        e for _, e in sorted(
            enumerate(entradas),
            key=lambda par: (_prioridade_bucket(par[1][0]), par[0]),
        )
    ]

    pendentes_proc = []
    for bucket, item in ordenadas:
        chave = _chave_peticao(item)
        if processo_ja_executado_pet(chave, progresso):
            logger.info(f"[SKIP] {chave}")
            stats['sucesso'] += 1
            continue
        pendentes_proc.append((bucket, item, chave))

    if not pendentes_proc:
        return stats

    if len(pendentes_proc) > 1:
        logger.info(
            "[PET_PROC] %s: %d peticoes pendentes na mesma abertura (%s)",
            num_proc or '?',
            len(pendentes_proc),
            ', '.join(b for b, _, _ in pendentes_proc),
        )

    # Conflito Acordo + Ratificação/Homologação no mesmo processo (ex.: 1002146-69.2025.5.02.0703):
    # se outra petição pendente do mesmo processo já ratifica/homologa o acordo (Sentença xpacopad),
    # suprime `ato_ratificar_acordo` para não minutar Despacho de ratificação antes da Sentença.
    def _eh_acao_ratificar_acordo(acao_obj: Any) -> bool:
        if not acao_obj:
            return False
        lista_ac = acao_obj if isinstance(acao_obj, tuple) else (acao_obj,)
        for fn in lista_ac:
            interno = getattr(fn, '__wrapped__', None) or getattr(fn, 'f', None) or fn
            nome_fn = getattr(interno, '__name__', '') or getattr(fn, '__name__', '')
            desc_fn = str(getattr(interno, 'descricao', '') or '')
            if 'ratificar_acordo' in nome_fn or 'ratificar acordo' in desc_fn.lower():
                return True
        return False

    def _eh_acao_homologar_acordo(acao_obj: Any) -> bool:
        if not acao_obj:
            return False
        lista_ac = acao_obj if isinstance(acao_obj, tuple) else (acao_obj,)
        for fn in lista_ac:
            interno = getattr(fn, '__wrapped__', None) or getattr(fn, 'f', None) or fn
            nome_fn = getattr(interno, '__name__', '') or getattr(fn, '__name__', '')
            if any(k in nome_fn for k in ('xpacopad', 'homacordo', 'xphte', 'xpacopar', 'de_hte', 'homologacao_acordo_ou_hte')):
                return True
        return False

    chaves_ratificar_suprimir: set = set()
    if len(pendentes_proc) > 1:
        candidatos_ratificar = []
        outras_entradas = []
        for b_i, it_i, ch_i in pendentes_proc:
            exp_i = explicar(it_i, driver) if b_i == 'execucao_direta' else None
            if exp_i and _eh_acao_ratificar_acordo(exp_i.get('acao')):
                candidatos_ratificar.append((b_i, it_i, ch_i))
            else:
                outras_entradas.append((b_i, it_i, ch_i, exp_i))

        if candidatos_ratificar and outras_entradas:
            tem_homologacao = False
            for b_o, it_o, _ch_o, exp_o in outras_entradas:
                if exp_o and _eh_acao_homologar_acordo(exp_o.get('acao')):
                    tem_homologacao = True
                    break
                if b_o == 'analise':
                    txt_o = extrair_texto_peticao_via_api(driver, it_o)
                    if txt_o:
                        ac_o = _detectar_acao_analise(txt_o, _dados(), item=it_o, driver=driver)
                        if _eh_acao_homologar_acordo(ac_o):
                            tem_homologacao = True
                            break
            if tem_homologacao:
                for _, _, ch_r in candidatos_ratificar:
                    chaves_ratificar_suprimir.add(ch_r)
                    logger.info(
                        "[PET_CONFLITO] %s: pulando ato_ratificar_acordo (outra peticao do processo ja ratifica/homologa o acordo — apenas Sentenca)",
                        ch_r,
                    )

    processo_aberto = False
    dados_extraidos = False

    def _garantir_aberto(item_ref) -> None:
        nonlocal processo_aberto, dados_extraidos
        if not processo_aberto:
            _abrir_processo(driver, item_ref)
            processo_aberto = True
        if not dados_extraidos:
            extrair_dados_processo(driver, caminho_json='dadosatuais.json', debug=False)
            dados_extraidos = True

    try:
        for bucket, item, chave in pendentes_proc:
            if chave in chaves_ratificar_suprimir:
                marcar_processo_executado_pet(chave, progresso)
                stats['sucesso'] += 1
                continue
            if bucket == 'apagar':
                if st_proc.get('teve_acao_superior'):
                    logger.info(f"[PET_CONFLITO] {chave}: pulando 'apagar' (processo ja recebeu acao prioritaria)")
                else:
                    logger.info(f"[PET_APAGAR] {chave}: separado em apagar (sem marcar GIGS)")
                marcar_processo_executado_pet(chave, progresso)
                stats['sucesso'] += 1
                continue

            if bucket == 'analise':
                logger.info(f"[PET_EXEC] analise | {num_proc or '?'} | {getattr(item, 'tipo_peticao', '?')}")
                try:
                    _garantir_aberto(item)
                    # Reavalia com dadosatuais.json ja atualizado (ex.: _cond_impugnacao_liq)
                    exp_pos = explicar(item, driver)
                    if exp_pos and exp_pos.get('bucket') == 'execucao_direta' and exp_pos.get('acao'):
                        bucket = 'execucao_direta'
                    else:
                        ok = analise_pet(driver, item, st_proc=st_proc, dados_ja_extraidos=True)
                        if ok:
                            marcar_processo_executado_pet(chave, progresso)
                            stats['sucesso'] += 1
                        else:
                            stats['erro'] += 1
                        continue
                except RuntimeError:
                    raise
                except Exception as e:
                    logger.error(f"[PET_EXEC] analise {num_proc or '?'}: {e}")
                    stats['erro'] += 1
                    continue

            # execucao_direta ou apagar
            exp = explicar(item, driver)
            acao = exp.get('acao') if exp else resolver_acao(item, driver)
            if not acao:
                logger.warning(f"[PET_EXEC] Sem acao para {num_proc or '?'} em '{bucket}'")
                continue

            fallback_id = f"{bucket}:{exp.get('indice_regra')}" if exp and exp.get('indice_regra') else bucket
            pendentes, novas_sigs = _filtrar_acoes_pendentes(acao, item, st_proc, fallback_id=fallback_id)
            if not pendentes:
                logger.info(f"[PET_DEDUP] {chave}: mesma acao ja executada no processo neste run")
                marcar_processo_executado_pet(chave, progresso)
                stats['sucesso'] += 1
                continue

            logger.info(f"[PET_EXEC] {bucket} | {num_proc or '?'} | {getattr(item, 'tipo_peticao', '?')}")
            try:
                _garantir_aberto(item)
                ok, gravou_minuta = _executar_com_contexto_minuta(
                    driver, st_proc, lambda: _executar_acao(driver, item, pendentes)
                )
                if ok:
                    st_proc['acoes_executadas'].update(novas_sigs)
                    if bucket != 'apagar':
                        st_proc['teve_acao_superior'] = True
                    if gravou_minuta or any(
                        not _eh_subacao_gigs(fn) and getattr(fn, '__name__', '') != 'finalizar_pericia'
                        for fn in pendentes
                    ):
                        st_proc['teve_ato_judicial'] = True
                    marcar_processo_executado_pet(chave, progresso)
                    stats['sucesso'] += 1
                else:
                    stats['erro'] += 1
            except RuntimeError:
                raise
            except Exception as e:
                logger.error(f"[PET_EXEC] {num_proc or '?'}: {e}")
                stats['erro'] += 1
    finally:
        if processo_aberto:
            _fechar_abas_extras(driver)

    return stats


class PETOrquestrador:
    """Orquestrador do pipeline de peticoes (execucao unificada por processo)."""

    def __init__(self, driver: Any):
        self.driver = driver
        self.progresso: dict = carregar_progresso_pet()

    def executar(self, dry_run: bool = False) -> Dict[str, int]:
        logger.info('=' * 60)
        logger.info('[PET_ORQ] Iniciando pipeline peticoes (unificado por processo)')

        itens = PeticaoAPIClient().fetch(self.driver)
        if not itens:
            logger.info('[PET_ORQ] Nenhuma peticao encontrada')
            return {'total': 0, 'sucesso': 0, 'erro': 0}

        logger.info(f'[PET_ORQ] {len(itens)} peticoes carregadas')
        buckets = _classificar(itens)

        logger.info('[PET_ORQ] Distribuicao por rubrica:')
        for nome in ['ignorar'] + BUCKETS_ORDEM:
            qtd = len(buckets.get(nome, []))
            if qtd:
                logger.info(f'  {nome}: {qtd}')

        if dry_run:
            return montar_relatorio_dry_run(itens)

        if buckets.get('apagar'):
            logger.info('[PET_ORQ] Apagar: %d itens -> separados em apagar (sem marcar GIGS)', len(buckets['apagar']))

        # Agrupa peticoes por processo preservando a prioridade da melhor rubrica do processo
        grupos_proc: Dict[str, List[tuple]] = {}
        for nome in BUCKETS_ORDEM:
            for item in buckets.get(nome, []):
                num_proc = getattr(item, 'numero_processo', '') or _chave_peticao(item)
                grupos_proc.setdefault(num_proc, []).append((nome, item))

        # Processa primeiro processos com execucao_direta, depois analise, depois apenas apagar
        ordem_procs = sorted(
            grupos_proc.items(),
            key=lambda par: min(_prioridade_bucket(b) for b, _ in par[1]),
        )

        logger.info(
            '[PET_ORQ] %d processo(s) unico(s) agendados para execucao unificada',
            len(ordem_procs),
        )

        stats = {'total': len(itens), 'sucesso': 0, 'erro': 0}
        estado_por_proc: Dict[str, dict] = {}

        # Marca ignorar no estado do processo para impedir apagar indevido no mesmo processo
        for item_ign in buckets.get('ignorar', []):
            num_ign = getattr(item_ign, 'numero_processo', '') or ''
            if num_ign:
                _obter_estado_processo(estado_por_proc, num_ign)['teve_acao_superior'] = True

        for num_proc, entradas in ordem_procs:
            try:
                s = _executar_processo_unificado(
                    self.driver, num_proc, entradas, self.progresso, estado_por_proc=estado_por_proc
                )
                stats['sucesso'] += s['sucesso']
                stats['erro'] += s['erro']
            except RuntimeError as e:
                if 'RESTART_PET' in str(e):
                    logger.error(f'[RESTART] {e}')
                    raise
                stats['erro'] += 1

        logger.info('=' * 60)
        logger.info(f"[PET_ORQ] Concluido: {stats['sucesso']}/{stats['total']} sucesso, {stats['erro']} erros")
        logger.info('=' * 60)
        return stats


def executar_fluxo_pet(driver: Any) -> bool:
    """Entry point do pipeline de peticoes (compativel com x.py)."""
    try:
        orq = PETOrquestrador(driver)
        stats = orq.executar()
        return stats['erro'] == 0
    except RuntimeError as e:
        if 'RESTART_PET' in str(e):
            raise
        logger.error(f'[PET_FLUXO] Erro fatal: {e}')
        return False


@dataclass
class PeticaoItem:
    """Modelo de dados para item de peticao do escaninho."""
    numero_processo: str
    tipo_peticao: str
    descricao: str
    tarefa: str
    fase: str
    data_juntada: str
    eh_perito: bool = False
    parte: str = ""
    id_processo: str = ""
    id_item: str = ""
    id_usuario: str = ""
    nome_usuario: str = ""
    data_audiencia: Optional[str] = None
    polo: Optional[str] = None

    @property
    def texto_classificacao(self) -> str:
        return f"{self.tipo_peticao} {self.descricao} {self.tarefa} {self.fase}"


_JS_FETCH = """
const tamPag   = arguments[0] || 100;
const callback = arguments[1];

function asArray(d) {
  if (!d) return [];
  if (Array.isArray(d)) return d;
  if (Array.isArray(d.resultado)) return d.resultado;
  if (d.resultado && Array.isArray(d.resultado.conteudo)) return d.resultado.conteudo;
  if (Array.isArray(d.conteudo)) return d.conteudo;
  if (Array.isArray(d.dados)) return d.dados;
  return [];
}

(async function () {
  var base = location.origin;
  var hdrs = { 'Accept': 'application/json' };
  var ep   = base + '/pje-comum-api/api/escaninhos/peticoesjuntadas';
  try {
    var r = await fetch(ep + '?pagina=1&tamanhoPagina=' + tamPag + '&ordenacaoCrescente=true',
                        { credentials: 'include', headers: hdrs });
    if (!r.ok) { callback({ erro: 'STATUS_' + r.status, resultado: [] }); return; }
    var data  = await r.json();
    var todos = asArray(data);
    if (!todos.length) { callback({ erro: 'SEM_DADOS', resultado: [] }); return; }
    var meta = (data && data.resultado && !Array.isArray(data.resultado)) ? data.resultado : data;
    var totalReg = Number((meta && (meta.totalRegistros || meta.qtdRegistros || meta.totalElementos)) || 0);
    var totalPags = Number(
      (meta && (meta.qtdPaginas || meta.totalPaginas || meta.quantidadePaginas || meta.totalPages)) ||
      (totalReg > 0 ? Math.ceil(totalReg / tamPag) : 0) ||
      1
    );
    var maxPags = 20;
    var paginasLidas = 1;
    if (totalPags > 1) {
      for (var pg = 2; pg <= Math.min(totalPags, maxPags); pg++) {
        try {
          var r2 = await fetch(ep + '?pagina=' + pg + '&tamanhoPagina=' + tamPag + '&ordenacaoCrescente=true',
                               { credentials: 'include', headers: hdrs });
          if (!r2.ok) break;
          var lote = asArray(await r2.json());
          if (!lote.length) break;
          todos = todos.concat(lote);
          paginasLidas++;
        } catch (e) { break; }
      }
    } else if (todos.length >= tamPag) {
      for (var pg = 2; pg <= maxPags; pg++) {
        try {
          var r2 = await fetch(ep + '?pagina=' + pg + '&tamanhoPagina=' + tamPag + '&ordenacaoCrescente=true',
                               { credentials: 'include', headers: hdrs });
          if (!r2.ok) break;
          var lote = asArray(await r2.json());
          if (!lote.length) break;
          todos = todos.concat(lote);
          paginasLidas++;
          if (lote.length < tamPag) break;
        } catch (e) { break; }
      }
    }
    callback({ endpoint: 'peticoesjuntadas', resultado: todos, totalPaginas: totalPags, paginasLidas: paginasLidas });
  } catch (e) {
    callback({ erro: 'ASYNC_ERR: ' + e.message, resultado: [] });
  }
})();
"""


class PeticaoAPIClient:
    """Busca peticoes do escaninho via JavaScript direto."""

    def fetch(self, driver: Any, tamanho_pagina: int = 100) -> list:
        try:
            driver.set_script_timeout(60)
            res = driver.execute_async_script(_JS_FETCH, tamanho_pagina)
        finally:
            try:
                driver.set_script_timeout(30)
            except Exception:
                pass

        if not res or res.get('erro'):
            logger.warning(f"[PET_API] {(res or {}).get('erro', 'sem_resposta')}")
            return []

        dados = res.get('resultado', [])
        filtrados = [raw for raw in dados if raw and not _eh_documento_interno_juizo_raw(raw)]
        if len(filtrados) != len(dados):
            logger.info(
                f"[PET_API] Filtrados {len(dados) - len(filtrados)} doc(s) internos do juizo "
                f"(Planilha de Atualizacao / Servidor)"
            )
        logger.info(
            f"[PET_API] {len(filtrados)} peticoes via '{res.get('endpoint', '?')}' "
            f"(paginas={res.get('paginasLidas', 1)}/{res.get('totalPaginas', 1)})"
        )
        return [_normalizar(raw) for raw in filtrados]


_PAPEIS_INTERNOS_JUIZO = (
    'servidor',
    'magistrado',
    'juiz',
    'diretor de secretaria',
    'assessor',
)

_TIPOS_INTERNOS_JUIZO_PET = (
    'planilha de atualizacao de calculos',
    'planilha de atualizacao',
)


def _eh_documento_interno_juizo_raw(raw: dict) -> bool:
    """Espelha `ehDocumentoInternoJuizo` do RoboPJE (v2.5.104): ignora Planilha de Atualização
    e documentos juntados por Servidor/Magistrado/Assessor/Diretor de Secretaria."""
    if not isinstance(raw, dict):
        return False
    papel = normalizar_texto(
        str(
            raw.get('nomePapelUsuarioDocumento')
            or raw.get('papelUsuarioDocumento')
            or raw.get('papelUsuario')
            or raw.get('perfilUsuario')
            or raw.get('tipoUsuario')
            or ''
        )
    )
    if any(p in papel for p in _PAPEIS_INTERNOS_JUIZO):
        return True
    tipo = normalizar_texto(
        str(
            raw.get('nomeTipoProcessoDocumento')
            or raw.get('nomeTipoPeticao')
            or raw.get('descricaoTipoPeticao')
            or raw.get('tipoPeticao')
            or raw.get('tipo')
            or raw.get('tipoDocumento')
            or ''
        )
    )
    return any(tipo.startswith(p) or tipo == p for p in _TIPOS_INTERNOS_JUIZO_PET)


def _detectar_eh_perito_raw(raw: dict, tipo_peticao: str = '', descricao: str = '') -> bool:
    """Espelha `detectarEhPerito` do RoboPJE (v2.5.116): reconhece Perito por tipoPolo/polo,
    papelUsuarioDocumento, nomeSignatario/nomeResponsavel e tipos de Laudo/Esclarecimentos."""
    if not isinstance(raw, dict):
        return False
    if raw.get('ehPerito') is True or raw.get('perito') is True:
        return True
    tipo_norm = normalizar_texto(tipo_peticao or raw.get('nomeTipoProcessoDocumento') or raw.get('tipo') or raw.get('tipoDocumento') or '')
    if tipo_norm.startswith('apresentacao de laudo pericial') or tipo_norm.startswith('apresentacao de esclarecimentos'):
        return True
    campos = (
        raw.get('papelUsuarioDocumento'),
        raw.get('papelUsuario'),
        raw.get('tipoUsuario'),
        raw.get('perfilUsuario'),
        raw.get('tipoPolo'),
        raw.get('polo'),
        raw.get('poloPeticionante'),
        raw.get('nomePapelUsuarioDocumento'),
        raw.get('nomeUsuario'),
        raw.get('nomeUsuarioDocumento'),
        raw.get('nomeSignatario'),
        raw.get('nomeResponsavel'),
        raw.get('nomePessoaJuntada'),
        raw.get('criador'),
        raw.get('signatario'),
        tipo_peticao,
        raw.get('tipo'),
        raw.get('tipoDocumento'),
        raw.get('titulo'),
        descricao,
    )
    return any('perito' in normalizar_texto(str(v or '')) for v in campos)


def _normalizar(raw: dict) -> PeticaoItem:
    proc = raw.get('processo') or raw.get('processoJudicial') or {}
    numero = (proc.get('numero') or proc.get('numeroProcesso') or
              raw.get('numeroProcesso') or raw.get('nrProcesso') or '')

    polo_raw = (raw.get('poloPeticionante') or raw.get('tipoPolo') or '').upper()
    polo_label = ('Ativo'    if 'ATIVO'     in polo_raw else
                  'Passivo'  if 'PASSIVO'   in polo_raw else
                  'Perito'   if 'PERITO'    in polo_raw else
                  'Terceiro' if 'TERCEIRO'  in polo_raw else polo_raw)
    polo_key   = ('ativo'    if 'ATIVO'     in polo_raw else
                  'passivo'  if 'PASSIVO'   in polo_raw else None)
    papel = (
        raw.get('nomePapelUsuarioDocumento')
        or raw.get('papelUsuarioDocumento')
        or raw.get('papelUsuario')
        or ''
    ).strip()
    parte = f"{polo_label} ({papel})" if polo_label and papel else polo_label or papel

    tarefa_obj = raw.get('tarefa') or raw.get('tarefaAtual')
    if not isinstance(tarefa_obj, dict):
        tarefa_obj = {}
    tarefa = (raw.get('nomeTarefa') or tarefa_obj.get('nome') or
              tarefa_obj.get('descricao') or '')

    tipo_pet = (raw.get('nomeTipoProcessoDocumento') or raw.get('nomeTipoPeticao') or
                raw.get('descricaoTipoPeticao') or raw.get('tipoPeticao') or '')
    desc_pet = (
        raw.get('descricaoDocumento')
        or raw.get('descricao')
        or raw.get('descricaoPeticao')
        or raw.get('titulo')
        or ''
    )

    return PeticaoItem(
        numero_processo=numero,
        tipo_peticao=tipo_pet,
        descricao=desc_pet,
        tarefa=tarefa,
        fase=(raw.get('faseProcessual') or raw.get('fase') or raw.get('nomeFase') or
              proc.get('fase') or ''),
        data_juntada=(raw.get('dataJuntada') or raw.get('dataCadastro') or ''),
        eh_perito=_detectar_eh_perito_raw(raw, tipo_pet, desc_pet),
        parte=parte,
        polo=polo_key,
        id_processo=(proc.get('id') or proc.get('idProcesso') or raw.get('idProcesso') or ''),
        id_item=(raw.get('idDocumento') or raw.get('idPeticao') or raw.get('id') or ''),
        id_usuario=str(
            raw.get('idUsuarioDocumento')
            or raw.get('idUsuario')
            or raw.get('idSignatario')
            or raw.get('idPessoa')
            or raw.get('idUsuarioJuntada')
            or ''
        ).strip(),
        nome_usuario=str(
            raw.get('nomeUsuarioDocumento')
            or raw.get('nomeUsuario')
            or raw.get('nomeSignatario')
            or raw.get('nomePeticionante')
            or raw.get('nomePessoa')
            or ''
        ).strip(),
    )


def carregar_progresso_pet() -> dict:
    """Carrega progresso salvo do PET."""
    try:
        return carregar_progresso_unificado('pet')
    except Exception:
        return {}


def salvar_progresso_pet(progresso: dict) -> None:
    """Salva progresso do PET."""
    try:
        salvar_progresso_unificado('pet', progresso)
    except Exception:
        pass


def _chave_peticao(item: Any) -> str:
    """Retorna chave unica por peticao (numero_processo:id_item) para evitar skip de peticoes novas."""
    if isinstance(item, str):
        return item.strip()
    numero = str(getattr(item, 'numero_processo', '') or '').strip()
    id_item = str(getattr(item, 'id_item', '') or '').strip()
    if numero and id_item:
        return f"{numero}:{id_item}"
    return numero


def marcar_processo_executado_pet(processo_id: str, progresso: dict) -> None:
    """Marca peticao (numero:id_item) ou processo como executado no progresso PET."""
    try:
        chave = str(processo_id or '').strip()
        if not chave:
            return
        if ':' in chave:
            from datetime import datetime
            tarefas = progresso.setdefault('tarefas_executadas', [])
            if chave not in tarefas:
                tarefas.append(chave)
            progresso.setdefault('datas_execucao', {})[chave] = datetime.now().strftime('%Y-%m-%d')
            salvar_progresso_pet(progresso)
            logger.info(f"[PROGRESSO_PET][{chave}] ✅ Peticao marcada como executada")
            return
        marcar_processo_executado_unificado('pet', chave, progresso, sucesso=True)
    except Exception:
        pass


def processo_ja_executado_pet(processo_id: str, progresso: dict) -> bool:
    """Verifica se peticao (numero:id_item) ou processo ja foi executado no PET."""
    try:
        chave = str(processo_id or '').strip()
        if not chave:
            return False
        if ':' in chave:
            return chave in (progresso.get('tarefas_executadas') or [])
        return processo_ja_executado_unificado(chave, progresso)
    except Exception:
        return False


if __name__ == '__main__':
    import sys as _sys
    import os as _os
    _sys.path.insert(0, _os.path.abspath(_os.path.join(_os.path.dirname(__file__), '..', '..')))
    logger.info('[PET] executando como script')
    run_pet()
