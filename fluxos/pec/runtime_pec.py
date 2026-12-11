"""PEC - Runtime Consolidado"""

import json
import logging
import re
from datetime import date, datetime, timedelta

from Fix.utils import remover_acentos, normalizar_texto
from pathlib import Path
from typing import Any, Dict, List, Optional

from Fix import espera

from pje_api import PjeApiClient, buscar_todas_paginas, session_from_driver
from Fix.extracao import extrair_dados_processo, criar_gigs
from Fix.monitoramento_progresso_unificado import (
    carregar_progresso_unificado,
    salvar_progresso_unificado,
    processo_ja_executado_unificado,
    marcar_processo_executado_unificado,
    extrair_numero_processo_unificado,
    verificar_acesso_negado_unificado,
    formatar_numero_cnj,
)
from utilitarios_processamento import run_batch, resultado_ok, resultado_falha
from .regras_execucao import BUCKET_ORDEM, determinar_regra

logger = logging.getLogger(__name__)

from Fix.variaveis import url_processo_detalhe
from Fix.abas import fechar_abas_extras as _fechar_abas_extras
from Fix.browser_suporte import is_browsing_context_discarded_error


class AtividadePEC:
    def __init__(self, numero_processo, observacao, status, data_prazo, tipo_gigs, id_processo=None, id_atividade=None):
        self.numero_processo = numero_processo
        self.id_processo = id_processo
        self.observacao = observacao
        self.status = status
        self.data_prazo = data_prazo
        self.tipo_gigs = tipo_gigs
        self.id_atividade = id_atividade


class PECAPIClient:
    def fetch_atividades_vencidas(self, driver: Any, tamanho_pagina: int = 100) -> Optional[List[AtividadePEC]]:
        logger.info("[PECAPIClient] Iniciando fetch_atividades_vencidas (API Gateway)...")
        try:
            sess, trt_host = session_from_driver(driver)
            client = PjeApiClient(sess, trt_host)
        except Exception as exc:
            logger.error(f"[PECAPIClient] Erro ao preparar sessao autenticada: {exc}")
            return None

        resultado = buscar_todas_paginas(
            client,
            "/pje-gigs-api/api/relatorioatividades/",
            params_base={
                'filtrarVencidas': 'true',
                'ordenacaoCrescente': 'true',
                'filtrarPorDestinatario': 'false',
                'filtrarPorLocalizacao': 'false',
            },
            page_param='pagina',
            size_param='tamanhoPagina',
            pagina_inicial=1,
            tamanho_pagina=tamanho_pagina,
            limite_paginas=500,
            timeout=60,
        )

        if not resultado.get('ok'):
            erro = resultado.get('error') or {}
            logger.error(f"[PECAPIClient] Erro ao buscar atividades: {erro.get('type', 'sem_resposta')}")
            logger.error(f"[PECAPIClient] HTTP erro: status={resultado.get('status', '?')} detalhe={erro.get('message', '?')}")
            return None

        dados = resultado.get('data') or []
        total = len(dados)
        logger.info(f"[PECAPIClient] OK {len(dados)}/{total} atividades carregadas")

        atividades = [
            AtividadePEC(
                numero_processo=(item.get("processo") or {}).get("numero") or (item.get("processo") or {}).get("numeroProcesso") or "",
                observacao=(item.get("observacao") or "").strip(),
                status=(item.get("statusAtividade") or "").upper(),
                data_prazo=(item.get("dataPrazo") or "")[:10],
                tipo_gigs=(item.get("tipoAtividade") or {}).get("descricao") or (item.get("tipoAtividade") or {}).get("nome") or "",
                id_processo=(item.get("processo") or {}).get("id") or item.get("idProcesso"),
                id_atividade=item.get("id") or item.get("idAtividade"),
            )
            for item in dados
        ]
        logger.info(f"[PECAPIClient] Total de atividades parseadas: {len(atividades)}")
        if atividades:
            logger.debug(f"[PECAPIClient] Exemplo: {vars(atividades[0])}")
        return atividades


def gerar_regex_geral(termo: str) -> re.Pattern:
    """Gera regex flexivel para um termo, permitindo pontuacao entre palavras."""
    termo_norm: str = normalizar_texto(termo)
    palavras: List[str] = termo_norm.split()
    partes: List[str] = [re.escape(p) for p in palavras]
    regex: str = r''
    for i, parte in enumerate(partes):
        regex += parte
        if i < len(partes) - 1:
            regex += r'[\s\w\.,;:!\-–—()]*'
    return re.compile(rf"{regex}", re.IGNORECASE)


def _montar_url_processo(numero_cnj: str, base_url: str = "https://pje.trt2.jus.br") -> str:
    """Monta URL de detalhe do processo para navegacao direta no PJe."""
    numero_texto = str(numero_cnj or "")
    numero_limpo = ''.join(filter(str.isdigit, numero_texto))
    identificador = numero_limpo if len(numero_limpo) == 20 else numero_texto
    return f"{base_url}/pjekz/processo/{identificador}/detalhe"


def carregar_progresso_pec() -> Dict[str, Any]:
    """Carrega o estado de progresso usando sistema unificado."""
    return carregar_progresso_unificado('pec')


def salvar_progresso_pec(progresso: Dict[str, Any]) -> bool:
    """Salva o estado de progresso usando sistema unificado."""
    salvar_progresso_unificado('pec', progresso)
    return True


def extrair_numero_processo_pec(driver: Any) -> Optional[str]:
    """Extrai o numero do processo da URL ou elemento da pagina (adaptado para PEC)."""
    try:
        url = getattr(driver, 'current_url', '') or ''
        if "processo/" in url:
            match = re.search(r"processo/(\d+)", url)
            if match:
                numero_limpo = match.group(1)
                if len(numero_limpo) == 20:
                    n = numero_limpo
                    numero_formatado = f"{n[:7]}-{n[7:9]}.{n[9:13]}.{n[13:14]}.{n[14:16]}.{n[16:]}"
                    logger.info(f"[PROGRESSO_PEC]  Numero extraido da URL e formatado: {numero_formatado}")
                    return numero_formatado
                logger.info(f"[PROGRESSO_PEC]  Numero extraido da URL: {numero_limpo}")
                return numero_limpo

        try:
            candidatos = espera.elementos(driver, 'h1, h2, h3, .processo-numero, [data-testid*="numero"], .cabecalho, .numero-processo', teto=2)
            for elemento in candidatos:
                texto = getattr(elemento, 'text', '').strip()
                match = re.search(r'(\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4})', texto)
                if match:
                    numero_limpo = re.sub(r'[^\d]', '', match.group(1))
                    logger.info(f"[PROGRESSO_PEC]  Numero extraido do elemento: {numero_limpo}")
                    return numero_limpo
        except Exception as inner_e:
            logger.info(f"[PROGRESSO_PEC]  Erro ao buscar por seletores: {inner_e}")

        try:
            script = """
                var textoCompleto = document.body.innerText || document.body.textContent || '';
                var matches = textoCompleto.match(/\\d{7}-\\d{2}\\.\\d{4}\\.\\d\\.\\d{2}\\.\\d{4}/g);
                if (matches && matches.length > 0) {
                    return matches[0].replace(/[^\\d]/g, '');
                }
                var titulo = document.title;
                var matchTitulo = titulo.match(/\\d{7}-\\d{2}\\.\\d{4}\\.\\d\\.\\d{2}\\.\\d{4}/);
                if (matchTitulo) {
                    return matchTitulo[0].replace(/[^\\d]/g, '');
                }
                return null;
            """
            fn = getattr(driver, 'execute_script', None)
            numero_js = fn(script) if fn else None
            if numero_js:
                logger.info(f"[PROGRESSO_PEC]  Numero extraido via JavaScript: {numero_js}")
                return numero_js
        except Exception as js_e:
            logger.info(f"[PROGRESSO_PEC]  Erro no JavaScript de extracao: {js_e}")

        logger.info("[PROGRESSO_PEC]  Nenhum numero de processo encontrado")
        return None
    except Exception as e:
        logger.info(f"[PROGRESSO_PEC][ERRO] Falha ao extrair numero do processo: {e}")
        return None


def verificar_acesso_negado_pec(driver: Any) -> bool:
    """Verifica se estamos na pagina de acesso negado no sistema PEC."""
    try:
        url_atual = driver.current_url
        return "acesso-negado" in url_atual.lower() or "login.jsp" in url_atual.lower()
    except Exception as e:
        msg = str(e)
        logger.error(f"[PROGRESSO_PEC][ERRO] Falha ao verificar acesso negado: {msg}")
        if "browsing context has been discarded" in msg.lower() or "session deleted because of page crash" in msg.lower():
            return True
        return False


def obter_chave_tarefa_pec(atv: Any, observacao: Optional[str] = None) -> str:
    """Gera chave identificadora única para a tarefa no fluxo PEC."""
    if hasattr(atv, 'numero_processo'):
        numero = atv.numero_processo or ""
        obs = normalizar_texto(getattr(atv, 'observacao', '') or '')
        id_atv = getattr(atv, 'id_atividade', None)
    elif isinstance(atv, dict):
        numero = atv.get('numero_processo') or atv.get('numero') or ""
        obs = normalizar_texto(atv.get('observacao') or '')
        id_atv = atv.get('id_atividade') or atv.get('id')
    else:
        numero = str(atv or "")
        obs = normalizar_texto(observacao or "")
        id_atv = None

    num_norm = formatar_numero_cnj(numero) or numero.strip()
    partes = [num_norm]
    if id_atv:
        partes.append(f"id:{id_atv}")
    if obs:
        partes.append(obs)
    return "::".join(partes)


def _chave_sisb_pendente_pec(atv: Any) -> str:
    """Chave estável mesmo se o GIGS receber outro id de atividade."""
    return '::'.join(p for p in obter_chave_tarefa_pec(atv).split('::') if not p.startswith('id:'))


def tarefa_sisb_pendente_conferencia_pec(atv: Any, progresso: Dict[str, Any]) -> bool:
    pendentes = progresso.get('tarefas_sisb_pendentes') or {}
    return isinstance(pendentes, dict) and _chave_sisb_pendente_pec(atv) in pendentes


def tarefa_ja_executada_pec(atv: Any, progresso: Optional[Dict[str, Any]] = None) -> bool:
    """Verifica se uma tarefa específica do PEC já foi executada."""
    if not atv:
        return False
    if progresso is None:
        progresso = carregar_progresso_pec()

    def _canonica(k: str) -> str:
        """Chave sem o segmento `id:<x>`."""
        return "::".join(p for p in str(k).split("::") if not p.startswith("id:"))

    chave = obter_chave_tarefa_pec(atv)
    tarefas_executadas = progresso.get("tarefas_executadas", [])

    chave_canon = _canonica(chave)
    for salva in tarefas_executadas:
        if not isinstance(salva, str):
            continue
        if salva == chave or _canonica(salva) == chave_canon:
            return True

    if hasattr(atv, 'numero_processo') and getattr(atv, 'observacao', None):
        num_norm = formatar_numero_cnj(atv.numero_processo) or atv.numero_processo.strip()
        chave_simples = f"{num_norm}::{normalizar_texto(atv.observacao)}"
        if chave_simples in tarefas_executadas:
            return True

    return False


def marcar_tarefa_executada_pec(
    atv: Any,
    progresso: Optional[Dict[str, Any]] = None,
    status: str = "SUCESSO",
    detalhes: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Marca tarefa como executada (ou com erro) no fluxo PEC usando sistema unificado."""
    if not atv:
        return progresso
    if progresso is None:
        progresso = carregar_progresso_pec()

    chave = obter_chave_tarefa_pec(atv)
    sucesso = True if (status or "").upper() == "SUCESSO" else False
    hoje = datetime.now().strftime("%Y-%m-%d")

    tarefas_exec = progresso.setdefault("tarefas_executadas", [])
    tarefas_err = progresso.setdefault("tarefas_com_erro", [])
    datas = progresso.setdefault("datas_execucao", {})

    if sucesso:
        if chave not in tarefas_exec:
            tarefas_exec.append(chave)
        if chave in tarefas_err:
            tarefas_err.remove(chave)
        datas[chave] = hoje
        logger.info(f"[PROGRESSO_PEC] ✅ Tarefa marcada como executada: {chave}")
    else:
        if chave not in tarefas_err and chave not in tarefas_exec:
            tarefas_err.append(chave)
        datas[chave] = hoje
        logger.info(f"[PROGRESSO_PEC] ❌ Tarefa marcada com erro: {chave}")

    num = getattr(atv, 'numero_processo', str(atv) if not isinstance(atv, dict) else atv.get('numero_processo', ''))
    if num:
        marcar_processo_executado_unificado('pec', num, progresso, sucesso=sucesso, motivo=detalhes)

    salvar_progresso_pec(progresso)
    return progresso


def processo_ja_executado_pec(numero_processo: str, progresso: Optional[Dict[str, Any]] = None) -> bool:
    """Verifica se o processo ja foi executado no fluxo PEC usando sistema unificado."""
    if not numero_processo:
        return False
    if progresso is None:
        progresso = carregar_progresso_pec()
    return processo_ja_executado_unificado(numero_processo, progresso)


def marcar_processo_executado_pec(
    numero_processo: Any,
    progresso: Optional[Dict[str, Any]] = None,
    status: str = "SUCESSO",
    detalhes: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Marca processo como executado no fluxo PEC usando sistema unificado."""
    if hasattr(numero_processo, 'numero_processo') or (isinstance(numero_processo, dict) and ('observacao' in numero_processo or 'id_atividade' in numero_processo)):
        return marcar_tarefa_executada_pec(numero_processo, progresso, status=status, detalhes=detalhes)
    if not numero_processo:
        return progresso
    if progresso is None:
        progresso = carregar_progresso_pec()
    sucesso = True if (status or "").upper() == "SUCESSO" else False
    # como erro — evita duplicação de estado (processo em executados E em erros)
    if not sucesso and processo_ja_executado_pec(str(numero_processo), progresso):
        logger.info(f'[PROGRESSO_PEC] Já executado com sucesso — ignorando erro: {numero_processo}')
        return progresso
    marcar_processo_executado_unificado('pec', str(numero_processo), progresso, sucesso=sucesso, motivo=detalhes)
    return progresso


CALENDARIO_DIAS_UTEIS_PATH = Path('dias-uteis-trt2-2025.json')
from Fix.calendario import (
    _arquivos_calendario,
    carregar_calendario_dias_uteis as _carregar_calendario_dias_uteis,
    dia_util_anterior as _dia_util_anterior,
    somar_dias_uteis as _somar_dias_uteis,
)


def _parse_data_ecarta(valor):
    if not valor:
        return None
    valor_limpo = valor.strip()
    if not valor_limpo:
        return None
    parte_data = re.split(r'[\sT]', valor_limpo)[0]
    formatos = ('%d/%m/%Y', '%d/%m/%y', '%Y-%m-%d')
    for fmt in formatos:
        try:
            return datetime.strptime(parte_data, fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(parte_data).date()
    except ValueError:
        return None


def _obter_numero_processo(driver, log):
    process_number = None
    try:
        extrair_dados_processo(driver, caminho_json='dadosatuais.json', debug=False)
    except Exception:
        pass
    try:
        p = Path('dadosatuais.json')
        if p.exists():
            j = json.loads(p.read_text(encoding='utf-8'))
            maybe = j.get('numero') if isinstance(j, dict) else None
            if isinstance(maybe, (list, tuple)) and len(maybe) > 0:
                process_number = maybe[0]
            elif isinstance(maybe, str):
                process_number = maybe
    except Exception as e:
        if log:
            logger.error(f"[CARTA][DADOSATUAIS] Erro ao ler dadosatuais.json: {e}")
    return process_number


def _eh_item_ecarta_negativo(item) -> bool:
    status = str(item.get('STATUS', '') or '')
    falso_positivo = bool(item.get('FALSO_POSITIVO'))
    return bool(re.search(r'devolvid[oa]|rejeitad[oa]', status, re.IGNORECASE) or falso_positivo)


def _ordenar_dados_ecarta(dados):
    """Ordena resultados eCarta: positivos (entregues) primeiro, depois demais não-negativos, por fim negativos."""
    if not dados:
        return []

    def _chave(item):
        if _eh_item_ecarta_negativo(item):
            return 2
        status = str(item.get('STATUS', '') or '')
        if item.get('DATA_ENTREGA') or re.search(r'entregue', status, re.IGNORECASE):
            return 0
        return 1

    return sorted(dados, key=_chave)


def extrair_endereco_intimacao(conteudo: str) -> str:
    """Extrai o texto após 'ENDEREÇO:' (preferencialmente logo abaixo de 'DESTINATÁRIO:') de HTML ou texto de PDF."""
    if not conteudo or not isinstance(conteudo, str):
        return ''
    import html as _html

    texto = conteudo
    if '<' in texto and '>' in texto:
        texto = re.sub(r'(?i)<\s*br\s*/?\s*>', '\n', texto)
        texto = re.sub(r'(?i)</\s*(p|div|tr|li|h[1-6])\s*>', '\n', texto)
        texto = re.sub(r'<[^>]+>', ' ', texto)
    texto = _html.unescape(texto).replace('\xa0', ' ')
    linhas = [re.sub(r'[ \t]+', ' ', ln).strip() for ln in re.split(r'[\r\n]+', texto)]
    linhas = [ln for ln in linhas if ln]

    re_dest = re.compile(r'DESTINAT[ÁA]RIO\s*:', re.IGNORECASE)
    re_end = re.compile(r'ENDERE[ÇC]O\s*:\s*(.*)', re.IGNORECASE)
    re_cep_fim = re.compile(r'CEP\s*:?\s*\d{5}-?\d{3}\b', re.IGNORECASE)
    re_proxima_secao = re.compile(
        r'^(?:INTIMA[ÇC][ÃA]O|NOTIFICA[ÇC][ÃA]O|CITA[ÇC][ÃA]O|DESTINAT[ÁA]RIO\s*:|'
        r'FICA\s+V\.?\s*SA\.?|PELO\s+PRESENTE|N[ÃA]O\s+APAGAR|PODER\s+JUDICI[ÁA]RIO|'
        r'AUTOR\s*:|R[ÉE]U\s*:|PROCESSO\b|DATA\b|ASSUNTO\b)',
        re.IGNORECASE,
    )

    def _coletar_a_partir(idx_end: int, resto_inicial: str) -> str:
        partes = [resto_inicial.strip()] if resto_inicial.strip() else []
        j = idx_end + 1
        while j < len(linhas) and len(partes) < 4:
            acumulado = ' '.join(partes)
            if acumulado and re_cep_fim.search(acumulado):
                break
            prox = linhas[j]
            if re_proxima_secao.match(prox):
                break
            partes.append(prox)
            j += 1
        val = ' '.join(partes)
        val = re.split(
            r'\s+(?:INTIMA[ÇC][ÃA]O|NOTIFICA[ÇC][ÃA]O|CITA[ÇC][ÃA]O)\b',
            val,
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0]
        return re.sub(r'\s+', ' ', val).strip(' ;.-')

    for idx, ln in enumerate(linhas):
        if re_dest.search(ln):
            for offset in range(1, 4):
                pos = idx + offset
                if pos >= len(linhas):
                    break
                m = re_end.search(linhas[pos])
                if m:
                    return _coletar_a_partir(pos, m.group(1))

    for idx, ln in enumerate(linhas):
        m = re_end.search(ln)
        if m:
            return _coletar_a_partir(idx, m.group(1))

    return ''


def gerar_html_carta_para_juntada(dados):
    dados_ordenados = _ordenar_dados_ecarta(dados)
    blocos_html = []
    for _, item in enumerate(dados_ordenados, 1):
        html_bloco = (
            '<p class="corpo" style="font-size: 12pt; line-height: normal; '
            'margin-left: 0px !important; text-align: justify !important; '
            'text-indent: 4.5cm;">'
        )
        html_bloco += '&nbsp; &nbsp; '
        id_pje = item.get('ID_PJE', '')
        id_pje_link = item.get('ID_PJE_LINK', '')
        if id_pje:
            if id_pje_link:
                html_bloco += f'ID: <a href="{id_pje_link}" target="_blank">{id_pje}</a><br>'
            else:
                html_bloco += f'ID: {id_pje}<br>'

        destinatario = item.get('DESTINATARIO', '')
        if destinatario:
            html_bloco += f'DESTINATÁRIO: {destinatario}<br>'

        data_envio = item.get('DATA_ENVIO', '')
        if data_envio:
            html_bloco += f'DATA DO ENVIO: {data_envio}<br>'

        status = item.get('STATUS', '')
        falso_positivo = bool(item.get('FALSO_POSITIVO'))
        is_devolvido = _eh_item_ecarta_negativo(item)

        data_entrega = item.get('DATA_ENTREGA', '')
        if not is_devolvido and data_entrega:
            html_bloco += f'DATA DE ENTREGA: {data_entrega}<br>'

        if status:
            html_bloco += f'RESULTADO: {status}'
            if falso_positivo:
                html_bloco += ' ⚠️ FALSO POSITIVO CORRIGIDO (era "Entregue", mas houve devolução)'
            html_bloco += '<br>'

        evidencia = item.get('EVIDENCIA', '')
        if evidencia:
            html_bloco += f'└ Evidência: {evidencia}<br>'

        rastreamento = item.get('RASTREAMENTO', '')
        if rastreamento:
            if rastreamento.startswith('http'):
                rastreamento_limpo = rastreamento.strip()
                codigo_match = re.search(r'codigo=([A-Z0-9]+)', rastreamento_limpo)
                codigo_display = codigo_match.group(1) if codigo_match else rastreamento_limpo
                html_bloco += f'OBJETO: <a target="_blank" rel="noopener noreferrer" href="{rastreamento_limpo}">{codigo_display}</a><br>'
            else:
                html_bloco += f'OBJETO: {rastreamento}<br>'

        endereco_usado = item.get('ENDERECO_USADO', '')
        if not is_devolvido and endereco_usado:
            html_bloco += f'Endereço usado: {endereco_usado}<br>'

        html_bloco += '</p>'
        blocos_html.append(html_bloco)
    return '\n'.join(blocos_html)


def formatar_dados_ecarta(dados_mais_recentes, intimacoes_info, log=True):
    if not dados_mais_recentes:
        return "", "", ""
    dados_ordenados = _ordenar_dados_ecarta(dados_mais_recentes)
    prazo_texto = ""
    data_base_prazo = None
    datas_entrega_validas = []
    for item in dados_ordenados:
        data_entrega = _parse_data_ecarta(item.get('DATA_ENTREGA', ''))
        if data_entrega:
            datas_entrega_validas.append(data_entrega)
    if datas_entrega_validas:
        data_base_prazo = max(datas_entrega_validas)
    else:
        for item in dados_ordenados:
            data_base_prazo = _parse_data_ecarta(item.get('DATA_ENVIO', ''))
            if data_base_prazo:
                break
    if data_base_prazo:
        tem_devolvido = any(
            _eh_item_ecarta_negativo(item)
            for item in dados_ordenados
        )
        if tem_devolvido and not datas_entrega_validas:
            prazo_texto = ""
        else:
            tem_alguma_desconsideracao = any(info.get('tem_desconsideracao') for info in intimacoes_info)
            if tem_alguma_desconsideracao:
                prazo_principal = _somar_dias_uteis(data_base_prazo, 15)
                prazo_secundario = _somar_dias_uteis(data_base_prazo, 8)
                if prazo_principal and prazo_secundario:
                    prazo_texto = f"Prazo: 15 dias ({prazo_principal.strftime('%d/%m/%Y')})"
            else:
                prazo_principal = _somar_dias_uteis(data_base_prazo, 8)
                prazo_secundario = _somar_dias_uteis(data_base_prazo, 15)
                if prazo_principal and prazo_secundario:
                    prazo_texto = f"Prazo: 8 dias ({prazo_principal.strftime('%d/%m/%Y')})"
            if not prazo_texto:
                prazo_8 = _somar_dias_uteis(data_base_prazo, 8)
                prazo_15 = _somar_dias_uteis(data_base_prazo, 15)
                if prazo_8 and prazo_15:
                    prazo_texto = f"Prazos: 15 ({prazo_15.strftime('%d/%m/%Y')}) - 08 ({prazo_8.strftime('%d/%m/%Y')})"

    html_para_juntada = gerar_html_carta_para_juntada(dados_ordenados)
    if prazo_texto:
        html_prazo = (
            '<p class="corpo" style="font-size: 12pt; line-height: normal; '
            'margin-left: 0px !important; text-align: justify !important; '
            'text-indent: 4.5cm;">&nbsp; &nbsp; '
            f'{prazo_texto}</p>'
        )
        html_para_juntada = f"{html_para_juntada}\n{html_prazo}" if html_para_juntada else html_prazo

    blocos_formatados = []
    for i, item in enumerate(dados_ordenados, 1):
        bloco = []
        bloco.append(f"    Id Pje: {item.get('ID_PJE', '')}")
        rastreamento = item.get('RASTREAMENTO', '')
        if rastreamento:
            if rastreamento.startswith('http'):
                rastreamento_limpo = rastreamento.strip()
                bloco.append(f'    Rastreamento: {rastreamento_limpo}')
            else:
                bloco.append(f"    Rastreamento: {rastreamento}")
        else:
            bloco.append("    Rastreamento: Indisponivel")
        bloco.append(f"    Destinatario: {item.get('DESTINATARIO', '')}")
        bloco.append(f"    Data do envio: {item.get('DATA_ENVIO', '') if item.get('DATA_ENVIO') else 'Indisponivel'}")

        status = item.get('STATUS', '')
        falso_positivo = bool(item.get('FALSO_POSITIVO'))
        is_devolvido = _eh_item_ecarta_negativo(item)

        if not is_devolvido and item.get('DATA_ENTREGA'):
            bloco.append(f"    Data da entrega: {item.get('DATA_ENTREGA')}")

        status_mostrar = status
        if falso_positivo:
            status_mostrar += " ⚠️ FALSO POSITIVO CORRIGIDO"
        bloco.append(f"    Status: {status_mostrar}")
        if item.get('EVIDENCIA'):
            bloco.append(f"    └ Evidência: {item.get('EVIDENCIA')}")

        if not is_devolvido:
            data_entrega = _parse_data_ecarta(item.get('DATA_ENTREGA', ''))
            if data_entrega:
                prazo_8 = _somar_dias_uteis(data_entrega, 8)
                prazo_15 = _somar_dias_uteis(data_entrega, 15)
                if prazo_8 and prazo_15:
                    bloco.append(f"    Prazo: 08 dias={prazo_8.strftime('%d/%m/%Y')} / 15 dias={prazo_15.strftime('%d/%m/%Y')}")

        endereco_usado = item.get('ENDERECO_USADO', '')
        if not is_devolvido and endereco_usado:
            bloco.append(f"    Endereço usado: {endereco_usado}")

        bloco_texto = '\n'.join(bloco)
        if i < len(dados_ordenados):
            bloco_texto += '\n' + '-' * 50
        blocos_formatados.append(bloco_texto)

    conteudo_final = '\n\n'.join(blocos_formatados)
    if prazo_texto:
        conteudo_final = (conteudo_final + '\n\n' if conteudo_final else '') + prazo_texto
    return conteudo_final, html_para_juntada, prazo_texto


_RE_PRAZO_15 = re.compile(r'15\s*(?:dias?\s*)?\((\d{2}/\d{2}/\d{4})\)', re.IGNORECASE)
_RE_PRAZO_8 = re.compile(r'0?8\s*(?:dias?\s*)?\((\d{2}/\d{2}/\d{4})\)', re.IGNORECASE)


def _contar_dias_uteis_ate(data_base, data_alvo):
    """Dias uteis (mesmo calendario de _somar_dias_uteis) de data_base ate data_alvo."""
    if not data_base or not data_alvo or data_alvo <= data_base:
        return None
    dias_calendario, intervalo = _carregar_calendario_dias_uteis()
    data_atual = data_base
    acumulado = 0
    seguranca = 0
    while data_atual < data_alvo and seguranca < 1000:
        data_atual += timedelta(days=1)
        seguranca += 1
        dentro_intervalo = intervalo and intervalo[0] <= data_atual <= intervalo[1]
        if dias_calendario and dentro_intervalo:
            if data_atual in dias_calendario:
                acumulado += 1
        else:
            if data_atual.weekday() < 5:
                acumulado += 1
    if data_atual != data_alvo:
        return None
    return acumulado


def criar_gigs_prazo_certidao(driver, prazo_texto, obs_15='xs pzi', obs_8=None, log=True):
    """Complemento do fluxo carta: cria GIGS de prazo alinhado a data certificada."""
    if not prazo_texto:
        if log:
            logger.info('[CARTA][GIGS] Sem prazo na certidao — nenhum GIGS de prazo.')
        return False

    m15 = _RE_PRAZO_15.search(prazo_texto)
    m8 = _RE_PRAZO_8.search(prazo_texto)
    if not m15 and not m8:
        if log:
            logger.info('[CARTA][GIGS] prazo_texto sem data reconhecivel: %r', prazo_texto[:80])
        return False

    hoje = datetime.now().date()
    alvos = []
    if m15 and obs_15:
        alvos.append((15, obs_15, _parse_data_ecarta(m15.group(1))))
    if m8 and obs_8:
        alvos.append((8, obs_8, _parse_data_ecarta(m8.group(1))))

    criados = 0
    for dias_certidao, observacao, data_certificada in alvos:
        if not data_certificada:
            if log:
                logger.warning('[CARTA][GIGS] Data do prazo de %s dias invalida.', dias_certidao)
            continue
        if data_certificada <= hoje:
            if log:
                logger.info(
                    '[CARTA][GIGS] Prazo de %s dias (%s) vencido ou hoje — GIGS nao criado.',
                    dias_certidao, data_certificada.strftime('%d/%m/%Y'),
                )
            continue
        dias = _contar_dias_uteis_ate(hoje, data_certificada)
        if dias is None:
            if log:
                logger.warning(
                    '[CARTA][GIGS] Nao consegui contar dias uteis ate %s — GIGS nao criado.',
                    data_certificada.strftime('%d/%m/%Y'),
                )
            continue
        try:
            if criar_gigs(driver, dias, '', observacao, log=log):
                criados += 1
                if log:
                    logger.info(
                        '[CARTA][GIGS] GIGS criado: %r com %s dias uteis — hoje + %s DU == %s '
                        '(data certificada).',
                        observacao, dias, dias, data_certificada.strftime('%d/%m/%Y'),
                    )
            elif log:
                logger.error('[CARTA][GIGS] criar_gigs falhou para %r.', observacao)
        except Exception as e:
            if log:
                logger.error('[CARTA][GIGS] Erro ao criar GIGS: %s', e)

    return criados > 0


def _coletar_destinatarios_negativos(dados_mais_recentes):
    """Retorna lista ordenada (ordem de aparição) dos destinatários com APENAS resultados negativos."""
    if not dados_mais_recentes:
        return []
    grupos = {}
    nomes_originais = {}
    for item in dados_mais_recentes:
        nome_bruto = (item.get('DESTINATARIO') or '').strip()
        chave = nome_bruto.upper()
        if not chave:
            continue
        nomes_originais.setdefault(chave, nome_bruto)
        devolvido = _eh_item_ecarta_negativo(item)
        grupos.setdefault(chave, []).append(devolvido)
    return [
        nomes_originais[chave]
        for chave, todos in grupos.items()
        if todos and all(todos)
    ]


def _tem_resultado_negativo_por_destinatario(dados_mais_recentes):
    """True se pelo menos um destinatario tem APENAS resultados devolvidos."""
    return bool(_coletar_destinatarios_negativos(dados_mais_recentes))


def _formatar_lista_partes_edital(nomes) -> str:
    """Formata nomes das partes com endereço negativo ('A', 'A e B', 'A, B e C')."""
    limpos = [str(n).strip() for n in (nomes or []) if str(n).strip()]
    if not limpos:
        return ''
    if len(limpos) == 1:
        return limpos[0]
    if len(limpos) == 2:
        return f'{limpos[0]} e {limpos[1]}'
    return f"{', '.join(limpos[:-1])} e {limpos[-1]}"


def _criar_inseridor_partes_negativas_edital(destinatarios_negativos):
    """Cria callback `inserir_conteudo` (API-first + fallback DOM) para inserir os nomes
    das partes com endereço negativo logo após 'supra, comunique-se por Edital'."""
    import html as _html

    ancora = 'supra, comunique-se por Edital'
    nomes_fmt = _formatar_lista_partes_edital(destinatarios_negativos)
    if not nomes_fmt:
        return None

    substituicao_html = f'{ancora} ({_html.escape(nomes_fmt)})'

    def _inserir_dom(driver):
        try:
            from Fix.utils_editor import substituir_marcador_por_conteudo
            return bool(substituir_marcador_por_conteudo(driver, substituicao_html, marcador=ancora))
        except Exception as exc:
            logger.warning('[CARTA][EDITAL] Fallback DOM ao inserir partes negativas falhou: %s', exc)
            return False

    def _obter_substituicoes_api(_driver=None):
        return {ancora: substituicao_html}

    _inserir_dom.obter_substituicoes_api = _obter_substituicoes_api
    return _inserir_dom


def executar_edital_idpj_negativo(driver, dados_mais_recentes, intimacoes_info, log=True):
    """Complemento do fluxo carta: intimação de desconsideração (IDPJ, prazo de"""
    tem_desconsideracao = any(
        info.get('tem_desconsideracao') for info in (intimacoes_info or [])
    )
    if not tem_desconsideracao:
        if log:
            logger.info(
                '[CARTA][EDITAL] Sem intimacao de desconsideracao (IDPJ/15 dias) '
                '— fluxo edital nao se aplica.'
            )
        return False

    destinatarios_negativos = _coletar_destinatarios_negativos(dados_mais_recentes)
    if not destinatarios_negativos:
        if log:
            logger.info(
                '[CARTA][EDITAL] Nenhum destinatario com resultado apenas devolvido '
                '— fluxo edital nao se aplica.'
            )
        return False

    if log:
        logger.info(
            '[CARTA][EDITAL] IDPJ + resultado negativo (%s) — criando GIGS "xs pec idpj"...',
            ', '.join(destinatarios_negativos),
        )

    try:
        ok_gigs = criar_gigs(driver, 1, '', 'xs pec idpj', log=log)
        if log:
            if ok_gigs:
                logger.info('[CARTA][EDITAL] GIGS "xs pec idpj" criado (1 dia).')
            else:
                logger.error('[CARTA][EDITAL] criar_gigs "xs pec idpj" falhou.')
    except Exception as e:
        ok_gigs = False
        if log:
            logger.error('[CARTA][EDITAL] Erro ao criar GIGS "xs pec idpj": %s', e)

    try:
        from atos import ato_edidpj
        inserir_partes = _criar_inseridor_partes_negativas_edital(destinatarios_negativos)
        ok_edital = bool(ato_edidpj(driver, debug=log, inserir_conteudo=inserir_partes))
        if log:
            if ok_edital:
                logger.info('[CARTA][EDITAL] ato_edidpj (edital IDPJ) executado com sucesso.')
            else:
                logger.error('[CARTA][EDITAL] ato_edidpj retornou falha.')
        return ok_edital
    except Exception as e:
        if log:
            logger.error('[CARTA][EDITAL] Erro ao executar ato_edidpj: %s', e)
        return False


def _aguardar_carregamento(driver) -> None:
    try:
        from Fix.core import aguardar_renderizacao_nativa
        aguardar_renderizacao_nativa(driver, timeout=10)
    except Exception:
        espera.ate_js(driver, "document.readyState === 'complete'", teto=10)


def _eh_regra_aquecimento_assinatura(padrao: Any, bucket: str) -> bool:
    """True se a regra for pec_sigilo (xs_sigilo) ou pec_exeq (exequente pessoal)."""
    if bucket == 'xs_sigilo':
        return True
    return 'exequente' in getattr(padrao, 'pattern', '')


class PECOrquestrador:
    def __init__(self, driver):
        self.driver = driver
        self.api = PECAPIClient()

    def executar(self, dry_run: bool = False, filtro_d1: bool = True,
                 data_minima: Optional[str] = None,
                 apenas_aquecimento_assinatura: bool = False) -> Dict[str, Any]:
        atividades = self.api.fetch_atividades_vencidas(self.driver)
        if atividades is None:
            logger.error('[PEC] Falha ao buscar atividades (API) — reportando falha para retry.')
            if apenas_aquecimento_assinatura:
                return {'total': 0, 'sucesso': 0, 'erro': 1, 'pulado': True}
            return {'total': 0, 'sucesso': 0, 'erro': 1}

        if data_minima:
            antes = len(atividades)
            atividades = [a for a in atividades if (a.data_prazo or '')[:10] >= data_minima]
            logger.info(f'[PEC] data_minima ({data_minima}): {antes} -> {len(atividades)}')
        elif filtro_d1:
            data_d1 = _dia_util_anterior(date.today()).isoformat()
            antes = len(atividades)
            atividades = [a for a in atividades if (a.data_prazo or '')[:10] >= data_d1]
            logger.info(f'[PEC] D-1 ({data_d1}): {antes} -> {len(atividades)}')
        else:
            logger.info(f'[PEC] Filtro D-1 OFF — processando todas: {len(atividades)}')

        if not atividades:
            if apenas_aquecimento_assinatura:
                logger.info('[PEC][ASSINATURA] Nenhuma atividade PEC na fila — pulando aquecimento')
                return {'total': 0, 'sucesso': 0, 'erro': 0, 'pulado': True}
            return {'total': 0, 'sucesso': 0, 'erro': 0}

        buckets: Dict[str, list] = {b: [] for b in BUCKET_ORDEM}
        padrao_de: Dict[object, Any] = {}
        for atv in atividades:
            match = determinar_regra(atv.observacao or '')
            if match:
                padrao, bucket, acao = match
                buckets[bucket].append((atv, acao))
                padrao_de[atv] = padrao

        # Ordem DENTRO de cada bucket: observações iguais em SEQUÊNCIA (agrupadas),
        # com "exequente pessoal" (pec_exeq) na frente e o resto na ordem original da
        # antes pela BUCKET_ORDEM. sort é estável: empate preserva a ordem de chegada.
        for itens_bucket in buckets.values():
            itens_bucket.sort(key=lambda it: (
                0 if 'exequente' in getattr(padrao_de.get(it[0]), 'pattern', '') else 1,
                normalizar_texto(it[0].observacao or ''),
            ))

        if dry_run:
            self._log_dry_run(buckets)
            return {'total': len(atividades), 'sucesso': 0, 'erro': 0}

        progresso = carregar_progresso_pec()
        if apenas_aquecimento_assinatura:
            candidatos = [
                (atv, acao)
                for bucket in BUCKET_ORDEM
                for atv, acao in buckets[bucket]
                if _eh_regra_aquecimento_assinatura(padrao_de.get(atv), bucket)
                and not tarefa_ja_executada_pec(atv, progresso)
            ]
            if not candidatos:
                logger.info('[PEC][ASSINATURA] Nenhum processo pec_sigilo/pec_exeq pendente — pulando aquecimento')
                return {'total': 0, 'sucesso': 0, 'erro': 0, 'pulado': True}
            items = candidatos[:1]
            logger.info(
                '[PEC][ASSINATURA] Executando 1 processo para confirmação de assinatura: %s (%s)',
                items[0][0].numero_processo,
                items[0][0].observacao,
            )
        else:
            items = [(atv, acao) for bucket in BUCKET_ORDEM for atv, acao in buckets[bucket]]
        critical_exc = [None]

        from Fix.motor_fluxo import FluxoSpec, executar_fluxo_lote

        def _executar_pec(drv, item):
            atv, acao = item
            if acao is None:
                return resultado_falha("Acao None", observacao=atv.observacao)
            acoes = acao if isinstance(acao, tuple) else (acao,)
            ultimo_retorno = True
            for fn in acoes:
                retorno = fn(drv, atv)
                if isinstance(retorno, dict) and retorno.get('status') == 'pendente_conferencia':
                    return resultado_falha(
                        'SISBAJUD: protocolo não confirmado; conferir minutas antes de repetir',
                        sisb_pendente_conferencia=True,
                        minutas={chave: retorno.get(chave) for chave in ('minuta_1', 'minuta_2')},
                        protocolos=retorno.get('protocolos') or {},
                    )
                if retorno is None or retorno is False or (isinstance(retorno, tuple) and not all(retorno)):
                    nome_acao = getattr(fn, '__name__', repr(fn))
                    return resultado_falha(f"Acao {nome_acao} retornou {retorno!r}", observacao=atv.observacao)
                if retorno is not True:
                    ultimo_retorno = retorno
            return resultado_ok(retorno=ultimo_retorno)

        def _persistir_pec(item, result):
            atv, _ = item
            dados = result.get('dados') or {}
            if dados.get('critical') and critical_exc[0] is None:
                causa = dados.get('_exception') or RuntimeError(result.get('erro', ''))
                critical_exc[0] = RuntimeError(f'RESTART_PEC: {causa}')
            # Em queda crítica de sessão/driver (acesso-negado / browser fechado), não marcar
            # a tarefa como erro definitivo para permitir retomada imediata a partir dela.
            if dados.get('critical'):
                return
            if dados.get('sisb_pendente_conferencia'):
                pendentes = progresso.setdefault('tarefas_sisb_pendentes', {})
                pendentes[_chave_sisb_pendente_pec(atv)] = {
                    'minutas': dados.get('minutas') or {},
                    'protocolos': dados.get('protocolos') or {},
                    'motivo': result.get('erro'),
                    'registrado_em': datetime.now().isoformat(),
                }
                logger.error('[PEC][SISBAJUD] Bloqueado para conferência manual: %s; não repetir automaticamente',
                             atv.numero_processo)
            status = 'SUCESSO' if result.get('ok') else 'ERRO'
            marcar_tarefa_executada_pec(atv, progresso, status=status, detalhes=result.get('erro'))

        def _should_skip_pec(item):
            atv, _ = item
            if tarefa_sisb_pendente_conferencia_pec(atv, progresso):
                logger.warning('[PEC][SISBAJUD] Skip por conferência manual pendente: %s (%s)',
                               atv.numero_processo, atv.observacao)
                return True
            if tarefa_ja_executada_pec(atv, progresso):
                logger.info('[PEC] Skip já executado: %s (%s)', atv.numero_processo, atv.observacao)
                return True
            return False

        spec = FluxoSpec(
            nome='pec',
            tag_log='[PEC]',
            executar=_executar_pec,
            obter_url=lambda it: (
                url_processo_detalhe(it[0].id_processo)
                if it[0].id_processo
                else _montar_url_processo(it[0].numero_processo or '')
            ),
            obter_chave=lambda it: it[0].numero_processo or str(it[0].id_processo or ''),
            should_skip=_should_skip_pec,
            persist_result=_persistir_pec,
            seletor_pronto=None,
            usar_garantir_carregamento=False,
            validar_conexao=True,
            validar_url_invalida=verificar_acesso_negado_pec,
            fechar_abas_ao_final=True,
            erros_criticos_extras=('RESTART_PEC', 'acesso negado', 'acesso-negado', 'acesso_negado_sessao'),
        )
        if apenas_aquecimento_assinatura:
            setattr(self.driver, '_pec_modo_aquecimento', True)
        try:
            res = executar_fluxo_lote(self.driver, items, spec)
        finally:
            if apenas_aquecimento_assinatura:
                setattr(self.driver, '_pec_modo_aquecimento', False)
        if apenas_aquecimento_assinatura and res.get('processados', 0) > 0:
            setattr(self.driver, '_pec_assinatura_aquecida', True)
        if critical_exc[0]:
            raise critical_exc[0]

        stats: Dict[str, Any] = {
            'total': len(items) if apenas_aquecimento_assinatura else len(atividades),
            'sucesso': res['processados'],
            'erro': res['erro'],
        }
        if apenas_aquecimento_assinatura:
            stats['pulado'] = False
            stats['processo'] = items[0][0].numero_processo
        logger.info('[RESUMO] Total: %d | Sucesso: %d | Erro: %d', stats['total'], stats['sucesso'], stats['erro'])
        return stats

    def _log_dry_run(self, buckets: Dict[str, list]):
        logger.info("[DRY RUN] Distribuicao prevista — ORDEM DE EXECUCAO:")
        for nome in BUCKET_ORDEM:
            items = buckets.get(nome) or []
            if not items:
                continue
            logger.info(f"  {nome}: {len(items)}")
            for i, (atv, acao) in enumerate(items, 1):
                acao_nome = getattr(acao, '__name__', repr(acao))
                logger.info(f"    {i:>2}. {atv.numero_processo}: {atv.observacao[:50]} -> {acao_nome}")


def executar_fluxo_novo_simplificado(
    driver,
    filtro_d1: bool = False,
    data_minima: Optional[str] = '2026-11-15',
) -> dict:
    try:
        orq = PECOrquestrador(driver)
        stats = orq.executar(dry_run=False, filtro_d1=filtro_d1, data_minima=data_minima)
        stats['sucesso'] = stats['erro'] == 0
        return stats
    except Exception as e:
        if 'RESTART_PEC' in str(e):
            raise
        logger.error(f'[FLUXO] Erro fatal: {e}')
        return {'total': 0, 'sucesso': False, 'erro': 1}


def executar_aquecimento_assinatura_pec(
    driver,
    filtro_d1: bool = True,
    data_minima: Optional[str] = None,
) -> dict:
    """Executa 1 processo PEC (pec_sigilo ou pec_exeq) para confirmar assinatura na sessão."""
    try:
        orq = PECOrquestrador(driver)
        stats = orq.executar(
            dry_run=False,
            filtro_d1=filtro_d1,
            data_minima=data_minima,
            apenas_aquecimento_assinatura=True,
        )
        stats['sucesso_count'] = stats.get('sucesso', 0)
        stats['sucesso'] = stats.get('erro', 0) == 0
        return stats
    except Exception as e:
        if 'RESTART_PEC' in str(e):
            raise
        logger.error('[PEC][ASSINATURA] Erro fatal: %s', e)
        return {'total': 0, 'sucesso': False, 'erro': 1, 'pulado': False}
