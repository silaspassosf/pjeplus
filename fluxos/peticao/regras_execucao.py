"""Peticao/regras_execucao.py — Registry de regras + wrappers de atos (consolidado)."""

import re
import json
from pathlib import Path
from typing import Optional, Any, Callable

from core.rule_registry import RuleRegistry
from fluxos.prazo.p2b_core import normalizar_texto
from fluxos.peticao.core.extracao import criar_gigs


from fluxos.peticao.suporte_pet import get_module_logger

logger = get_module_logger(__name__)


try:
    from fluxos.peticao.helpers import checar_habilitacao, agravo_peticao, def_quesitos, contesta_calc
except ImportError:
    checar_habilitacao = agravo_peticao = def_quesitos = contesta_calc = None


try:
    from atos.judicial_fluxo import make_ato_wrapper
    from atos.judicial_helpers import ato_idpjgeral
except ImportError:
    ato_idpjgeral = None

    def make_ato_wrapper(**kwargs):
        def wrapper(driver):
            logger.warning("[ATO_WRAPPER] Funcao make_ato_wrapper nao disponivel. params=%s", kwargs)
            return False
        return wrapper


try:
    from atos.wrappers_ato import (
        ato_instc,
        ato_inste,
        ato_gen,
        ato_laudo,
        ato_esc,
        ato_escliq,
        ato_datalocal,
        ato_ceju,
        ato_respcalc,
        ato_contestar_calc,
        ato_revel,
        ato_concor,
        ato_prevjud,
        ato_naocoaf,
        ato_naosimba,
        ato_teim,
        ato_adesivo,
        ato_agpetidpj,
        ato_agpet,
        ato_agpinter,
        ato_assistente,
        ato_ccs,
        ato_censec,
        ato_serp,
        ato_conv,
        ato_cienc_pesq,
        ato_cienc_rte,
        ato_cienc_parte,
        ato_cienc_rda,
        ato_ro_rda,
        ato_ro_rte,
        ato_ro_rte_jg,
        ato_ro_ambas,
        ato_escl_nada,
        ato_dilacao,
        ato_dilacao_pgto,
        ato_sniper,
        ato_escl_encerra,
        ato_encerra,
        ato_penh_veic,
        ato_justif_aus,
        ato_exig_aud,
        ato_aceita_calc,
        ato_emb_exec,
        ato_infojud,
        ato_cont_idpj,
        ato_per_cont,
        ato_exclui_doc,
        ato_jucesp_idpj,
        ato_jucesp,
        ato_ag_oficio30,
        ato_prazo_meios,
        ato_penh_rosto,
        ato_180,
        ato_desistencia,
        ato_aditamento,
        ato_inicialsub,
        ato_impug_nada,
        ato_cartao,
        ato_exames_perito,
        ato_idpj_defere,
        ato_acordo_descump,
        ato_indef_aud_virtual,
        ato_ratificar_acordo,
        ato_exti_acordo,
        ato_extiacordo,
        ato_menos1ano,
        ato_ja_realizados,
        ato_renajud,
        ato_idpjsusp,
        ato_xp836,
        ato_xptest,
        ato_xpperurg,
        ato_xpcrte,
        ato_xpcrda,
        ato_xpredj,
        ato_xpcju,
        ato_xp2dc,
        ato_xpnprazo,
        ato_xp765,
        ato_xp112,
        ato_xpdil,
        ato_xpcobf,
        ato_xpratac,
        ato_xpdocrda,
        ato_xpmant,
        ato_xpsisin,
        ato_xp185,
        ato_xpatr5,
        ato_xptema75,
        ato_xpsusp,
        ato_pgarantia,
        ato_xpargos,
        ato_xpacopad,
        ato_de_hte,
        ato_xpacopar,
        ato_xphte,
        ato_xp434,
        ato_xprosto,
        ato_xpserp,
        ato_xprena,
    )
    ato_contestar = ato_contestar_calc
except ImportError:
    ato_instc = ato_inste = ato_gen = ato_laudo = ato_esc = ato_escliq = None
    ato_datalocal = ato_ceju = ato_respcalc = ato_contestar_calc = ato_contestar = None
    ato_revel = ato_concor = ato_prevjud = ato_naocoaf = ato_naosimba = ato_teim = None
    ato_adesivo = ato_agpetidpj = ato_agpet = ato_agpinter = ato_assistente = None
    ato_ccs = ato_censec = ato_serp = ato_conv = None
    ato_cienc_pesq = ato_cienc_rte = ato_cienc_parte = ato_cienc_rda = None
    ato_ro_rda = ato_ro_rte = ato_ro_rte_jg = ato_ro_ambas = None
    ato_escl_nada = ato_dilacao = ato_dilacao_pgto = ato_sniper = None
    ato_escl_encerra = ato_encerra = ato_penh_veic = ato_justif_aus = ato_exig_aud = None
    ato_aceita_calc = ato_emb_exec = ato_infojud = ato_cont_idpj = None
    ato_per_cont = ato_exclui_doc = ato_jucesp_idpj = ato_jucesp = ato_ag_oficio30 = None
    ato_prazo_meios = ato_penh_rosto = ato_180 = ato_desistencia = ato_aditamento = ato_inicialsub = None
    ato_impug_nada = ato_cartao = ato_exames_perito = ato_idpj_defere = None
    ato_acordo_descump = ato_indef_aud_virtual = ato_ratificar_acordo = None
    ato_exti_acordo = ato_extiacordo = ato_menos1ano = ato_ja_realizados = ato_renajud = ato_idpjsusp = None
    ato_xp836 = ato_xptest = ato_xpperurg = ato_xpcrte = ato_xpcrda = None
    ato_xpredj = ato_xpcju = ato_xp2dc = ato_xpnprazo = ato_xp765 = None
    ato_xp112 = ato_xpdil = ato_xpcobf = ato_xpratac = ato_xpdocrda = None
    ato_xpmant = ato_xpsisin = ato_xp185 = ato_xpatr5 = ato_xptema75 = None
    ato_xpsusp = ato_pgarantia = ato_xpargos = ato_xpacopad = ato_de_hte = ato_xpacopar = ato_xphte = None
    ato_xp434 = ato_xprosto = ato_xpserp = ato_xprena = None


ato_homacordo = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='homaco',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Homologacao de Acordo'
)

ato_uber = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='uberoficio',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Oficio Uber'
)


def _w(fn):
    """Adapta ato (driver) -> (driver, item) esperado pelo orquestrador."""
    if fn is None:
        return None
    def _exec(driver, _):
        return fn(driver)
    _exec.__wrapped__ = fn
    return _exec


def _gigs(dias, resp, obs, dias_corridos=None):
    """Factory: callable (driver, item) que chama criar_gigs(driver, dias, resp, obs)."""
    if dias_corridos is None:
        dias_corridos = str(dias).strip() == '1'

    def _acao(driver, _):
        return criar_gigs(driver, dias, resp, obs, dias_corridos=bool(dias_corridos))

    _acao.__name__ = 'criar_gigs'
    _acao._gigs_args = (dias, resp, obs)
    return _acao


_TITULOS_PERITO = {'dr', 'dra', 'eng', 'med', 'perito', 'perita', 'prof', 'profa', 'sr', 'sra'}
_PREPOSICOES_NOME = {'da', 'de', 'do', 'das', 'dos', 'e'}
_SITUACOES_PERICIA_ENCERRADAS = {
    'f', 'finalizada', 'finalizado',
    'c', 'cancelada', 'cancelado',
    'r', 'recusada', 'recusado',
    's', 'substituida', 'substituido',
    'e', 'excluida', 'excluido',
}


def _tokens_nome_perito(nome: str) -> list[str]:
    norm = normalizar_texto(nome or '')
    limpo = re.sub(r'[^a-z0-9\s]+', ' ', norm)
    return [
        t for t in limpo.split()
        if len(t) >= 2 and t not in _TITULOS_PERITO and t not in _PREPOSICOES_NOME
    ]


def _nomes_perito_compativeis(nome_a: str, nome_b: str) -> bool:
    ta = _tokens_nome_perito(nome_a)
    tb = _tokens_nome_perito(nome_b)
    if not ta or not tb:
        return False
    if ta == tb:
        return True
    sa, sb = set(ta), set(tb)
    if len(sa & sb) < 2:
        return False
    return sa.issubset(sb) or sb.issubset(sa)


def _extrair_identidade_perito_obj(obj: Any, ids: set[str], nomes: list[str]) -> None:
    if isinstance(obj, list):
        for el in obj:
            _extrair_identidade_perito_obj(el, ids, nomes)
        return
    if not isinstance(obj, dict):
        return

    for k_id in ('idPerito', 'idSignatario', 'idUsuarioInclusao', 'idUsuarioDocumento', 'idUsuario', 'idPessoa'):
        val = obj.get(k_id)
        if val is not None and str(val).strip().isdigit():
            ids.add(str(val).strip())

    for k_nome in (
        'nomePerito', 'nomeSignatario', 'signatario',
        'nomeUsuarioInclusao', 'nomeUsuarioDocumento', 'nomeUsuario',
        'nomePessoa', 'criador', 'nomePeticionante', 'nome',
    ):
        val = obj.get(k_nome)
        if isinstance(val, str) and val.strip():
            nomes.append(val.strip())
        elif isinstance(val, dict):
            _extrair_identidade_perito_obj(val, ids, nomes)

    for k_sub in ('assinatura', 'assinaturas', 'signatarios', 'usuarioCriador', 'usuarioInclusao', 'pessoa'):
        sub = obj.get(k_sub)
        if sub is not None:
            _extrair_identidade_perito_obj(sub, ids, nomes)


def _situacao_pericia_tokens(pericia: dict) -> set[str]:
    tokens: set[str] = set()
    for chave in ('situacao', 'situacaoPericia'):
        val = pericia.get(chave)
        if isinstance(val, str) and val.strip():
            tokens.add(normalizar_texto(val))
        elif isinstance(val, dict):
            for sk in ('codigo', 'sigla', 'descricao', 'nome'):
                sv = val.get(sk)
                if isinstance(sv, str) and sv.strip():
                    tokens.add(normalizar_texto(sv))
    return tokens


def _pericia_ja_finalizada(pericia: dict) -> bool:
    toks = _situacao_pericia_tokens(pericia)
    return bool(toks & {'f', 'finalizada', 'finalizado'})


def _pericia_elegivel_finalizar(pericia: dict) -> bool:
    toks = _situacao_pericia_tokens(pericia)
    if toks & _SITUACOES_PERICIA_ENCERRADAS:
        return False
    perm = pericia.get('permissoesPericia')
    if isinstance(perm, dict):
        if perm.get('finalizar') is False or perm.get('podeFinalizar') is False:
            return False
    return True


def _pericia_corresponde_perito(pericia: dict, ids_perito: set[str], nomes_perito: list[str]) -> bool:
    id_p = pericia.get('idPerito')
    if id_p is not None and str(id_p).strip() in ids_perito:
        return True
    nome_p = str(pericia.get('nomePerito') or '').strip()
    if nome_p:
        for cand in nomes_perito:
            if _nomes_perito_compativeis(nome_p, cand):
                return True
    return False


def finalizar_pericia_peticao(driver, item) -> bool:
    """Finaliza via API a pericia vinculada estritamente ao perito autor da peticao."""
    try:
        from Fix.variaveis import PjeApiClient, session_from_driver
    except Exception as e:
        logger.error('[PERICIA] Falha ao importar PjeApiClient: %s', e)
        return False

    try:
        sess, trt_host = session_from_driver(driver)
        client = PjeApiClient(sess, trt_host)
    except Exception as e:
        logger.error('[PERICIA] Falha ao obter sessao API do driver: %s', e)
        return False

    id_proc = str(getattr(item, 'id_processo', '') or '').strip()
    if not id_proc:
        m_url = re.search(r'/processo/(\d+)\b', str(getattr(driver, 'current_url', '') or ''))
        if m_url:
            id_proc = m_url.group(1)
    if not id_proc and getattr(item, 'numero_processo', ''):
        id_proc = str(client.id_processo_por_numero(item.numero_processo) or '').strip()
    if not id_proc:
        logger.warning('[PERICIA] id_processo ausente — nao e possivel finalizar pericia')
        return False

    pericias = client.pericias(id_proc)
    if not pericias:
        logger.warning('[PERICIA] Nenhuma pericia retornada para processo %s', id_proc)
        return False

    ids_perito: set[str] = set()
    nomes_perito: list[str] = []

    id_usr = str(getattr(item, 'id_usuario', '') or '').strip()
    if id_usr.isdigit():
        ids_perito.add(id_usr)
    nome_usr = str(getattr(item, 'nome_usuario', '') or '').strip()
    if nome_usr:
        nomes_perito.append(nome_usr)

    id_doc = str(getattr(item, 'id_item', '') or '').strip()
    if id_doc:
        try:
            doc_det = client.documento_por_id(id_proc, id_doc, incluirAssinatura=True)
            if doc_det:
                _extrair_identidade_perito_obj(doc_det, ids_perito, nomes_perito)
        except Exception as e:
            logger.debug('[PERICIA] Falha ao consultar documento %s: %s', id_doc, e)

    if not ids_perito and not nomes_perito:
        try:
            tl = client.timeline(id_proc, buscarDocumentos=True, buscarMovimentos=False) or []
            alvo = None
            if id_doc:
                alvo = next(
                    (d for d in tl if str(d.get('id') or d.get('idDocumento') or '') == id_doc),
                    None,
                )
            if alvo is None:
                alvo = next(
                    (
                        d for d in tl
                        if 'apresentacao de laudo pericial' in normalizar_texto(
                            str(d.get('tipo') or d.get('tipoDocumento') or d.get('titulo') or '')
                        )
                    ),
                    None,
                )
            if alvo:
                _extrair_identidade_perito_obj(alvo, ids_perito, nomes_perito)
        except Exception as e:
            logger.debug('[PERICIA] Falha ao consultar timeline do processo %s: %s', id_proc, e)

    if not ids_perito and not nomes_perito:
        logger.warning(
            '[PERICIA] Nao foi possivel identificar o perito da peticao (proc=%s, doc=%s) — abortando para evitar erro',
            id_proc, id_doc or '-',
        )
        return False

    vinculadas = [
        p for p in pericias
        if isinstance(p, dict) and _pericia_corresponde_perito(p, ids_perito, nomes_perito)
    ]
    if not vinculadas:
        disponiveis = [
            f"{p.get('id')}:{p.get('idPerito')}:{p.get('nomePerito')}"
            for p in pericias if isinstance(p, dict)
        ]
        logger.warning(
            '[PERICIA] Nenhuma pericia vinculada ao perito da peticao (ids=%s, nomes=%s) em proc=%s | pericias=%s',
            sorted(ids_perito), nomes_perito, id_proc, disponiveis,
        )
        return False

    elegiveis = [p for p in vinculadas if _pericia_elegivel_finalizar(p)]
    if not elegiveis:
        if any(_pericia_ja_finalizada(p) for p in vinculadas):
            logger.info(
                '[PERICIA] Pericia(s) do perito ja finalizada(s) em proc=%s (ids=%s)',
                id_proc, [p.get('id') for p in vinculadas],
            )
            return True
        logger.warning(
            '[PERICIA] Pericia(s) do perito nao elegiveis para finalizacao em proc=%s (ids=%s)',
            id_proc, [p.get('id') for p in vinculadas],
        )
        return False

    if len(elegiveis) > 1:
        logger.warning(
            '[PERICIA] Ambiguidade: %d pericias abertas para o mesmo perito em proc=%s (ids=%s) — nao finalizada',
            len(elegiveis), id_proc, [p.get('id') for p in elegiveis],
        )
        return False

    alvo_pericia = elegiveis[0]
    id_pericia = alvo_pericia.get('id')
    if not id_pericia:
        logger.warning('[PERICIA] Pericia sem id em proc=%s', id_proc)
        return False

    res = client.finalizar_pericia(id_proc, id_pericia)
    if res.get('ok'):
        logger.info(
            '[PERICIA] Pericia %s finalizada via API (proc=%s, perito=%s)',
            id_pericia, id_proc, alvo_pericia.get('nomePerito') or alvo_pericia.get('idPerito'),
        )
        return True

    logger.error(
        '[PERICIA] Falha HTTP ao finalizar pericia %s em proc=%s: status=%s err=%s',
        id_pericia, id_proc, res.get('status'), res.get('error'),
    )
    return False


finalizar_pericia_peticao.__name__ = 'finalizar_pericia'


class _Dados:
    """Wrapper sobre dadosatuais.json (gravado por extrair_dados_processo antes de cada acao)."""
    def __init__(self):
        self._d: dict = {}
        try:
            p = Path('dadosatuais.json')
            if p.exists():
                self._d = json.loads(p.read_text(encoding='utf-8'))
        except Exception:
            pass

    def fase(self) -> str:
        return normalizar_texto(self._d.get('labelFaseProcessual') or '')

    def reus(self) -> list:
        return self._d.get('reu') or []

    def terceiros(self) -> list:
        return self._d.get('terceiro') or []

    def autores(self) -> list:
        return self._d.get('autor') or []

    def um_reu_com_advogado(self) -> bool:
        reus = self.reus()
        return (
            len(reus) == 1
            and bool(reus[0].get('advogado', {}).get('nome', '').strip())
        )

    def sem_perito_terceiro(self) -> bool:
        return not any(
            'perito' in str(t.get('nome', '')).lower()
            for t in self.terceiros()
        )

    def sem_perito_rogerio(self) -> bool:
        def nome_partes() -> list[str]:
            nomes = []
            for pessoa in self.autores() + self.reus() + self.terceiros():
                nomes.append(str(pessoa.get('nome', '')).lower())
            return nomes
        return not any(
            'rogerio' in nome
            for nome in nome_partes()
        )


def _dados() -> _Dados:
    """Le dadosatuais.json e retorna wrapper com condicoes prontas."""
    return _Dados()


def _cond_impugnacao_liq(item, driver: Any = None) -> bool:
    tipo = normalizar_texto(item.tipo_peticao or '')
    if 'impugnacao' not in tipo or 'liquidacao' not in _nfase(item):
        return False
    if driver is not None:
        try:
            from fluxos.peticao.api.contexto_api import (
                obter_partes_estruturadas,
                resolver_cliente_e_processo,
            )
            client, id_proc = resolver_cliente_e_processo(driver, item)
            partes_info = obter_partes_estruturadas(client, id_proc)
            if partes_info.get('origem') != 'vazio':
                return bool(
                    partes_info.get('um_reu_com_advogado')
                    and partes_info.get('sem_perito_terceiro')
                    and partes_info.get('sem_perito_rogerio')
                )
        except Exception:
            pass
    d = _dados()
    return d.um_reu_com_advogado() and d.sem_perito_terceiro() and d.sem_perito_rogerio()


_RE_IMPUGNACAO_CALC_CONTEXTO = re.compile(
    r'\b(?:'
    r'calculos?(?:\s+de\s+liquidacao|\s+apresentados|\s+homologados)?'
    r'|planilha(?:\s+de\s+calculos)?'
    r'|pje[-\s]?calc'
    r'|art\.?\s*879'
    r'|liquidacao\s+de\s+sentenca'
    r'|impugnacao\s+a[oe]s?\s+calculos'
    r'|contestacao\s+(?:de|aos)\s+calculos'
    r')\b'
)


def _eh_impugnacao_calculos_liq(texto: str, item: Any = None) -> bool:
    """Identifica impugnação de cálculos em Liquidação (polo passivo) pelo tipo/descrição ou conteúdo."""
    if not texto and item is None:
        return False
    tipo = normalizar_texto(getattr(item, 'tipo_peticao', '') or '') if item is not None else ''
    desc = normalizar_texto(getattr(item, 'descricao', '') or '') if item is not None else ''
    if not ('impugnacao' in tipo or 'impugnacao' in desc or 'impugnacao' in (texto or '')):
        return False
    return bool(_RE_IMPUGNACAO_CALC_CONTEXTO.search(texto or '') or _RE_IMPUGNACAO_CALC_CONTEXTO.search(desc))


def executar_impugnacao_calculos_liq(driver: Any, item: Any) -> bool:
    """Em Liquidação, diante de impugnação de cálculos do polo passivo após despacho
    intimando para contestar cálculos:
    - Se TODAS as reclamadas com advogado/PJDP já se manifestaram -> `ato_concor`.
    - Se AINDA FALTA reclamada com advogado/PJDP se manifestar -> apagar (sem ação).
    - Se não houver despacho de contestar cálculos, preserva o fallback de 1 réu c/ adv (sem perito terceiro) -> `ato_concor`.
    """
    from fluxos.peticao.api.contexto_api import (
        avaliar_impugnacao_calculos_reclamadas_api,
        executar_wrapper_ato,
        resolver_cliente_e_processo,
    )

    num_proc = getattr(item, 'numero_processo', '') or ''
    id_doc_str = str(getattr(item, 'id_item', '') or '').strip()
    id_doc_int = int(id_doc_str) if id_doc_str.isdigit() else None
    autor_atual = str(getattr(item, 'nome_usuario', '') or getattr(item, 'parte', '') or '')

    client, id_proc = resolver_cliente_e_processo(driver, item)
    if client and id_proc:
        info = avaliar_impugnacao_calculos_reclamadas_api(
            client,
            id_proc,
            id_doc_atual=id_doc_int,
            autor_atual=autor_atual,
        )
        if info.get('despacho_intimacao_calculos'):
            if info.get('todas_reclamadas_manifestaram'):
                logger.info(
                    '[IMPUG_CALC] %s: todas as reclamadas com adv/PJDP ja se manifestaram (%s/%s) -> ato_concor',
                    num_proc,
                    info.get('reus_manifestados'),
                    info.get('total_reus_habilitados'),
                )
                return executar_wrapper_ato(ato_concor, driver) if ato_concor else False
            logger.info(
                '[IMPUG_CALC] %s: ainda falta reclamada com adv/PJDP se manifestar (%s/%s) -> apagar (sem acao)',
                num_proc,
                info.get('reus_manifestados'),
                info.get('total_reus_habilitados'),
            )
            return True

    if _cond_impugnacao_liq(item, driver=driver) and ato_concor:
        return executar_wrapper_ato(ato_concor, driver)
    return True


executar_impugnacao_calculos_liq.__name__ = 'impugnacao_calculos_liq'


_RE_APRES_CALC_DESC = re.compile(
    r'\b(?:'
    r'apresentacao\s+de\s+(?:calculos?|planilha(?:\s+de\s+calculos?)?)'
    r'|planilha\s+de\s+calculos?'
    r'|calculos?\s+de\s+liquidacao'
    r'|pje[-\s]?calc'
    r'|pjecalc'
    r')\b'
)

_RE_APRES_CALC_TEXTO = re.compile(
    r'(?:'
    r'\b(?:apresenta(?:r|cao|ndo)?|junta(?:r|da|ndo)?|anexa(?:r|ndo)?|encaminha(?:r|ndo)?|colaciona(?:r|ndo)?|segue(?:m)?\s+anex[oa]s?)\b'
    r'.{0,120}'
    r'\b(?:calculos?\s+de\s+liquidacao|planilha\s+de\s+calculos?|calculos?\s+trabalhistas|calculos?\s+liquidatorios|memoria\s+de\s+calculos?|planilha\s+atualizada\s+de\s+calculos?|planilha\s+pje[-\s]?calc|calculos?\s+(?:no\s+)?pje[-\s]?calc)\b'
    r'|'
    r'\b(?:calculos?\s+de\s+liquidacao|planilha\s+de\s+calculos?)\b'
    r'.{0,80}'
    r'\b(?:apresentad[oa]s?|anex[oa]s?|juntad[oa]s?|elaborad[oa]s?\s+(?:por\s+meio\s+do|no)\s+(?:sistema\s+)?pje[-\s]?calc)\b'
    r')',
    re.DOTALL,
)

_RE_APRES_CALC_EXCLUSAO = re.compile(
    r'\b(?:'
    r'impugnacao\s+a[oe]s?\s+calculos?'
    r'|impugnar\s+os?\s+calculos?'
    r'|contestacao\s+(?:de|a[oe]s?)\s+calculos?'
    r'|contestar\s+os?\s+calculos?'
    r'|manifestacao\s+sobre\s+os?\s+calculos?'
    r'|concordancia\s+com\s+os?\s+calculos?'
    r'|concorda(?:r|mos)?\s+com\s+os?\s+calculos?'
    r'|nada\s+a\s+opor\s+a[oe]s?\s+calculos?'
    r'|ausencia\s+de\s+planilha'
    r'|sem\s+planilha\s+de\s+calculos?'
    r'|nao\s+apresentou\s+planilha'
    r'|divergencia\s+nos?\s+calculos?'
    r')\b'
)


def _eh_apresentacao_calculos_contexto(texto: str, item: Any = None) -> bool:
    """Identifica apresentação de cálculos/planilha de liquidação protocolada sob tipo genérico (ex.: Manifestação)."""
    if not texto and item is None:
        return False
    tipo = normalizar_texto(getattr(item, 'tipo_peticao', '') or '') if item is not None else ''
    desc = normalizar_texto(getattr(item, 'descricao', '') or '') if item is not None else ''
    if any(k in tipo or k in desc for k in ('impugnacao', 'contestacao', 'concordancia')):
        return False
    txt = texto or ''
    if _RE_APRES_CALC_EXCLUSAO.search(desc) or _RE_APRES_CALC_EXCLUSAO.search(txt[:2500]):
        return False
    return bool(_RE_APRES_CALC_DESC.search(desc) or _RE_APRES_CALC_TEXTO.search(txt))


def _calculos_ja_homologados(driver: Any, item: Any) -> bool:
    """Espelha guarda v2.5.105 do RoboPJE: bloqueia regras de cálculos quando já houver
    homologação de cálculos nos últimos 4 atos judiciais da timeline."""
    try:
        from fluxos.peticao.api.contexto_api import (
            ato_anterior_homologa_calculos_api,
            resolver_cliente_e_processo,
        )
        client, id_proc = resolver_cliente_e_processo(driver, item)
        if not client or not id_proc:
            return False
        id_doc_str = str(getattr(item, 'id_item', '') or '').strip()
        antes_de = int(id_doc_str) if id_doc_str.isdigit() else None
        return ato_anterior_homologa_calculos_api(client, id_proc, antes_de_id=antes_de, limite_atos=4)
    except Exception as e:
        logger.debug('[PET_CALC] falha ao checar homologacao de calculos: %s', e)
        return False


def executar_calculos_passivo(driver: Any, item: Any) -> bool:
    if _calculos_ja_homologados(driver, item):
        logger.info('[PET_CALC] %s: calculos ja homologados na timeline -> sem acao (ato_concor)', getattr(item, 'numero_processo', '-'))
        return True
    return _w(ato_concor)(driver, item) if ato_concor else False


executar_calculos_passivo.__name__ = 'ato_concor'


def executar_calculos_contesta(driver: Any, item: Any) -> bool:
    if _calculos_ja_homologados(driver, item):
        logger.info('[PET_CALC] %s: calculos ja homologados na timeline -> sem acao (contesta_calc)', getattr(item, 'numero_processo', '-'))
        return True
    if contesta_calc:
        return bool(contesta_calc(item, driver))
    return _w(ato_respcalc)(driver, item) if ato_respcalc else False


executar_calculos_contesta.__name__ = 'contesta_calc'


def executar_calculos_resp(driver: Any, item: Any) -> bool:
    if _calculos_ja_homologados(driver, item):
        logger.info('[PET_CALC] %s: calculos ja homologados na timeline -> sem acao (ato_respcalc)', getattr(item, 'numero_processo', '-'))
        return True
    return _w(ato_respcalc)(driver, item) if ato_respcalc else False


executar_calculos_resp.__name__ = 'ato_respcalc'


def _executar_contesta_calc_ctx(driver: Any, item: Any) -> bool:
    return executar_calculos_contesta(driver, item)


_executar_contesta_calc_ctx.__name__ = 'contesta_calc'


def _executar_acao(driver, item, acao) -> bool:
    if isinstance(acao, tuple):
        for f in acao:
            if f is None:
                return False
            if callable(f) and not f(driver, item):
                return False
        return True
    return acao(driver, item) if callable(acao) else False


_PARTICULAS_PEDIDO_INFOJUD = (
    'indicar meios',
    'indica meios',
    'indicacao de meios',
    'solicita-se a consulta',
    'solicita-se a pesquisa',
    'solicita a consulta',
    'solicita a pesquisa',
    'solicita consulta',
    'solicita pesquisa',
    'realize-se a pesquisa',
    'realize-se a consulta',
    'realize-se pesquisa',
    'realize-se consulta',
    'realize a pesquisa',
    'realize a consulta',
    'requer a pesquisa',
    'requer a consulta',
    'requer pesquisa',
    'requer consulta',
)


def _termo_proximo(texto: str, termo_a: str, termos_b: tuple[str, ...], max_dist: int = 200) -> bool:
    """True se alguma ocorrência de `termo_a` estiver a até `max_dist` chars de algum termo em `termos_b`."""
    idxs_a: list[int] = []
    pos = 0
    while True:
        idx = texto.find(termo_a, pos)
        if idx == -1:
            break
        idxs_a.append(idx)
        pos = idx + len(termo_a)
    if not idxs_a:
        return False
    for tb in termos_b:
        pos_b = 0
        while True:
            ib = texto.find(tb, pos_b)
            if ib == -1:
                break
            fim_b = ib + len(tb)
            for ia in idxs_a:
                fim_a = ia + len(termo_a)
                dist = max(0, ib - fim_a) if ia <= ib else max(0, ia - fim_b)
                if dist <= max_dist:
                    return True
            pos_b = ib + len(tb)
    return False


_MARCADORES_DESPACHO_DESCUMP_ACORDO = (
    'informou descumprimento do acordo',
    'descumprimento do acordo',
    'descumprimento de acordo',
    'pagamento da parcela pendente',
    'intime-se a reclamada para pagamento das',
    'comprovar o pagamento da parcela',
    'comprovar o cumprimento do acordo',
)


def _despacho_anterior_eh_descump_acordo(driver, item) -> bool:
    """Retorna True se o despacho imediatamente anterior a peticao ja for de descumprimento de acordo."""
    from fluxos.peticao.api.contexto_api import (
        doc_id_timeline,
        doc_rotulo_timeline,
        extrair_texto_documento_api,
        listar_atos_judiciais_timeline,
        obter_timeline_documentos,
        resolver_cliente_e_processo,
    )

    client, id_proc = resolver_cliente_e_processo(driver, item)
    if not client or not id_proc:
        return False

    id_pet = str(getattr(item, 'id_item', '') or '').strip()
    id_pet_int = int(id_pet) if id_pet.isdigit() else None

    tl = obter_timeline_documentos(client, id_proc)
    despachos = listar_atos_judiciais_timeline(tl, tipos=('despacho',), antes_de_id=id_pet_int, limite=1)
    if not despachos:
        return False

    _, doc_ant = despachos[0]
    id_ant = doc_id_timeline(doc_ant)
    if any(m in doc_rotulo_timeline(doc_ant) for m in _MARCADORES_DESPACHO_DESCUMP_ACORDO):
        logger.info('[PET_ACORDO] Despacho anterior (doc=%s) identificado por titulo como descumprimento de acordo', id_ant)
        return True

    texto_ant = extrair_texto_documento_api(client, id_proc, id_ant, timeout=20)
    if texto_ant and any(m in normalizar_texto(texto_ant) for m in _MARCADORES_DESPACHO_DESCUMP_ACORDO):
        logger.info('[PET_ACORDO] Despacho anterior (doc=%s) identificado por conteudo como descumprimento de acordo', id_ant)
        return True
    return False


def executar_acordo_descump_ou_iniciar_exec(driver, item) -> bool:
    """Se o despacho anterior ja for de descumprimento de acordo, chama inicar_exec (p2b); senao, ato_acordo_descump."""
    if _despacho_anterior_eh_descump_acordo(driver, item):
        logger.info('[PET_ACORDO] Despacho anterior ja e de descumprimento -> executando inicar_exec (p2b)')
        from fluxos.prazo.p2b_gateway import inicar_exec
        res = inicar_exec(driver)
        return bool(res[0] if isinstance(res, tuple) else res)
    if ato_acordo_descump:
        return bool(ato_acordo_descump(driver))
    return False


executar_acordo_descump_ou_iniciar_exec.__name__ = 'acordo_descump_ou_iniciar_exec'


_RE_PEDIDO_IDPJ_INSTITUTO = re.compile(
    r'\b(?:desconsideracao\s+da\s+(?:personalidade(?:\s+juridica)?|pessoa\s+juridica|pj)'
    r'|despersonalizacao\s+da\s+pessoa\s+juridica'
    r'|incidente\s+de\s+desconsideracao'
    r'|idpj)\b'
)
_RE_PEDIDO_IDPJ_NUCLEO = re.compile(
    r'\b(?:'
    r'(?:decretar|decretacao|instaurar|instauracao|instaurad[oa]|desconsiderar|desconsiderad[oa]|decretad[oa]|deferir|deferimento|determinar|determinacao|recebimento|processamento|requer\w*)'
    r'[\s,]+(?:(?:seja|a|o|de|do|da|dos|das|presente|imediata|imediato)\s+){0,4}'
    r'(?:desconsideracao|personalidade(?:\s+juridica)?|idpj|incidente(?:\s+processual)?|despersonalizacao)'
    r'|inclusao\s+d[oa]s?\s+socios?'
    r'|incluir\s+(?:os?\s+)?socios?'
    r'|socios?\s+componham\s+o\s+polo\s+passivo'
    r'|(?:inclu\w+|integr\w+)\s+(?:.{0,35}\s+)?no\s+polo\s+passivo'
    r'|(?:direcionamento|redirecionamento|direcionada|prosseguimento)\s+(?:da\s+execucao\s+)?'
    r'(?:para|contra|em\s+face\s+d[oa]s?|face\s+aos?|aos?\s+bens\s+(?:particulares\s+)?d[oa]s?|aos?)\s+(?:os?\s+|as?\s+)?socios?'
    r'|responsabilizacao\s+(?:direta\s+)?d[oa]s?\s+socios?'
    r')\b'
)


_RE_CONTESTACAO_IDPJ = re.compile(
    r'\b(?:'
    r'(?:contestacao|impugnacao|defesa)\s+(?:ao|do|no|a|da)\s+(?:pedido\s+de\s+)?'
    r'(?:idpj|incidente\s+de\s+desconsideracao|desconsideracao(?:\s+da\s+(?:personalidade(?:\s+juridica)?|pessoa\s+juridica|pj))?)'
    r'|contestacao\s+d[oa]s?\s+suscitad[oa]s?'
    r'|impugnacao\s+d[oa]s?\s+suscitad[oa]s?'
    r')\b'
)
_RE_PLATAFORMAS_UBER = re.compile(r'\b(?:plataformas\s+digitais|uber|ifood)\b')
_RE_CONTRAMINUTA_AI = re.compile(r'\bcontraminuta\s+(?:ao|de|do|a|em)\s+agravo\s+de\s+instrumento\b')
_RE_CONTRARRAZOES_PECA = re.compile(
    r'\b(?:apresenta\w*|oferece\w*|juntada\s+d[ae]s?|juntar\s+(?:as\s+)?)\s+contra(?:r|[-\s])razoes\b'
    r'|\bcontra(?:r|[-\s])razoes\s+(?:de|ao|a[os]?)\s+(?:recurso\s+ordinario|r\.?o\.?|agravo\s+de\s+peticao|recurso\s+adesivo)\b'
)
_RE_ESPOLIO_TERMO = re.compile(
    r'\b(?:espolio|inventariante|inventario|arrolamento(?:\s+sumario)?|de\s+cujus|meacao|herdeiros?)\b'
)
_RE_ESPOLIO_CONTEXTO_DADOS = re.compile(
    r'\b(?:'
    r'informa\w*\s+que\s+tramita\s+o\s+inventario'
    r'|dados\s+d[eo]\s+(?:inventario|espolio)'
    r'|nomeacao\s+da\s+inventariante'
    r'|certidao\s+de\s+inventariante'
    r'|termo\s+de\s+compromisso'
    r'|inexistencia\s+de\s+testamento'
    r'|registro\s+central\s+de\s+testamentos'
    r'|retificacao\s+da\s+autuacao[^.\n]{0,80}espolio'
    r'|representacao\s+do\s+espolio'
    r'|administradora?\s+provisoria'
    r'|reserva\w*\s+a\s+meacao|resguardada\s+a\s+meacao|observem\s+a\s+meacao'
    r')\b'
)
_RE_MANIF_ESCL_PERICIAIS_DESC = re.compile(
    r'\b(?:manifestacao|ciencia|impugnacao|discordancia|concordancia)\s+'
    r'(?:(?:sobre|acerca\s+d[eo]s?|a[os]?|d[eo]s?)\s+)?(?:os\s+)?esclarecimentos'
    r'(?:\s+(?:periciais|d[oa]\s+perit[oa]|ao\s+laudo))?\b'
    r'|\bsobre\s+(?:os\s+)?esclarecimentos\s+(?:periciais|d[oa]\s+perit[oa])\b'
)
_RE_MANIF_ESCL_PERICIAIS_TEXTO = re.compile(
    r'\b(?:manifestacao|ciencia|impugnacao|discordancia|concordancia)\s+'
    r'(?:(?:sobre|acerca\s+d[eo]s?|a[os]?|d[eo]s?)\s+)?(?:os\s+)?esclarecimentos\s+'
    r'(?:periciais|d[oa]\s+(?:sr\.?\s+|sra\.?\s+)?perit[oa]|ao\s+laudo)\b'
    r'|\bmanifestacao\s+esclarecimentos\s+periciais\b'
)
_RE_JUSTIF_AUSENCIA_DIRETA = re.compile(
    r'\b(?:'
    r'justificativa\s+de\s+ausencia'
    r'|justificar\s+(?:a\s+|sua\s+)?ausencia'
    r'|reconsideracao\s+d[eo]\s+(?:decisao\s+de\s+)?arquivamento'
    r'|revogacao\s+d[eo]\s+arquivamento'
    r')\b'
)
_TERMOS_CTX_AUSENCIA_AUD = (
    'audiencia',
    'arquivamento',
    'nao compareceu',
    'nao pode comparecer',
    'ausencia',
    'art. 844',
    'art 844',
)
_RE_REPLICA_OU_RAZOES_FINAIS_NUCLEO = re.compile(
    r'\b(?:'
    r'razoes\s+finais'
    r'|alegacoes\s+finais'
    r'|memoriais\s+finais'
    r'|em\s+memoriais'
    r'|(?:apresenta\w*|oferece\w*|juntada\s+de)\s+memoriais'
    r'|(?:apresenta\w*|oferece\w*|manifesta\w*\s+em)\s+replica'
    r'|em\s+replica'
    r'|replica\s+(?:a|sobre|contra)\s+(?:contestacao|defesa)'
    r'|impugnacao\s+(?:a|sobre)\s+(?:contestacao|defesa|documentos)'
    r'|impugnar\s+(?:a\s+)?(?:contestacao|defesa|os\s+documentos)'
    r'|manifestacao\s+(?:sobre|a)\s+(?:a\s+)?(?:contestacao|defesa)(?:\s+e\s+documentos)?'
    r'|ratifica\w*\s+os\s+termos\s+d[ae]\s+(?:inicial|peticao\s+inicial|contestacao|defesa)'
    r'|reporta(?:-se)?\s+(?:a\s+)?(?:inicial|peticao\s+inicial|contestacao|defesa)'
    r')\b'
)
_RE_REPLICA_RAZOES_EXCLUSAO = re.compile(
    r'\b(?:'
    r'recurso\s+ordinario'
    r'|embargos\s+de\s+declaracao'
    r'|agravo\s+de\s+(?:peticao|instrumento)'
    r'|desistencia\s+d[ao]\s+(?:acao|pedido|feito)'
    r'|homologacao\s+d[eo]\s+acordo'
    r'|minuta\s+de\s+acordo'
    r'|justificativa\s+de\s+ausencia'
    r'|adiamento\s+d[ae]\s+audiencia'
    r'|(?:dilacao|prorrogacao)\s+(?:de|do)\s+prazo'
    r'|esclarecimentos\s+(?:periciais|ao\s+laudo)'
    r'|assistente\s+tecnico'
    r')\b'
)
_RE_MANIFESTACAO_LAUDO_PET = re.compile(
    r'\b(?:manifesta\w*|impugna\w*|concord\w*|ciencia|discord\w*)\b'
)
_RE_SECAO_PEDIDOS_TITULO = re.compile(
    r'\b(?:dos\s+pedidos|do\s+pedido|dos\s+requerimentos|do\s+requerimento)\b'
)
_RE_SECAO_PEDIDOS = re.compile(
    r'\b(?:diante\s+do\s+exposto|ante\s+o\s+exposto|pelo\s+exposto|isto\s+posto'
    r'|face\s+ao\s+exposto|por\s+todo\s+o\s+exposto)\b'
)
_RE_TEIMOSINHA_MODALIDADE = re.compile(
    r'\b(?:teimosinha|repeticao\s+programada|reiteracao\s+automatica|reiteracoes\s+automaticas|bloqueio\s+permanente)\b'
)
_RE_TEIMOSINHA_PEDIDO = re.compile(
    r'\b(?:requer\w*|pleite\w*|solicit\w*|postul\w*|pugn\w*|realizacao|realizar|utilizacao|utilizar'
    r'|determinar|determine|deferir|defira|renovacao|renovar|ativacao|ativar|nova\s+ordem|novas\s+ordens'
    r'|nova\s+tentativa|bloqueio\s+de\s+ativos|bloqueio\s+de\s+valores|modalidade)\b'
)
_RE_TEIMOSINHA_NEGACAO_SUSPENSAO = re.compile(
    r'\b(?:suspens\w*|cancel\w*|revog\w*|flexibiliz\w*|desbloque\w*|levantamento|cessac\w*|retirada|exclusao)\b'
)
_RE_SISBAJUD_FLEX_SUSPENSAO = re.compile(
    r'(?:suspens\w*|cancel\w*|revog\w*|flexibiliz\w*|desbloque\w*|levantamento|cessac\w*)'
    r'[^.;\n]{0,110}\b(?:sisbajud|sisbaju\s*d|teimosinha|bloqueios?\s+bancarios?|ordens?\s+de\s+bloqueio|reiterac(?:ao|oes)\s+automaticas?)\b'
    r'|\b(?:sisbajud|sisbaju\s*d|teimosinha)\b[^.;\n]{0,90}'
    r'(?:suspens\w*|cancel\w*|revog\w*|flexibiliz\w*|desbloque\w*|levantamento|cessac\w*)'
)
_RE_PENHORA_RECEBIVEIS_PLATAFORMA = re.compile(
    r'\b(?:penhora\s+(?:continuada|de\s+\d|dos\s+recebiveis|de\s+recebiveis|mensal|semanal|percentual)'
    r'|retencao\s+de\s+\d'
    r'|recebiveis\s+liquidos'
    r'|percentual\s+dos?\s+recebiveis)\b'
)
_RE_PEDIDO_OFICIO_PLATAFORMA = re.compile(
    r'\b(?:ofici\w*|pesquis\w*|consult\w*|informac\w*|expedi\w*|requer\w*|solicit\w*|cadastr\w*|vincul\w*|localiz\w*)\b'
)
_RE_PEDIDO_CONVENIO_GERAL = re.compile(
    r'\b(?:requer\w*|solicit\w*|pleite\w*|pugn\w*|postul\w*|expedi\w*|ofici\w*|pesquis\w*|consult\w*'
    r'|realiz\w*|determin\w*|defer\w*|utiliz\w*|ativ\w*|quebra|busca|diligenc\w*|meios|prosseguimento)\b'
)
_RE_NEGACAO_CONVENIO_GERAL = re.compile(
    r'\b(?:'
    r'suspens\w*|cancel\w*|revog\w*|desbloque\w*|nao\s+alcanca'
    r'|ja\s+(?:realizad\w*|deferid\w*|determinad\w*|expedid\w*|ordenad\w*|efetuad\w*|cumprid\w*|deferiu|determinou|houve)'
    r'|anteriormente\s+(?:requerid\w*|deferid\w*|determinad\w*|expedid\w*)'
    r'|sem\s+prejuizo\s+d[eo]s?\s+(?:regular\s+)?(?:cumprimento|pesquisas?|diligencias?|convenios?|consultas?)'
    r')\b'
)
_RE_COMPROV_PROTOCOLO_OFICIO = re.compile(
    r'\b(?:'
    r'(?:comprovante|recibo)\s+(?:eletronico\s+)?(?:de|do)\s+(?:protocolo|envio|encaminhamento|distribuicao|entrega)'
    r'|(?:encaminhamento|protocolo|envio|distribuicao|entrega)\s+d[eo]\s+oficio'
    r'|oficio\s+(?:de\s+id\s+\w+\s+)?(?:devidamente\s+)?(?:protocolad\w*|encaminhad\w*|distribuid\w*|enviad\w*|entregue)'
    r')\b'
)
_RE_PEDIDO_AGUARDAR_OFICIO = re.compile(
    r'\b(?:'
    r'aguard\w*\s+(?:a\s+|o\s+)?(?:resposta|retorno|cumprimento|atendimento|informac\w*)'
    r'|dando[\s\-]*se\s+por\s+cumprid\w*'
    r'|juntada\s+d[eo]\s+(?:comprovante|recibo)\s+(?:eletronico\s+)?(?:de|do)\s+(?:protocolo|envio|encaminhamento)'
    r')\b'
)
_RE_DESCUMP_ACORDO_TERMO = re.compile(
    r'\b(?:descumprimento\s+d[eo]\s+acordo|inadimplemento\s+d[eo]\s+acordo'
    r'|acordo\s+descumprido|nao\s+cumprimento\s+do\s+acordo'
    r'|pagamento\s+d[eo]\s+acordo\s+em\s+atraso'
    r'|parcela\w*\s+(?:d[eo]\s+acordo\s+)?pag\w*\s+em\s+atraso'
    r'|execucao\s+da\s+multa|cobranca\s+da\s+multa|aplicacao\s+da\s+multa'
    r'|multa\s+(?:estipulada|prevista\s+no\s+acordo|d[eo]\s+acordo))\b'
)
_RE_DESCUMP_ACORDO_HISTORICO = re.compile(
    r'\b(?:nao\s+implica\s+renuncia|decorrente\s+do\s+descumprimento|anteriormente\s+homologado'
    r'|anteriormente\s+inadimplido|nao\s+altera|nao\s+prejudica|ja\s+reconhecid\w*)\b'
)
_RE_ACORDO_REAL = re.compile(
    r'\b(?:inform\w*\s+(?:o\s+)?descumprimento\s+d[eo]\s+acordo'
    r'|comunic\w*\s+(?:o\s+)?descumprimento\s+d[eo]\s+acordo'
    r'|execucao\s+d[eo]\s+acordo'
    r'|acordo\s+homologado'
    r'|parcela\w*\s+(?:do\s+acordo|vencida|em\s+atraso|inadimplid)'
    r'|multa\s+(?:do\s+acordo|prevista\s+no\s+acordo|moratoria)'
    r'|execucao\s+da\s+multa|cobranca\s+da\s+multa'
    r'|pagamento\s+d[eo]\s+acordo\s+em\s+atraso)\b'
)


def _extrair_bloco_pedidos(texto: str) -> str:
    """Isola a seção de pedidos da petição (priorizando cabeçalho explícito DOS PEDIDOS;
    se não existir, usa o último 'diante do exposto' / 'ante o exposto'; senão retorna o texto completo)."""
    if not texto:
        return ''
    for padrao in (_RE_SECAO_PEDIDOS_TITULO, _RE_SECAO_PEDIDOS):
        matches = list(padrao.finditer(texto))
        for m in reversed(matches):
            trecho = texto[m.start():].strip()
            if len(trecho) >= 40:
                return trecho
    return texto


def _tem_contexto_pedido_para_termo(
    texto: str,
    padrao_termo: re.Pattern,
    *,
    padrao_pedido: re.Pattern,
    padrao_negacao: Optional[re.Pattern] = None,
    janela: int = 180,
    usar_bloco_pedidos: bool = True,
) -> bool:
    """Verifica se há menção ao termo em contexto REAL de pedido (e não histórico/suspensão/cancelamento)."""
    if not texto:
        return False
    alvo = _extrair_bloco_pedidos(texto) if usar_bloco_pedidos else texto
    if not padrao_termo.search(alvo):
        return False

    for m in padrao_termo.finditer(alvo):
        ini = max(0, m.start() - janela)
        fim = min(len(alvo), m.end() + janela)
        trecho = alvo[ini:fim]
        if padrao_negacao and padrao_negacao.search(trecho):
            continue
        if padrao_pedido.search(trecho):
            return True
    return False


_RE_QUESITOS_CONTEUDO = re.compile(
    r'\b(?:'
    r'(?:juntada|apresentacao|apresentar|oferecimento|oferecer|rol)\s+(?:de\s+|dos\s+|os\s+)?quesitos'
    r'|quesitos\s+(?:para\s+(?:a\s+)?pericia|a\s+pericia|ao\s+perito|periciais|tecnicos|do\s+reclamante|da\s+reclamada)'
    r')\b'
)


def _eh_peticao_quesitos(texto: str, item: Any = None) -> bool:
    """Identifica peticao de apresentacao/juntada de quesitos pela descricao/tipo ou conteudo,
    excluindo impugnacao ao laudo e quesitos complementares."""
    if not texto:
        return False
    if any(ex in texto for ex in ('impugnacao ao laudo', 'esclarecimentos ao laudo')):
        return False
    if item is not None:
        meta = normalizar_texto(
            f"{getattr(item, 'tipo_peticao', '') or ''} {getattr(item, 'descricao', '') or ''}"
        )
        if 'quesitos' in meta:
            return True
    return bool(_RE_QUESITOS_CONTEUDO.search(texto))


def _tem_indicacao_assistente(texto: str) -> bool:
    return any(
        k in texto
        for k in ('indicar assistente', 'indicar assistentes', 'assistente tecnico', 'assistentes tecnicos')
    )


def _eh_peticao_proprio_assistente(texto: str, item: Any = None) -> bool:
    """Identifica petição/parecer do próprio assistente técnico (ex.: Peticionamento Avulso),
    que não é manifestação de parte e não deve gerar novo despacho de Assist."""
    meta = ''
    if item is not None:
        meta = normalizar_texto(
            f"{getattr(item, 'tipo_peticao', '') or ''} {getattr(item, 'descricao', '') or ''}"
        )
        polo = _polo(item)
        if polo and polo not in ('ativo', 'passivo'):
            return True
    if 'peticionamento avulso' in meta or 'peticao avulsa' in meta:
        return True
    t = texto or ''
    if 'assistente tecnico' in t and any(
        x in t for x in ('apresentar suas conclusoes', 'parecer tecnico que se segue')
    ):
        return True
    return False


def _despacho_admitiu_assistentes(driver, item) -> bool:
    if driver is None:
        return False
    try:
        from Fix.variaveis import cliente_para
        from fluxos.peticao.api.contexto_api import despacho_assistentes_admitidos_api
        client = cliente_para(driver)
        id_proc = _id_processo_peticao(driver, item)
        if not client or not id_proc:
            return False
        id_doc_str = str(getattr(item, 'id_item', '') or '').strip()
        antes_de = int(id_doc_str) if id_doc_str.isdigit() else None
        return despacho_assistentes_admitidos_api(client, id_proc, antes_de_id=antes_de, limite_atos=15)
    except Exception as e:
        logger.debug('[ASSIST] falha ao verificar despacho de admissao dos assistentes: %s', e)
        return False


def executar_assistente_tecnico_condicional(driver, item) -> bool:
    """Gera GIGS `xs audx` + despacho Assist, salvo se a petição for do próprio assistente
    (peticionamento avulso/parecer) ou se já houver despacho de admissão dos assistentes."""
    num_proc = getattr(item, 'numero_processo', '') or ''
    if _eh_peticao_proprio_assistente('', item):
        logger.info('[ASSIST] %s: peticao do proprio assistente/peticionamento avulso -> skip', num_proc)
        return True
    if _despacho_admitiu_assistentes(driver, item):
        logger.info('[ASSIST] %s: despacho de admissao dos assistentes ja existe -> skip', num_proc)
        return True

    ok_gigs = bool(_gigs("1", "", "xs audx")(driver, item))
    if ato_assistente:
        res = ato_assistente(driver)
        ok_ato = bool(res[0] if isinstance(res, tuple) else res)
    else:
        ok_ato = False
    return ok_gigs and ok_ato


def _eh_pedido_teimosinha(texto: str) -> bool:
    """Identifica pedido REAL de SISBAJUD na modalidade teimosinha / repeticao programada / bloqueio permanente,
    ignorando menções históricas ou pedidos de suspensão/cancelamento/flexibilização de ordens em curso."""
    if not texto or _RE_ACORDO_REAL.search(texto):
        return False
    if _RE_SISBAJUD_FLEX_SUSPENSAO.search(texto):
        return False

    bloco = _extrair_bloco_pedidos(texto)
    if 'sisbajud' not in bloco and 'sisbaju d' not in bloco:
        return False

    for m in _RE_TEIMOSINHA_MODALIDADE.finditer(bloco):
        ini = max(0, m.start() - 220)
        fim = min(len(bloco), m.end() + 220)
        trecho = bloco[ini:fim]
        if _RE_TEIMOSINHA_NEGACAO_SUSPENSAO.search(trecho):
            continue
        if _RE_TEIMOSINHA_PEDIDO.search(trecho):
            return True
    return False


def _eh_pedido_descumprimento_acordo(texto: str) -> bool:
    """Identifica pedido/comunicação REAL de descumprimento de acordo (evita menção apenas histórica/ressalva)."""
    if not texto:
        return False
    bloco = _extrair_bloco_pedidos(texto)
    for m in _RE_DESCUMP_ACORDO_TERMO.finditer(bloco):
        ini = max(0, m.start() - 160)
        fim = min(len(bloco), m.end() + 160)
        trecho = bloco[ini:fim]
        if _RE_DESCUMP_ACORDO_HISTORICO.search(trecho):
            continue
        return True
    return False


def _eh_pedido_oficio_plataformas(texto: str) -> bool:
    """Identifica pedido de ofício/consulta às plataformas digitais (Uber/iFood),
    excluindo pedidos de penhora continuada / retenção percentual de recebíveis."""
    if not texto:
        return False
    bloco = _extrair_bloco_pedidos(texto)
    if _RE_PENHORA_RECEBIVEIS_PLATAFORMA.search(bloco):
        return False
    return _tem_contexto_pedido_para_termo(
        bloco,
        _RE_PLATAFORMAS_UBER,
        padrao_pedido=_RE_PEDIDO_OFICIO_PLATAFORMA,
        padrao_negacao=_RE_NEGACAO_CONVENIO_GERAL,
        janela=180,
        usar_bloco_pedidos=False,
    )


def _eh_pedido_convenio(texto: str, termo_regex: str) -> bool:
    """Identifica pedido real de convênio patrimonial (CCS/CENSEC/SNIPER/CRCJUD) na seção de pedidos/contexto."""
    return _tem_contexto_pedido_para_termo(
        texto,
        re.compile(termo_regex),
        padrao_pedido=_RE_PEDIDO_CONVENIO_GERAL,
        padrao_negacao=_RE_NEGACAO_CONVENIO_GERAL,
        janela=200,
        usar_bloco_pedidos=True,
    )


def _eh_comprovacao_protocolo_oficio_aguardar(texto: str) -> bool:
    """Identifica petição na Execução que comprova o protocolo/encaminhamento de ofício comum
    (não penhora no rosto dos autos) e pede apenas para aguardar resposta/retorno."""
    if not texto:
        return False
    if 'penhora no rosto' in texto or 'rosto dos autos' in texto:
        return False
    if 'oficio' not in texto:
        return False
    if not _RE_COMPROV_PROTOCOLO_OFICIO.search(texto):
        return False
    bloco = _extrair_bloco_pedidos(texto)
    return bool(_RE_PEDIDO_AGUARDAR_OFICIO.search(bloco))


def alguma_reclamada_tem_adv_api(driver: Any, item: Any) -> Optional[bool]:
    """Consulta via API se pelo menos uma parte do polo PASSIVO possui advogado/procuradoria."""
    from fluxos.peticao.api.contexto_api import resolver_cliente_e_processo

    client, id_proc = resolver_cliente_e_processo(driver, item)
    if not client or not id_proc:
        return None
    try:
        partes_raw = client.partes(id_proc) or {}
    except Exception as e:
        logger.warning('[PET_ADIT] Falha ao consultar partes proc=%s: %s', id_proc, e)
        return None

    passivos = []
    if isinstance(partes_raw, dict):
        passivos = partes_raw.get('PASSIVO') or partes_raw.get('passivo') or partes_raw.get('reu') or []
    elif isinstance(partes_raw, list):
        passivos = [
            p for p in partes_raw
            if isinstance(p, dict) and normalizar_texto(str(p.get('polo') or p.get('tipoPolo') or '')) == 'passivo'
        ]

    for p in passivos:
        if not isinstance(p, dict):
            continue
        if p.get('inativo') is True or p.get('ativo') is False:
            continue
        if p.get('procuradoria'):
            return True
        reps = p.get('representantes') or p.get('representante') or p.get('procuradores') or p.get('advogados') or []
        if isinstance(reps, list) and len(reps) > 0:
            return True
    return False


def executar_aditamento_conhecimento(driver: Any, item: Any) -> bool:
    """Aditamento / emenda à inicial em Conhecimento:
    - Sem reclamada com advogado -> `ato_inicialsub` (Despacho, 2d, reclamante, modelo 'aditamento - a').
    - Com reclamada com advogado -> `ato_aditamento` (Despacho, 5d, modelo 'recebo aditamento').
    """
    from fluxos.peticao.api.contexto_api import executar_wrapper_ato

    num_proc = getattr(item, 'numero_processo', '') or ''
    tem_adv = alguma_reclamada_tem_adv_api(driver, item)
    if tem_adv is False:
        logger.info('[PET_ADIT] %s: nenhuma reclamada com advogado -> ato_inicialsub (aditamento - a)', num_proc)
        return executar_wrapper_ato(ato_inicialsub, driver) if ato_inicialsub else False
    logger.info('[PET_ADIT] %s: reclamada com advogado=%s -> ato_aditamento', num_proc, tem_adv)
    return executar_wrapper_ato(ato_aditamento, driver) if ato_aditamento else False


executar_aditamento_conhecimento.__name__ = 'aditamento_conhecimento'


def executar_teimosinha_ou_menos1ano(driver: Any, item: Any) -> bool:
    """Ao confirmar pedido real de SISBAJUD/Teimosinha, delega à auditoria de pesquisas patrimoniais
    (prazo de 180 dias para SISBAJUD/Teimosinha + relatório tagueado pós-Vistos -> ato_teim ou ato_menos1ano)."""
    from fluxos.peticao.auditoria_pesquisas import executar_pesquisa_patrimonial_auditada

    if executar_pesquisa_patrimonial_auditada(driver, item):
        return True

    from fluxos.peticao.api.contexto_api import (
        executar_wrapper_ato,
        obter_dias_ultimo_sisbajud_api,
        resolver_cliente_e_processo,
    )

    num_proc = getattr(item, 'numero_processo', '') or ''
    client, id_proc = resolver_cliente_e_processo(driver, item)
    dias_sisb = obter_dias_ultimo_sisbajud_api(client, id_proc) if (client and id_proc) else None
    if dias_sisb is not None and dias_sisb < 180:
        logger.info(
            '[TEIMOSINHA] %s: ja existe SISBAJUD recente ha %d dia(s) (< 180d) -> ato_menos1ano',
            num_proc,
            dias_sisb,
        )
        if ato_menos1ano:
            return executar_wrapper_ato(ato_menos1ano, driver)
        return False

    logger.info(
        '[TEIMOSINHA] %s: sem SISBAJUD nos ultimos 180d (ultimo=%s) -> xs teimosinha + xs sigilo + ato_teim',
        num_proc,
        f'{dias_sisb}d' if dias_sisb is not None else 'nenhum',
    )
    criar_gigs(driver, '1', '', 'xs teimosinha')
    criar_gigs(driver, '1', '', 'xs sigilo')
    if ato_teim:
        return executar_wrapper_ato(ato_teim, driver)
    return True


executar_teimosinha_ou_menos1ano.__name__ = 'teimosinha_ou_menos1ano'


_RE_COMPROV_PROTOCOLO_ROSTO = re.compile(
    r'\b(?:'
    r'comprov\w*\s+(?:o\s+|a\s+|do\s+|da\s+|de\s+)?(?:protocolo|envio|encaminhamento|distribuicao|juntada|cumprimento|recebimento|averbacao)'
    r'|protocol\w*\s+(?:o\s+|a\s+|do\s+|da\s+|de\s+)?(?:oficio|penhora|mandado|carta)'
    r'|oficio\s+(?:devidamente\s+)?(?:protocolad\w*|encaminhad\w*|distribuid\w*|entregue|recebid\w*|juntad\w*|cumprid\w*)'
    r'|juntada\s+d[eo]\s+(?:comprovante|protocolo)'
    r'|junta\s+(?:o\s+)?(?:comprovante|protocolo)'
    r'|penhora\s+(?:no\s+rosto\s+)?(?:ja\s+)?(?:averbad\w*|efetivad\w*|deferid\w*)'
    r'|averbacao\s+da\s+penhora'
    r')\b'
)


def _eh_comprovacao_protocolo_rosto(texto: str) -> bool:
    """Detecta petição que comprova protocolo/envio/distribuição/cumprimento de ofício de penhora no rosto."""
    if not texto:
        return False
    if 'penhora no rosto' not in texto and 'rosto dos autos' not in texto:
        return False
    return bool(_RE_COMPROV_PROTOCOLO_ROSTO.search(texto))


def executar_penhora_rosto_ou_sobrest(driver: Any, item: Any) -> bool:
    """Para petição sobre penhora no rosto dos autos:
    - Se já houve deferimento/ofício de penhora no rosto na timeline -> `ato_180` (Sobrestamento x180).
    - Caso contrário -> `ato_penh_rosto` (Defere penhora no rosto).
    """
    from fluxos.peticao.api.contexto_api import (
        executar_wrapper_ato,
        processo_ja_tem_penhora_rosto_api,
        resolver_cliente_e_processo,
    )

    num_proc = getattr(item, 'numero_processo', '') or ''
    id_doc_str = str(getattr(item, 'id_item', '') or '').strip()
    antes_de = int(id_doc_str) if id_doc_str.isdigit() else None

    client, id_proc = resolver_cliente_e_processo(driver, item)
    ja_tem = (
        processo_ja_tem_penhora_rosto_api(client, id_proc, antes_de_id=antes_de)
        if (client and id_proc)
        else False
    )
    if ja_tem:
        logger.info('[PENH_ROSTO] %s: penhora no rosto ja deferida na timeline -> GIGS xs sob 6 + ato_180 (x180)', num_proc)
        criar_gigs(driver, '1', '', 'xs sob 6')
        if ato_180:
            return executar_wrapper_ato(ato_180, driver)
        return True

    logger.info('[PENH_ROSTO] %s: sem deferimento anterior na timeline -> ato_penh_rosto', num_proc)
    if ato_penh_rosto:
        return executar_wrapper_ato(ato_penh_rosto, driver)
    return False


executar_penhora_rosto_ou_sobrest.__name__ = 'penhora_rosto_ou_sobrest'


_RE_CUSTAS_EXCLUSAO = re.compile(
    r'\b(?:isencao\s+d[ae]s?\s+custas|dispensa\s+d[ae]s?\s+custas|justica\s+gratuita)\b'
)
_RE_CUSTAS_RECOLHIMENTO = re.compile(
    r'\b(?:juntada\s+d[ae]s?\s+custas|recolhimento\s+d[ae]s?\s+custas|pagamento\s+d[ae]s?\s+custas'
    r'|comprovante\s+(?:de\s+)?(?:recolhimento\s+|pagamento\s+)?d[ae]s?\s+custas'
    r'|guia\s+(?:de\s+)?custas|custas\s+(?:processuais\s+)?(?:recolhidas|pagas|quitadas))\b'
)


def _eh_juntada_custas(texto: str, item: Any = None) -> bool:
    """Identifica petição de juntada/comprovação de recolhimento de custas."""
    meta = ''
    if item is not None:
        meta = normalizar_texto(
            f"{getattr(item, 'tipo_peticao', '') or ''} {getattr(item, 'descricao', '') or ''}"
        )
    if 'custas' in meta and not _RE_CUSTAS_EXCLUSAO.search(texto or ''):
        return True
    if not texto or 'custas' not in texto:
        return False
    if _RE_CUSTAS_EXCLUSAO.search(texto):
        return False
    return bool(_RE_CUSTAS_RECOLHIMENTO.search(texto))


def executar_custas_exti_acordo(driver: Any, item: Any) -> bool:
    """Em Liquidação ou Execução (ou em Conhecimento quando for HTE já com Sentença), diante de juntada/comprovação de custas:
    - Se houver acordo cadastrado com Custas pendentes, transita para tarefa 462
      (`Aguardando cumprimento de acordo`) e registra o cumprimento da rubrica Custas via API.
    - Se todas as obrigações do acordo estiverem cumpridas/dispensadas -> executa `ato_extiacordo` (`extacor`).
    - Se ainda houver outras obrigações do acordo em aberto -> mantém em `Aguardando cumprimento de acordo`
      sem extinguir.
    - Fallback (sem acordo cadastrado): se ato/ata anterior fala de extinção/homologação de acordo -> `ato_extiacordo`.
    """
    from fluxos.peticao.api.contexto_api import (
        eh_processo_hte_api,
        executar_wrapper_ato,
        registrar_custas_acordo_api,
        resolver_cliente_e_processo,
        ultimo_ato_judicial_eh_sentenca_api,
        ultimo_despacho_fala_extincao_acordo_api,
    )

    num_proc = getattr(item, 'numero_processo', '') or ''
    id_doc_str = str(getattr(item, 'id_item', '') or '').strip()
    antes_de = int(id_doc_str) if id_doc_str.isdigit() else None
    fase_norm = _nfase(item)

    client, id_proc = resolver_cliente_e_processo(driver, item)
    if 'conhecimento' in fase_norm and 'liquidacao' not in fase_norm and 'execucao' not in fase_norm:
        eh_hte = eh_processo_hte_api(client, id_proc, item=item) if (client and id_proc) else False
        tem_sent = (
            ultimo_ato_judicial_eh_sentenca_api(client, id_proc, antes_de_id=antes_de)
            if (client and id_proc and eh_hte)
            else False
        )
        if not (eh_hte and tem_sent):
            logger.info('[CUSTAS_EXTI] %s: custas em Conhecimento sem HTE+Sentenca -> sem acao automatica', num_proc)
            return True

    res_acordo = registrar_custas_acordo_api(client, id_proc) if (client and id_proc) else {'tem_acordo': False}

    if res_acordo.get('tem_acordo'):
        if res_acordo.get('custas_registradas'):
            logger.info(
                '[CUSTAS_EXTI] %s: custas registradas no acordo %s (pendentes=%s)',
                num_proc,
                res_acordo.get('id_acordo'),
                res_acordo.get('pendentes'),
            )
        if res_acordo.get('todas_cumpridas'):
            logger.info('[CUSTAS_EXTI] %s: todas obrigacoes do acordo cumpridas -> ato_extiacordo', num_proc)
            if ato_extiacordo:
                return executar_wrapper_ato(ato_extiacordo, driver)
            return False
        logger.info(
            '[CUSTAS_EXTI] %s: acordo ainda possui %s obrigacao(oes) pendente(s) -> sem extincao',
            num_proc,
            res_acordo.get('pendentes'),
        )
        return True

    fala_ext = (
        ultimo_despacho_fala_extincao_acordo_api(client, id_proc, antes_de_id=antes_de)
        if (client and id_proc)
        else False
    )
    if not fala_ext:
        logger.info('[CUSTAS_EXTI] %s: ato/ata anterior nao fala de acordo/extincao -> sem acao automatica', num_proc)
        return True

    logger.info('[CUSTAS_EXTI] %s: custas + ato/ata anterior de acordo/extincao -> ato_extiacordo', num_proc)
    if ato_extiacordo:
        return executar_wrapper_ato(ato_extiacordo, driver)
    return False


executar_custas_exti_acordo.__name__ = 'custas_exti_acordo'


_RE_DEPOSITO_JUDICIAL = re.compile(
    r'\b(?:'
    r'deposito\s+judicial'
    r'|guia\s+(?:de\s+)?deposito(?:\s+judicial)?'
    r'|conta\s+judicial'
    r'|deposito\s+recurs\w*'
    r'|deposito\s+em\s+juizo'
    r'|a\s+disposicao\s+d[eo]\s+juizo'
    r'|juizo\s+garantido'
    r'|garantia\s+d[ao]\s+execucao'
    r'|expedicao\s+de\s+alvara'
    r'|levantamento\s+d[eo]\s+deposito'
    r'|liberacao\s+d[eo]s?\s+valor(?:es)?\s+depositad\w*'
    r')\b'
)

_RE_COMPROVANTE_ACORDO_TEXTO = re.compile(
    r'\b(?:'
    r'comprovante\s+(?:de\s+)?(?:pagamento|transferencia|deposito|quitacao|ted|pix)\s+(?:d[eo]\s+|referente\s+a[eo]\s+)?(?:parcela\s+d[eo]\s+)?acordo'
    r'|comprovante\s+d[eo]\s+acordo'
    r'|pagamento\s+(?:integral\s+|total\s+)?d[eo]\s+acordo'
    r'|quitacao\s+(?:integral\s+|total\s+)?d[eo]\s+acordo'
    r'|cumprimento\s+d[eo]\s+acordo'
    r')\b'
)

_RE_DESC_COMPROVANTE_ACORDO = re.compile(r'\b(?:comprovante|pagamento|quitacao)\b')


def _eh_desc_comprovante_acordo(desc: str) -> bool:
    """Identifica na descrição comprovante/pagamento de acordo ou pagamento com pedido de extinção
    (ex.: "Comprova pagamento e requer extinção"), excluindo depósito judicial/guia, descumprimento,
    multa e atraso. A palavra "acordo" pode estar apenas no texto da petição."""
    if not desc:
        return False
    if any(
        x in desc
        for x in (
            'descumprimento', 'inadimplemento', 'deposito judicial', 'guia',
            'alvara', 'recurs', 'multa', 'atraso',
        )
    ):
        return False
    if 'acordo' not in desc:
        tem_pgto = any(x in desc for x in ('pagamento', 'comprovante', 'quitacao'))
        tem_extincao = any(x in desc for x in ('extincao', 'extinto', 'extinguir'))
        if not (tem_pgto and tem_extincao):
            return False
    return bool(_RE_DESC_COMPROVANTE_ACORDO.search(desc))


def _eh_comprovante_direto_acordo(texto: str, item: Any = None) -> bool:
    """Diferencia comprovante de pagamento direto do acordo de depósito judicial (que vai para Liberação)."""
    meta = ''
    if item is not None:
        meta = normalizar_texto(
            f"{getattr(item, 'tipo_peticao', '') or ''} {getattr(item, 'descricao', '') or ''}"
        )
    if _eh_pedido_descumprimento_acordo(texto or ''):
        return False
    if any(x in (texto or '') for x in ('descumprimento', 'inadimplemento')):
        return False
    if any(
        x in (texto or '')
        for x in (
            'nao localizou o pagamento',
            'nao localizou qualquer pagamento',
            'nao encontrou o pagamento',
            'comprove aos autos o pagamento',
        )
    ):
        return False
    if _RE_DEPOSITO_JUDICIAL.search(texto or '') or _RE_DEPOSITO_JUDICIAL.search(meta):
        return False
    if _RE_COMPROVANTE_ACORDO_TEXTO.search(texto or ''):
        return True
    t = texto or ''
    if (
        'acordo' in t
        and any(
            k in t
            for k in (
                'pagamento', 'deposito bancario', 'transferencia', 'comprovante',
                'quitacao', 'ted', 'pix',
            )
        )
        and any(
            k in t
            for k in (
                'extincao', 'extinto', 'extinguir', 'art. 924', 'artigo 924',
                'reputa cumprido', 'presumo integralmente cumprido',
                'cumprimento de todas as obrigacoes',
            )
        )
    ):
        return True
    return _eh_desc_comprovante_acordo(meta)


def executar_comprovante_acordo_exti(driver: Any, item: Any) -> bool:
    """Em Execução ou Liquidação, diante de comprovante de pagamento direto do acordo (não depósito judicial):
    - Se o texto da petição indicar depósito judicial / guia judicial / alvará -> desvia para GIGS `Bruna Liberacao`.
    - Se algum ato/ata anterior (Ata da Audiência, Sentença, Despacho ou Decisão) homologar/tratar de acordo -> `ato_extiacordo` (`extacor`).
    - Caso contrário -> não executa ato automático (evita falso positivo em Liberação ou Extinção).
    """
    from fluxos.peticao.api.contexto_api import (
        ato_anterior_eh_acordo_ou_extincao_api,
        executar_wrapper_ato,
        extrair_texto_documento_api,
        resolver_cliente_e_processo,
    )

    num_proc = getattr(item, 'numero_processo', '') or ''
    id_doc_str = str(getattr(item, 'id_item', '') or '').strip()
    antes_de = int(id_doc_str) if id_doc_str.isdigit() else None

    client, id_proc = resolver_cliente_e_processo(driver, item)
    if client and id_proc and id_doc_str:
        try:
            txt_pet = extrair_texto_documento_api(client, id_proc, id_doc_str, timeout=20, usar_ocr=False) or ''
            txt_norm = normalizar_texto(txt_pet)
            if txt_norm and _RE_DEPOSITO_JUDICIAL.search(txt_norm):
                logger.info('[ACORDO_EXTI] %s: peticao menciona deposito judicial -> desviando para Bruna Liberacao', num_proc)
                return bool(_gigs('-1', '', 'Bruna Liberacao')(driver, item))
        except Exception as e:
            logger.debug('[ACORDO_EXTI] %s: erro ao ler texto da peticao %s: %s', num_proc, id_doc_str, e)

    tem_acordo_ant = (
        ato_anterior_eh_acordo_ou_extincao_api(client, id_proc, antes_de_id=antes_de, limite_atos=3, incluir_ata=True)
        if (client and id_proc)
        else False
    )
    if not tem_acordo_ant:
        logger.info('[ACORDO_EXTI] %s: nenhum ato/ata anterior de acordo encontrado -> sem acao automatica', num_proc)
        return True

    logger.info('[ACORDO_EXTI] %s: comprovante direto de acordo + ato/ata anterior de acordo -> ato_extiacordo', num_proc)
    if ato_extiacordo:
        return executar_wrapper_ato(ato_extiacordo, driver)
    return False


executar_comprovante_acordo_exti.__name__ = 'comprovante_acordo_exti'


_RE_DADOS_BANCARIOS_OU_BLOQUEIO = re.compile(
    r'\b(?:'
    r'dados\s+bancarios'
    r'|informar\s+(?:os\s+)?dados\s+bancarios'
    r'|conta\s+bancaria\s+para\s+(?:transferencia|deposito|credito|alvara)'
    r'|transferencia\s+d[eo]s?\s+valor(?:es)?'
    r'|valores?\s+bloquead\w*'
    r'|bloqueio\s+de\s+valores'
    r'|bloqueio\s+realizado'
    r'|bloqueio\s+via\s+sisbajud'
    r'|expedicao\s+de\s+alvara'
    r')\b'
)

_RE_COMPROVANTE_DEPOSITO_JUDICIAL_REAL = re.compile(
    r'\b(?:'
    r'comprovante\s+(?:de\s+|do\s+)?(?:deposito\s+judicial|deposito|pagamento|guia|recolhimento)'
    r'|guia\s+(?:de\s+)?deposito(?:\s+judicial)?'
    r'|deposito\s+judicial\s+(?:realizado|efetuado|comprovado|anexo|juntado)'
    r'|juntada\s+d[aeo]\s+(?:guia|comprovante)\s+(?:de\s+)?(?:deposito|pagamento|recolhimento)'
    r'|comprova\w*\s+(?:o\s+)?(?:deposito\s+judicial|pagamento\s+em\s+juizo|recolhimento\s+d[eo]\s+deposito)'
    r'|guias?\s+(?:devidamente\s+)?(?:quitad[ao]s?|pag[ao]s?|recolhid[ao]s?|de\s+pagamento)'
    r')\b'
)


def _eh_comprovante_deposito_judicial_liberacao(texto: str, item: Any = None) -> bool:
    """Identifica petição que comprova pagamento por depósito judicial (elegível para Liberação).
    Exclui petições que apenas informam dados bancários ou mencionam valores bloqueados."""
    t_norm = normalizar_texto(texto or '')
    meta = ''
    if item is not None:
        meta = normalizar_texto(
            f"{getattr(item, 'tipo_peticao', '') or ''} {getattr(item, 'descricao', '') or ''}"
        )
    if _eh_comprovante_direto_acordo(t_norm, item=item):
        return False
    if _eh_juntada_custas(t_norm, item=item) and not _RE_DEPOSITO_JUDICIAL.search(t_norm):
        return False
    tem_comprov_real = bool(
        _RE_COMPROVANTE_DEPOSITO_JUDICIAL_REAL.search(t_norm)
        or _RE_DEPOSITO_JUDICIAL.search(t_norm)
        or bool(re.search(r'\b(?:comprovante|deposito\s+judicial|guia\s+de\s+deposito)\b', meta))
    )
    if not tem_comprov_real:
        return False
    # Se fala em dados bancários ou valores bloqueados, exige menção expressa a depósito/guia judicial efetuado
    if _RE_DADOS_BANCARIOS_OU_BLOQUEIO.search(t_norm) and not (
        _RE_COMPROVANTE_DEPOSITO_JUDICIAL_REAL.search(t_norm) or 'deposito judicial' in t_norm
    ):
        return False
    return True


def executar_liberacao_comprovante_deposito(driver: Any, item: Any) -> bool:
    """Regra de Liberação (`Bruna Liberacao`):
    - Exige comprovante real de pagamento por depósito judicial (dados bancários ou valores bloqueados NÃO ensejam liberação).
    - Exige localizar no processo ato judicial anterior determinando pagamento (homologação de cálculos, sentença/despacho de pagamento ou cobrança de valor remanescente), OU depósito judicial com anexo (`v2.5.110`).
    """
    from fluxos.peticao.api.contexto_api import (
        ato_anterior_determina_pagamento_api,
        extrair_texto_documento_api,
        resolver_cliente_e_processo,
    )

    num_proc = getattr(item, 'numero_processo', '') or ''
    id_doc_str = str(getattr(item, 'id_item', '') or '').strip()
    antes_de = int(id_doc_str) if id_doc_str.isdigit() else None
    meta_norm = normalizar_texto(
        f"{getattr(item, 'tipo_peticao', '') or ''} {getattr(item, 'descricao', '') or ''}"
    )

    client, id_proc = resolver_cliente_e_processo(driver, item)
    txt_norm = ''
    if client and id_proc and id_doc_str:
        try:
            txt_pet = extrair_texto_documento_api(client, id_proc, id_doc_str, timeout=20, usar_ocr=False) or ''
            txt_norm = normalizar_texto(txt_pet)
            if txt_norm:
                if _eh_comprovante_direto_acordo(txt_norm, item=item):
                    logger.info('[LIBERACAO] %s: comprovante direto de acordo -> redirecionando para comprovante_acordo_exti', num_proc)
                    return executar_comprovante_acordo_exti(driver, item)
                if not _eh_comprovante_deposito_judicial_liberacao(txt_norm, item=item):
                    logger.info('[LIBERACAO] %s: apenas dados bancarios/bloqueio sem comprovante de deposito judicial -> sem acao', num_proc)
                    return True
        except Exception as e:
            logger.debug('[LIBERACAO] %s: falha ao ler texto da peticao %s: %s', num_proc, id_doc_str, e)

    tem_comando_pgto = (
        ato_anterior_determina_pagamento_api(client, id_proc, antes_de_id=antes_de, limite_atos=4)
        if (client and id_proc)
        else False
    )
    if not tem_comando_pgto:
        menciona_dep_judicial = (
            'deposito judicial' in txt_norm
            or 'guia de deposito judicial' in txt_norm
            or 'deposito judicial' in meta_norm
        )
        tem_anexo = _peticao_tem_anexo(driver, item) if menciona_dep_judicial else False
        if not (menciona_dep_judicial and tem_anexo is True):
            logger.info('[LIBERACAO] %s: nenhum ato anterior determinando pagamento/calculos/remanescente nem deposito judicial com anexo -> sem acao automatica', num_proc)
            return True
        logger.info('[LIBERACAO] %s: deposito judicial com anexo (sem despacho previo de pagamento) -> Bruna Liberacao', num_proc)
    else:
        logger.info('[LIBERACAO] %s: comprovante de deposito judicial + comando anterior de pagamento -> Bruna Liberacao', num_proc)

    return bool(_gigs('-1', '', 'Bruna Liberacao')(driver, item))


executar_liberacao_comprovante_deposito.__name__ = 'liberacao_comprovante_deposito'


_RE_VALOR_REAIS = re.compile(r'r\$\s*\d')


def _eh_execucao_provisoria_garantia_integral(texto: str) -> bool:
    """Petição que comprova garantia integral por depósito judicial (guia/comprovante anexos, valor em R$)."""
    t = re.sub(r'\s+', ' ', normalizar_texto(texto or '')).strip()
    if 'garantia integral' not in t:
        return False
    if 'deposito judicial' not in t:
        return False
    if 'anexo' not in t:
        return False
    if not _RE_VALOR_REAIS.search(t):
        return False
    return any(x in t for x in ('guia', 'comprovante', 'extrato'))


def _eh_cumprimento_provisorio_sentenca_peticao(driver, item) -> bool:
    """True quando a classe do processo é Cumprimento Provisório de Sentença (CumPrSe)."""
    try:
        from Fix.variaveis import cliente_para
        from fluxos.peticao.api.contexto_api import obter_classe_judicial_api
        client = cliente_para(driver)
        id_proc = _id_processo_peticao(driver, item)
        if not client or not id_proc:
            return False
        classe_n = normalizar_texto(obter_classe_judicial_api(client, id_proc, item=item))
        return 'cumprimento provisorio de sentenca' in classe_n or 'cumprse' in classe_n
    except Exception as e:
        logger.debug('[PROVGARANTIA] falha ao verificar classe do processo: %s', e)
        return False


def executar_provgarantia_garantia_provisoria(driver, item) -> bool:
    """Após homologação, em cumprimento provisório com garantia integral por depósito judicial,
    o feito deve aguardar o retorno dos autos principais: executa `ato_pgarantia` (modelo `to da provisoria para`)."""
    from fluxos.peticao.api.contexto_api import (
        ato_anterior_homologa_calculos_api,
        obter_classe_judicial_api,
        resolver_cliente_e_processo,
    )

    num_proc = getattr(item, 'numero_processo', '') or ''
    client, id_proc = resolver_cliente_e_processo(driver, item)
    if not client or not id_proc:
        logger.warning('[PROVGARANTIA] %s: cliente ou processo ausente -> sem acao', num_proc)
        return True

    id_doc_str = str(getattr(item, 'id_item', '') or '').strip()
    antes_de = int(id_doc_str) if id_doc_str.isdigit() else None

    classe = obter_classe_judicial_api(client, id_proc, item=item)
    classe_n = normalizar_texto(classe)
    if not ('cumprimento provisorio de sentenca' in classe_n or 'cumprse' in classe_n):
        logger.info('[PROVGARANTIA] %s: classe "%s" nao e cumprimento provisorio -> sem acao', num_proc, classe or '-')
        return True

    tem_anexo = _peticao_tem_anexo(driver, item)
    if tem_anexo is False:
        logger.info('[PROVGARANTIA] %s: peticao sem anexos (guia/comprovante) -> sem acao', num_proc)
        return True

    if not ato_anterior_homologa_calculos_api(client, id_proc, antes_de_id=antes_de, limite_atos=4):
        logger.info('[PROVGARANTIA] %s: sem homologacao de calculos anterior -> sem acao', num_proc)
        return True

    if not ato_pgarantia:
        logger.error('[PROVGARANTIA] %s: wrapper ato_pgarantia indisponivel', num_proc)
        return False

    logger.info(
        '[PROVGARANTIA] %s: homologacao + garantia integral por deposito judicial -> provgarantia (aguarda autos principais)',
        num_proc,
    )
    res = ato_pgarantia(driver)
    return bool(res[0] if isinstance(res, tuple) else res)


executar_provgarantia_garantia_provisoria.__name__ = 'provgarantia_garantia_provisoria'


_TERMOS_COMPROVANTE_CUSTAS_BLOQUEIO_ACORDO = (
    'comprovante de pagamento das custas',
    'comprovante de recolhimento de custas',
    'pagamento das custas processuais',
    'recolhimento das custas',
)


def _peticao_bloqueada_acordo_sentenca_ou_custas(driver: Any, item: Any) -> Optional[str]:
    """Espelha guarda v2.5.111 do RoboPJE: bloqueia sentença/despacho de acordo ou HTE quando
    trata de custas ou quando o último ato judicial assinado já é Sentença."""
    desc_norm = normalizar_texto(getattr(item, 'descricao', '') or '') if item is not None else ''
    if 'custas' in desc_norm:
        return 'descricao_custas'
    try:
        from fluxos.peticao.api.contexto_api import (
            extrair_texto_documento_api,
            resolver_cliente_e_processo,
            ultimo_ato_judicial_eh_sentenca_api,
        )
        client, id_proc = resolver_cliente_e_processo(driver, item)
        id_doc_str = str(getattr(item, 'id_item', '') or '').strip()
        antes_de = int(id_doc_str) if id_doc_str.isdigit() else None
        if client and id_proc:
            if ultimo_ato_judicial_eh_sentenca_api(client, id_proc, antes_de_id=antes_de):
                return 'ultimo_ato_sentenca'
            if id_doc_str:
                txt = normalizar_texto(
                    extrair_texto_documento_api(client, id_proc, id_doc_str, timeout=15, usar_ocr=False) or ''
                )
                if txt and any(t in txt for t in _TERMOS_COMPROVANTE_CUSTAS_BLOQUEIO_ACORDO):
                    return 'texto_comprovante_custas'
    except Exception as e:
        logger.debug('[ACORDO_HOM] falha na guarda sentenca/custas: %s', e)
    return None


def executar_transacao_hte(driver: Any, item: Any) -> bool:
    """Minuta Transação HTE (`ato_xphte`), bloqueando quando já houver Sentença ou se tratar de custas (v2.5.111)."""
    from fluxos.peticao.api.contexto_api import executar_wrapper_ato

    num_proc = getattr(item, 'numero_processo', '') or ''
    motivo = _peticao_bloqueada_acordo_sentenca_ou_custas(driver, item)
    if motivo:
        logger.info('[HTE] %s: bloqueado (%s) -> sem acao (ato_xphte)', num_proc, motivo)
        return True
    if ato_xphte:
        return executar_wrapper_ato(ato_xphte, driver)
    return False


executar_transacao_hte.__name__ = 'ato_xphte'


def executar_homologacao_acordo_ou_hte(driver: Any, item: Any) -> bool:
    """Minuta Sentença de homologação de acordo:
    - Bloqueia se o último ato judicial já for Sentença ou se a petição tratar de comprovante de custas (`v2.5.111`).
    - Se a classe judicial do processo for HTE -> `ato_de_hte` (Sentença, modelo 'de hte').
    - Caso contrário -> `ato_xpacopad` (Sentença, modelo 'xpacopad').
    """
    from fluxos.peticao.api.contexto_api import (
        eh_processo_hte_api,
        executar_wrapper_ato,
        resolver_cliente_e_processo,
    )

    num_proc = getattr(item, 'numero_processo', '') or ''
    motivo = _peticao_bloqueada_acordo_sentenca_ou_custas(driver, item)
    if motivo:
        logger.info('[ACORDO_HOM] %s: bloqueado (%s) -> sem acao', num_proc, motivo)
        return True

    client, id_proc = resolver_cliente_e_processo(driver, item)
    eh_hte = eh_processo_hte_api(client, id_proc, item=item)
    if eh_hte:
        logger.info('[ACORDO_HOM] %s: processo HTE -> ato_de_hte (Sentenca, modelo="de hte")', num_proc)
        if ato_de_hte:
            return executar_wrapper_ato(ato_de_hte, driver)
        return False

    logger.info('[ACORDO_HOM] %s: processo padrao -> ato_xpacopad (Sentenca, modelo="xpacopad")', num_proc)
    if ato_xpacopad:
        return executar_wrapper_ato(ato_xpacopad, driver)
    if ato_homacordo:
        return executar_wrapper_ato(ato_homacordo, driver)
    return False


executar_homologacao_acordo_ou_hte.__name__ = 'homologacao_acordo_ou_hte'


_RE_CARTOES_TERMO = re.compile(
    r'\b(?:operadoras?\s+de\s+cart(?:ao|oes)|maquininhas?|cielo|pagseguro|stone|getnet|mercado\s+pago)\b'
)
_CARTOES_TERMOS_BASE = (
    'operadoras de cartao', 'operadora de cartao', 'operadoras de cartoes',
    'maquininha', 'maquininhas', 'cielo', 'pagseguro', 'stone', 'getnet', 'mercado pago',
)
_CARTOES_VERBOS_PEDIDO = (
    'oficio', 'oficie', 'expedicao', 'expedir', 'pesquisa', 'consulta',
    'requer', 'solicita', 'pleiteia', 'pugna', 'penhora', 'bloqueio',
)
_CARTOES_EXCLUSAO_TEXTO = (
    'respostas aos oficios',
    'resposta ao oficio',
    'resposta aos oficios',
    'toma ciencia da resposta',
    'complementacao da resposta ao oficio',
    'aguarde o decurso do prazo de 30 dias',
)
_CARTOES_EXCLUSAO_DESPACHO = (
    'aguarde-se resposta ao oficio',
    'despacho com forca de oficio',
    'nao esta amparada em convenio',
)


def _eh_pedido_oficio_cartoes(texto: str) -> bool:
    """Espelha blindagem v2.5.99 (`pet_analise_cartoes`): exige operadora/maquininha no bloco de pedidos
    próximo de pedido/ofício (200c) e exclui manifestações sobre resposta de ofício já expedido."""
    if not texto:
        return False
    if any(x in texto for x in _CARTOES_EXCLUSAO_TEXTO):
        return False
    bloco_ped = _extrair_bloco_pedidos(texto)
    if not _RE_CARTOES_TERMO.search(bloco_ped):
        return False
    return any(
        _termo_proximo(bloco_ped, termo, _CARTOES_VERBOS_PEDIDO, max_dist=200)
        for termo in _CARTOES_TERMOS_BASE
        if termo in bloco_ped
    )


def executar_oficio_cartoes(driver: Any, item: Any) -> bool:
    """Minuta `ato_cartao`, bloqueando se os últimos 3 despachos já determinaram ofício às operadoras
    ou aguardar resposta (paridade RoboPJE v2.5.99)."""
    from fluxos.peticao.api.contexto_api import (
        executar_wrapper_ato,
        resolver_cliente_e_processo,
        ultimos_despachos_contem_api,
    )

    num_proc = getattr(item, 'numero_processo', '') or ''
    client, id_proc = resolver_cliente_e_processo(driver, item)
    id_doc_str = str(getattr(item, 'id_item', '') or '').strip()
    antes_de = int(id_doc_str) if id_doc_str.isdigit() else None
    if client and id_proc and ultimos_despachos_contem_api(
        client,
        id_proc,
        _CARTOES_EXCLUSAO_DESPACHO,
        antes_de_id=antes_de,
        limite=3,
    ):
        logger.info('[CARTOES] %s: despacho recente ja expediu oficio / mandou aguardar resposta -> sem acao', num_proc)
        return True
    if ato_cartao:
        return executar_wrapper_ato(ato_cartao, driver)
    return False


executar_oficio_cartoes.__name__ = 'ato_cartao'


def _eh_contestacao_idpj(texto: str, item: Any = None) -> bool:
    if not texto or not _RE_PEDIDO_IDPJ_INSTITUTO.search(texto):
        return False
    if _RE_CONTESTACAO_IDPJ.search(texto):
        return True
    if any(x in texto for x in ('contestacao', 'impugnacao', 'contestante', 'impugnante')) and 'suscitad' in texto:
        return True
    if item is not None:
        tipo_it = normalizar_texto(getattr(item, 'tipo_peticao', '') or '')
        desc_it = normalizar_texto(getattr(item, 'descricao', '') or '')
        polo_it = _polo(item)
        if polo_it != 'ativo' and any(x in (tipo_it + ' ' + desc_it) for x in ('contestacao', 'impugnacao')):
            return True
    return False


_RE_JUNTADA_JUCESP_IDPJ = re.compile(
    r'\b(?:'
    r'ficha\s+(?:cadastral|simplificada|jucesp)'
    r'|jucesp'
    r'|junta\s+comercial'
    r'|contrato\s+social'
    r'|readequa\w*\s+(?:do\s+)?polo\s+passivo'
    r'|retific\w*\s+(?:do\s+|o\s+)?polo\s+passivo'
    r'|suscitad[oa]'
    r'|atual\s+socio|socios?'
    r')\b'
)


def _eh_pedido_idpj(texto: str, item: Any = None) -> bool:
    """Identifica Pedido de IDPJ pelo núcleo semântico no bloco de pedidos
    (instituto + pretensão efetiva de instauração/inclusão de partes no polo passivo),
    excluindo contestações/impugnações de suscitados e menções meramente históricas a IDPJ anterior."""
    if not texto or _eh_contestacao_idpj(texto, item=item):
        return False
    if not _RE_PEDIDO_IDPJ_INSTITUTO.search(texto):
        return False
    bloco_ped = _extrair_bloco_pedidos(texto)
    return bool(_RE_PEDIDO_IDPJ_NUCLEO.search(bloco_ped))


def _eh_juntada_jucesp_idpj(texto: str, item: Any = None) -> bool:
    """Identifica manifestação do exequente que referencia IDPJ e junta ficha JUCESP / dados de sócio / retificação
    de polo do IDPJ no bloco de pedidos (para confirmar se despacho anterior pediu ficha simplificada e disparar IDPJ).
    Espelha v2.5.95: exige menção efetiva ao IDPJ ou JUCESP/retificação de polo no bloco de pedidos (não apenas histórico)
    e não intercepta petições que pedem pesquisas patrimoniais (CCS/INFOJUD/SISBAJUD/etc.)."""
    if not texto or _eh_contestacao_idpj(texto, item=item):
        return False
    if not _RE_PEDIDO_IDPJ_INSTITUTO.search(texto):
        return False
    from fluxos.peticao.auditoria_pesquisas import extrair_pesquisas_pedidas
    if extrair_pesquisas_pedidas(texto):
        return False
    bloco_ped = _extrair_bloco_pedidos(texto)
    if not (_RE_PEDIDO_IDPJ_INSTITUTO.search(bloco_ped) or re.search(r'\b(?:ficha\s+(?:cadastral|simplificada|jucesp)|jucesp|junta\s+comercial|contrato\s+social|readequa\w*\s+(?:do\s+)?polo\s+passivo|retific\w*\s+(?:do\s+|o\s+)?polo\s+passivo)\b', bloco_ped)):
        return False
    return bool(_RE_JUNTADA_JUCESP_IDPJ.search(bloco_ped))


def _peticao_tem_anexo(driver, item) -> Optional[bool]:
    """Verifica via API do PJe se a peticao possui anexos.
    Retorna True (tem anexo), False (confirmado sem anexo) ou None (indeterminado).
    """
    if item is None:
        return None
    id_doc = str(getattr(item, 'id_item', '') or '').strip()
    if not id_doc:
        return None
    try:
        from Fix.variaveis import cliente_para
    except Exception:
        return None

    client = cliente_para(driver)
    if not client:
        return None

    id_proc = str(getattr(item, 'id_processo', '') or '').strip()
    if not id_proc:
        m_url = re.search(r'/processo/(\d+)/', getattr(driver, 'current_url', '') or '')
        if m_url:
            id_proc = m_url.group(1)
    if not id_proc:
        return None

    consultou_alguma = False
    try:
        doc = client.documento_por_id(id_proc, id_doc, incluirAssinatura=False, incluirAnexos=True)
        if isinstance(doc, dict):
            consultou_alguma = True
            anexos = doc.get('anexos')
            if isinstance(anexos, list) and len(anexos) > 0:
                return True
    except Exception as e:
        logger.debug('[PET_IDPJ] Falha ao consultar anexos via documento_por_id (doc=%s): %s', id_doc, e)

    try:
        tl = client.timeline(id_proc, buscarDocumentos=True, buscarMovimentos=False)
        if isinstance(tl, list):
            consultou_alguma = True
            for d in tl:
                if not isinstance(d, dict):
                    continue
                did = str(d.get('id') or d.get('idDocumento') or '').strip()
                if did == id_doc:
                    anexos_tl = d.get('anexos')
                    if isinstance(anexos_tl, list) and len(anexos_tl) > 0:
                        return True
                pai = str(d.get('idDocumentoPai') or '').strip()
                if pai == id_doc:
                    return True
    except Exception as e:
        logger.debug('[PET_IDPJ] Falha ao consultar anexos via timeline (doc=%s): %s', id_doc, e)

    return False if consultou_alguma else None


def executar_pedido_idpj_ou_jucesp(driver, item) -> bool:
    """Regra Pedido de IDPJ: se a peticao vier sem anexo, desvia para ato_jucesp; senao, executa ato_idpjgeral."""
    tem_anexo = _peticao_tem_anexo(driver, item)
    id_doc = str(getattr(item, 'id_item', '') or '-')
    if tem_anexo is False:
        logger.info('[PET_IDPJ] Peticao sem anexo (doc=%s) -> desviando para ato_jucesp', id_doc)
        if ato_jucesp:
            res = ato_jucesp(driver)
            return bool(res[0] if isinstance(res, tuple) else res)
        return False
    logger.info('[PET_IDPJ] Peticao com anexo=%s (doc=%s) -> executando ato_idpjgeral', tem_anexo, id_doc)
    if ato_idpjgeral:
        res = ato_idpjgeral(driver)
        return bool(res[0] if isinstance(res, tuple) else res)
    return False


executar_pedido_idpj_ou_jucesp.__name__ = 'pedido_idpj_ou_jucesp'


def executar_juntada_jucesp_idpj(driver, item) -> bool:
    """Confirma via API se despacho anterior (até 3 últimos) determinou juntada de ficha simplificada/JUCESP
    ou readequação do IDPJ; se sim, executa o fluxo de IDPJ (ato_idpjgeral / ato_jucesp)."""
    from fluxos.peticao.api.contexto_api import (
        despacho_anterior_pede_ficha_jucesp_api,
        resolver_cliente_e_processo,
    )

    client, id_proc = resolver_cliente_e_processo(driver, item)
    if not client or not id_proc:
        logger.info('[PET_IDPJ_JUCESP] Cliente/processo indisponivel -> pulando')
        return False
    if not despacho_anterior_pede_ficha_jucesp_api(client, id_proc, max_atos=3):
        logger.info('[PET_IDPJ_JUCESP] Nenhum despacho anterior pedindo ficha simplificada/JUCESP -> pulando')
        return False
    logger.info('[PET_IDPJ_JUCESP] Despacho anterior pediu ficha JUCESP/simplificada -> executando IDPJ')
    return executar_pedido_idpj_ou_jucesp(driver, item)


executar_juntada_jucesp_idpj.__name__ = 'juntada_jucesp_idpj'


_RE_MOV_IMPROCEDENTE = re.compile(
    r'\bjulgad[oa]s?(?:\s*\(\s*s\s*\))?\s+improcedentes?(?:\s*\(\s*s\s*\))?\b'
)
_RE_MOV_PROCEDENTE = re.compile(
    r'\bjulgad[oa]s?(?:\s*\(\s*s\s*\))?\s+(?:parcialmente\s+)?procedentes?(?:\s*\(\s*s\s*\))?(?:\s+em\s+parte)?\b'
)


def _normalizar_polo_ro(valor: Any) -> str:
    n = normalizar_texto(str(valor or ''))
    if n in ('a', 'ativo', 'autor', 'reclamante', 'exequente'):
        return 'ativo'
    if n in ('p', 'passivo', 'reu', 'reclamada', 'reclamado', 'executado', 'executada'):
        return 'passivo'
    return n


def _eh_reclamada_elegivel_ro(parte_dict: dict) -> bool:
    """Reclamada elegivel para contagem de RO: possui advogado/representante OU e PJDP (procuradoria)."""
    if not isinstance(parte_dict, dict):
        return False
    if parte_dict.get('procuradoria'):
        return True
    reps = parte_dict.get('representantes') or parte_dict.get('representante') or parte_dict.get('procuradores') or []
    return bool(reps)


_SUFIXOS_EMPRESA_RO = frozenset({
    'ltda', 'sa', 's', 'a', 'eireli', 'me', 'epp', 'ss', 'cia', 'companhia',
    'em', 'recuperacao', 'judicial', 'massa', 'falida', 'sociedade', 'anonima',
    'limitada', 'de', 'da', 'do', 'dos', 'das', 'e', 'com', 'para',
})


def _nucleo_nome_reclamada(nome_norm: str) -> str:
    tokens = [t for t in re.split(r'[^a-z0-9]+', nome_norm) if t and t not in _SUFIXOS_EMPRESA_RO]
    if not tokens:
        return nome_norm
    return ' '.join(tokens[:3])


def _extrair_primeira_pagina_doc_api(client, id_proc: str, id_doc: str) -> str:
    """Extrai o texto apenas da primeira pagina de um documento via API (PDF ou HTML)."""
    from fluxos.peticao.api.contexto_api import extrair_texto_documento_api
    return extrair_texto_documento_api(client, id_proc, id_doc, apenas_primeira_pagina=True, timeout=20) or ''


def _reclamadas_mencionadas_primeira_pagina(texto_p1: str, candidatas: set[str]) -> set[str]:
    """Identifica na 1a pagina do recurso quais das reclamadas candidatas constam como recorrentes."""
    if not texto_p1 or not candidatas:
        return set()
    p1_norm = re.sub(r'\s+', ' ', normalizar_texto(texto_p1)).strip()
    if not p1_norm:
        return set()

    # Prioriza o trecho de qualificacao da(s) recorrente(s) antes de "que lhe move" / "em face de" / "movida por"
    m_sep = re.search(
        r'\b(?:que\s+lhe\s+move|que\s+move|movid[ao]\s+por|propost[ao]\s+por|em\s+face\s+de|nos\s+autos\s+da\s+reclamacao)\b',
        p1_norm,
    )
    trecho_qualif = p1_norm[:m_sep.start()].strip() if m_sep and m_sep.start() >= 40 else p1_norm

    def _buscar_em(trecho: str) -> set[str]:
        encontradas: set[str] = set()
        for nome_r in candidatas:
            if nome_r in trecho:
                encontradas.add(nome_r)
                continue
            nucleo = _nucleo_nome_reclamada(nome_r)
            if len(nucleo) >= 5 and nucleo in trecho:
                encontradas.add(nome_r)
        return encontradas

    achadas = _buscar_em(trecho_qualif)
    if achadas:
        return achadas
    return _buscar_em(p1_norm)


def _expediente_esta_vencido(exp: dict, hoje_iso: str) -> bool:
    if not isinstance(exp, dict):
        return False
    if exp.get('fechado') is True or exp.get('prazoVencido') is True:
        return True
    if exp.get('prazoVencido') is False:
        return False
    for campo in ('prazoLegal', 'dataPrazoLegal', 'dataFinalPrazo', 'dataPrazo'):
        val = str(exp.get(campo) or '').strip()
        if len(val) >= 10 and re.match(r'^\d{4}-\d{2}-\d{2}', val):
            return val[:10] < hoje_iso
    return False


def _prazos_expedientes_sentenca_vencidos_api(client, id_proc: str, tl: list) -> bool:
    """Retorna True se houver expedientes de sentenca no processo e TODOS estiverem com prazo vencido/fechado."""
    if not client or not id_proc:
        return False
    try:
        expedientes = client.expedientes_processo(id_proc) or []
    except Exception as e:
        logger.debug('[PET_RO] Falha ao consultar expedientes proc=%s: %s', id_proc, e)
        return False
    if not expedientes:
        return False

    # Identifica IDs de documentos de sentenca na timeline (priorizando a sentenca mais recente)
    sentenca_ids: list[str] = []
    for entry in tl or []:
        if not isinstance(entry, dict):
            continue
        tipo_doc = normalizar_texto(
            str(entry.get('tipo') or entry.get('tipoDocumento') or entry.get('nomeTipoDocumento') or entry.get('titulo') or '')
        )
        if 'sentenca' in tipo_doc:
            did = str(entry.get('id') or entry.get('idDocumento') or '').strip()
            if did:
                sentenca_ids.append(did)

    exps_ativos = [e for e in expedientes if isinstance(e, dict) and not e.get('cancelado')]
    exps_sentenca: list[dict] = []

    if sentenca_ids:
        # 1) Expedientes vinculados a sentenca mais recente
        id_sent_mais_recente = sentenca_ids[0]
        exps_sentenca = [
            e for e in exps_ativos
            if str(e.get('idDocumento') or e.get('idDocumentoExpediente') or '').strip() == id_sent_mais_recente
        ]
        # 2) Se nenhum bateu na mais recente, tenta qualquer sentenca da timeline
        if not exps_sentenca and len(sentenca_ids) > 1:
            set_sent = set(sentenca_ids)
            exps_sentenca = [
                e for e in exps_ativos
                if str(e.get('idDocumento') or e.get('idDocumentoExpediente') or '').strip() in set_sent
            ]

    # 3) Fallback por texto/titulo do proprio expediente (caso idDocumento aponte para intimacao de sentenca)
    if not exps_sentenca:
        for e in exps_ativos:
            txt_exp = normalizar_texto(
                ' '.join(
                    str(e.get(k) or '')
                    for k in ('tipoExpediente', 'descricao', 'titulo', 'nomeDocumento', 'tipoDocumento')
                )
            )
            if 'sentenca' in txt_exp:
                exps_sentenca.append(e)

    if not exps_sentenca:
        return False

    from datetime import date
    hoje_iso = date.today().isoformat()
    todos_vencidos = all(_expediente_esta_vencido(e, hoje_iso) for e in exps_sentenca)
    logger.info(
        '[PET_RO] Expedientes de sentenca proc=%s: total=%d todos_vencidos=%s',
        id_proc,
        len(exps_sentenca),
        todos_vencidos,
    )
    return todos_vencidos


def _decidir_recurso_ordinario(
    *,
    movimento_improcedente: bool,
    polo_atual: str,
    tem_ro_rte: bool,
    tem_ro_rda: bool,
    reclamadas_elegiveis: set[str],
    reclamadas_recorreram: set[str],
    prazos_sentenca_vencidos: bool = False,
) -> str:
    """Decide a acao para Recurso Ordinario em Conhecimento:
    - 'ato_ro_rte': movimento julgado(s) improcedente(s) + recurso do reclamante
    - 'ato_ro_ambas': sem improcedente + recurso do reclamante + recurso de TODAS as reclamadas com adv/PJDP
    - Se prazos_sentenca_vencidos=True (mesmo faltando recurso):
        - tem_ro_rte e tem_ro_rda -> 'ato_ro_ambas'
        - apenas tem_ro_rte -> 'ato_ro_rte'
        - apenas tem_ro_rda -> 'ato_ro_rda'
    - 'apagar': demais casos (prazos em aberto e faltando recurso)
    """
    if movimento_improcedente and (polo_atual == 'ativo' or tem_ro_rte):
        return 'ato_ro_rte'
    if (
        tem_ro_rte
        and tem_ro_rda
        and len(reclamadas_elegiveis) > 0
        and reclamadas_elegiveis.issubset(reclamadas_recorreram)
    ):
        return 'ato_ro_ambas'
    if prazos_sentenca_vencidos:
        if tem_ro_rte and tem_ro_rda:
            return 'ato_ro_ambas'
        if tem_ro_rte:
            return 'ato_ro_rte'
        if tem_ro_rda:
            return 'ato_ro_rda'
    return 'apagar'


def _coletar_contexto_ro_api(driver, item) -> Optional[dict]:
    """Coleta via API do PJe: movimento de improcedencia, reclamadas com adv/PJDP e ROs na timeline."""
    try:
        from Fix.variaveis import cliente_para
    except Exception:
        return None

    client = cliente_para(driver)
    if not client:
        return None

    id_proc = str(getattr(item, 'id_processo', '') or '').strip()
    if not id_proc:
        m_url = re.search(r'/processo/(\d+)/', getattr(driver, 'current_url', '') or '')
        if m_url:
            id_proc = m_url.group(1)
    if not id_proc:
        return None

    try:
        partes_raw = client.partes(id_proc) or {}
    except Exception as e:
        logger.warning('[PET_RO] Falha ao consultar partes proc=%s: %s', id_proc, e)
        return None

    try:
        tl = client.timeline(id_proc, buscarDocumentos=True, buscarMovimentos=True) or []
    except Exception as e:
        logger.warning('[PET_RO] Falha ao consultar timeline proc=%s: %s', id_proc, e)
        return None

    passivos = []
    if isinstance(partes_raw, dict):
        passivos = partes_raw.get('PASSIVO') or partes_raw.get('passivo') or partes_raw.get('reu') or []
    elif isinstance(partes_raw, list):
        passivos = [
            p for p in partes_raw
            if isinstance(p, dict) and _normalizar_polo_ro(p.get('polo') or p.get('tipoPolo') or p.get('tipo')) == 'passivo'
        ]

    # Mapa de reclamadas elegiveis (com adv ou PJDP) -> nomes/ids de seus representantes
    reclamadas_elegiveis: set[str] = set()
    reps_por_reclamada: dict[str, set[str]] = {}
    for p in passivos:
        if not _eh_reclamada_elegivel_ro(p):
            continue
        nome_r = normalizar_texto(str(p.get('nome') or p.get('nomeParte') or '')).strip()
        if not nome_r:
            continue
        reclamadas_elegiveis.add(nome_r)
        chaves_rep: set[str] = {nome_r}
        proc_obj = p.get('procuradoria')
        if isinstance(proc_obj, dict):
            n_proc = normalizar_texto(str(proc_obj.get('nome') or proc_obj.get('descricao') or '')).strip()
            if n_proc:
                chaves_rep.add(n_proc)
        reps = p.get('representantes') or p.get('representante') or p.get('procuradores') or []
        for r in reps if isinstance(reps, list) else []:
            if isinstance(r, dict):
                rn = normalizar_texto(str(r.get('nome') or r.get('nomeParte') or r.get('nomePessoa') or '')).strip()
                if rn:
                    chaves_rep.add(rn)
                rid = str(r.get('idUsuario') or r.get('idPessoa') or r.get('id') or '').strip()
                if rid:
                    chaves_rep.add(f'id:{rid}')
        reps_por_reclamada[nome_r] = chaves_rep

    # Verifica movimento processual de julgamento (mais recente na timeline)
    movimento_improcedente = False
    for entry in tl:
        if not isinstance(entry, dict):
            continue
        txt_mov = normalizar_texto(
            ' '.join(
                str(entry.get(k) or '')
                for k in ('titulo', 'descricao', 'nome', 'tipo', 'nomeMovimento')
            )
        )
        if _RE_MOV_IMPROCEDENTE.search(txt_mov):
            movimento_improcedente = True
            break
        if _RE_MOV_PROCEDENTE.search(txt_mov):
            movimento_improcedente = False
            break

    def _atribuir_reclamadas(nome_parte_ro: str, nome_usuario_ro: str, id_usuario_ro: str, id_doc_ro: str = '') -> set[str]:
        if len(reclamadas_elegiveis) == 1:
            return set(reclamadas_elegiveis)

        np_norm = normalizar_texto(nome_parte_ro).strip()
        nu_norm = normalizar_texto(nome_usuario_ro).strip()
        id_tok = f'id:{id_usuario_ro.strip()}' if id_usuario_ro.strip() else ''

        # 1) Verifica quais reclamadas elegiveis tem este advogado/representante
        candidatas_adv: set[str] = set()
        for nome_r, chaves in reps_por_reclamada.items():
            if id_tok and id_tok in chaves:
                candidatas_adv.add(nome_r)
            elif nu_norm and any(
                nu_norm == c or (len(c) >= 5 and (nu_norm in c or c in nu_norm))
                for c in chaves
                if not c.startswith('id:') and c != nome_r
            ):
                candidatas_adv.add(nome_r)

        # 2) Se o mesmo advogado representa mais de uma reclamada elegivel,
        #    analisa textualmente a 1a pagina do RO para saber quais reclamadas recorrem nesta peca
        if len(candidatas_adv) > 1 and id_doc_ro:
            texto_p1 = _extrair_primeira_pagina_doc_api(client, id_proc, id_doc_ro)
            mencionadas = _reclamadas_mencionadas_primeira_pagina(texto_p1, candidatas_adv)
            if mencionadas:
                logger.info(
                    '[PET_RO] Advogado comum (%d reclamadas) | doc=%s | 1a pagina identificou: %s',
                    len(candidatas_adv),
                    id_doc_ro,
                    sorted(mencionadas),
                )
                return mencionadas

        # 3) Match direto pelo nome da parte da peticao
        if np_norm:
            por_parte = {
                nome_r for nome_r in reclamadas_elegiveis
                if np_norm == nome_r or np_norm in nome_r or nome_r in np_norm
            }
            if por_parte:
                return por_parte

        # 4) Se apenas 1 reclamada elegivel corresponde ao advogado, retorna ela
        if len(candidatas_adv) == 1:
            return candidatas_adv

        return set()

    polo_atual = _normalizar_polo_ro(getattr(item, 'polo', '') or getattr(item, 'tipo_polo', ''))
    tem_ro_rte = polo_atual == 'ativo'
    tem_ro_rda = polo_atual == 'passivo'
    reclamadas_recorreram: set[str] = set()

    if polo_atual == 'passivo':
        reclamadas_recorreram.update(
            _atribuir_reclamadas(
                str(getattr(item, 'parte', '') or ''),
                str(getattr(item, 'nome_usuario', '') or ''),
                str(getattr(item, 'id_usuario', '') or ''),
                str(getattr(item, 'id_item', '') or ''),
            )
        )

    for entry in tl:
        if not isinstance(entry, dict):
            continue
        # Considera todas as pecas de Recurso Ordinario na timeline (antes OU depois da peticao analisada),
        # excluindo contrarrazoes/contraminuta.
        rotulo_doc = normalizar_texto(
            ' '.join(
                str(entry.get(k) or '')
                for k in ('tipo', 'tipoDocumento', 'nomeTipoDocumento', 'titulo', 'descricao')
            )
        )
        if 'recurso ordinario' not in rotulo_doc:
            continue
        if any(ex in rotulo_doc for ex in ('contrarrazoes', 'contra-razoes', 'contra razoes', 'contraminuta')):
            continue
        p_doc = _normalizar_polo_ro(entry.get('tipoPolo') or entry.get('polo'))
        if p_doc == 'ativo':
            tem_ro_rte = True
        elif p_doc == 'passivo':
            tem_ro_rda = True
            id_doc_ro = str(entry.get('id') or entry.get('idDocumento') or '').strip()
            nome_u = str(
                entry.get('nomeUsuario')
                or entry.get('nomeSignatario')
                or entry.get('usuarioJuntada')
                or entry.get('nomeResponsavel')
                or ''
            )
            id_u = str(entry.get('idUsuario') or entry.get('idSignatario') or entry.get('idUsuarioDocumento') or '')
            nome_p = str(entry.get('nomeParte') or entry.get('parte') or '')
            if not nome_u and not nome_p and len(reclamadas_elegiveis) > 1 and id_doc_ro:
                try:
                    det = client.documento_por_id(id_proc, id_doc_ro, incluirAssinatura=True) or {}
                    nome_u = str(det.get('nomeUsuario') or det.get('nomeSignatario') or '')
                    if not nome_u and isinstance(det.get('signatarios'), list) and det['signatarios']:
                        s0 = det['signatarios'][0]
                        if isinstance(s0, dict):
                            nome_u = str(s0.get('nome') or '')
                except Exception:
                    pass
            reclamadas_recorreram.update(_atribuir_reclamadas(nome_p, nome_u, id_u, id_doc_ro))

    prazos_sentenca_vencidos = _prazos_expedientes_sentenca_vencidos_api(client, id_proc, tl)

    return {
        'movimento_improcedente': movimento_improcedente,
        'polo_atual': polo_atual,
        'tem_ro_rte': tem_ro_rte,
        'tem_ro_rda': tem_ro_rda,
        'reclamadas_elegiveis': reclamadas_elegiveis,
        'reclamadas_recorreram': reclamadas_recorreram,
        'prazos_sentenca_vencidos': prazos_sentenca_vencidos,
    }


def executar_recurso_ordinario(driver, item) -> bool:
    """Avalia partes (advogado/PJDP), resultado na timeline e prazos de expedientes via API antes de decidir ato de RO ou apagar."""
    ctx = _coletar_contexto_ro_api(driver, item)
    if ctx is None:
        logger.warning('[PET_RO] Contexto API indisponivel para %s -> sem acao', getattr(item, 'numero_processo', '-'))
        return False

    decisao = _decidir_recurso_ordinario(**ctx)
    logger.info(
        '[PET_RO] %s | improcedente=%s polo=%s ro_rte=%s ro_rda=%s elegiveis=%d recorreram=%d prazos_sent_venc=%s -> %s',
        getattr(item, 'numero_processo', '-'),
        ctx['movimento_improcedente'],
        ctx['polo_atual'],
        ctx['tem_ro_rte'],
        ctx['tem_ro_rda'],
        len(ctx['reclamadas_elegiveis']),
        len(ctx['reclamadas_recorreram']),
        ctx['prazos_sentenca_vencidos'],
        decisao,
    )
    if decisao == 'ato_ro_rte':
        if ato_ro_rte:
            res = ato_ro_rte(driver)
            return bool(res[0] if isinstance(res, tuple) else res)
        return False
    if decisao == 'ato_ro_rda':
        if ato_ro_rda:
            res = ato_ro_rda(driver)
            return bool(res[0] if isinstance(res, tuple) else res)
        return False
    if decisao == 'ato_ro_ambas':
        if ato_ro_ambas:
            res = ato_ro_ambas(driver)
            return bool(res[0] if isinstance(res, tuple) else res)
        return False
    logger.info("[RO] %s -> separado como apagar (sem marcar GIGS)", getattr(item, 'numero_processo', ''))
    return True


executar_recurso_ordinario.__name__ = 'recurso_ordinario_api'


def _eh_justificativa_ausencia(texto: str, item: Any = None) -> bool:
    """Identifica pedido real de justificativa de ausência à audiência / reconsideração de arquivamento
    (evita falso positivo com 'atestado médico' citado em manifestações sobre perícia médica)."""
    if not texto:
        return False
    if _RE_MANIF_ESCL_PERICIAIS_TEXTO.search(texto):
        return False
    if _RE_JUSTIF_AUSENCIA_DIRETA.search(texto):
        return True
    if 'atestado medico' in texto and any(t in texto for t in _TERMOS_CTX_AUSENCIA_AUD):
        return True
    return False


def executar_justificativa_ausencia(driver: Any, item: Any) -> bool:
    """Em Conhecimento, só minuta `ato_justif_aus` se houver Ata de Audiência anterior na timeline
    em que conste arquivamento."""
    from fluxos.peticao.api.contexto_api import (
        ata_anterior_tem_arquivamento_api,
        executar_wrapper_ato,
        resolver_cliente_e_processo,
    )

    num_proc = getattr(item, 'numero_processo', '') or ''
    id_doc_str = str(getattr(item, 'id_item', '') or '').strip()
    antes_de = int(id_doc_str) if id_doc_str.isdigit() else None

    client, id_proc = resolver_cliente_e_processo(driver, item)
    tem_arq = (
        ata_anterior_tem_arquivamento_api(client, id_proc, antes_de_id=antes_de, limite_atas=3)
        if (client and id_proc)
        else False
    )
    if not tem_arq:
        logger.info('[JUSTIF_AUS] %s: nenhuma ata de audiencia com arquivamento -> sem acao automatica', num_proc)
        return True

    logger.info('[JUSTIF_AUS] %s: ata de audiencia com arquivamento confirmada -> ato_justif_aus', num_proc)
    if ato_justif_aus:
        return executar_wrapper_ato(ato_justif_aus, driver)
    return False


executar_justificativa_ausencia.__name__ = 'justificativa_ausencia'


def _eh_replica_ou_razoes_finais_texto(texto: str, item: Any = None) -> bool:
    """Identifica peças que são Réplica / Impugnação à defesa ou Razões Finais / Memoriais
    protocoladas com tipo genérico (ex.: Manifestação, Impugnação) em Conhecimento."""
    if not texto:
        return False
    if item is not None and getattr(item, 'eh_perito', False):
        return False
    if _RE_REPLICA_RAZOES_EXCLUSAO.search(texto):
        return False
    return bool(_RE_REPLICA_OU_RAZOES_FINAIS_NUCLEO.search(texto))


def executar_replica_ou_razoes_finais_apagar(driver: Any, item: Any) -> bool:
    """Em Conhecimento, confirma existência de Ata de Audiência anterior designando julgamento
    e trata a peça (Réplica/Impugnação à defesa/Razões Finais) como apagar (sem ação)."""
    from fluxos.peticao.api.contexto_api import (
        ata_anterior_designa_julgamento_api,
        resolver_cliente_e_processo,
    )

    num_proc = getattr(item, 'numero_processo', '') or ''
    id_doc_str = str(getattr(item, 'id_item', '') or '').strip()
    antes_de = int(id_doc_str) if id_doc_str.isdigit() else None

    client, id_proc = resolver_cliente_e_processo(driver, item)
    tem_ata_julg = (
        ata_anterior_designa_julgamento_api(client, id_proc, antes_de_id=antes_de, limite_atas=3)
        if (client and id_proc)
        else False
    )
    if tem_ata_julg:
        logger.info('[PET_ANALISE] %s: replica/razoes finais em Conhecimento + ata designando julgamento -> apagar (sem acao)', num_proc)
    else:
        logger.info('[PET_ANALISE] %s: replica/razoes finais sem ata designando julgamento -> sem acao automatica', num_proc)
    return True


executar_replica_ou_razoes_finais_apagar.__name__ = 'replica_ou_razoes_finais_apagar'


def executar_contrarrazoes_conhecimento(driver: Any, item: Any = None) -> bool:
    """Regra de Contrarrazões em Conhecimento:
    - Exige sentença + decisão anterior de admissibilidade de RO (rcte / rcda / ambas).
    - Se todas as partes exigidas (reclamante e/ou todas as reclamadas com adv + PJDP)
      já apresentaram contrarrazões após a admissibilidade -> executa Remessa 2º Grau via API
      (cancela audiências marcadas + fecha expedientes abertos + movimenta para Remeter ao 2o Grau).
    - Caso contrário -> apagar (skip sem ação).
    """
    from fluxos.peticao.api.contexto_api import (
        avaliar_contrarrazoes_ro_api,
        criar_contexto_api,
        preparar_remessa_segundo_grau_api,
    )

    client, id_proc = criar_contexto_api(driver, item)
    if not client or not id_proc:
        logger.warning("[PET][CONTRARRAZOES] Sem contexto API para avaliar contrarrazões.")
        return True

    id_doc_raw = getattr(item, 'id_documento', None) or getattr(item, 'id_doc', None)
    id_doc_int = int(id_doc_raw) if id_doc_raw and str(id_doc_raw).isdigit() else None
    polo_atual = _polo(item) if item is not None else ''
    autor_atual = str(getattr(item, 'autor', '') or getattr(item, 'assinante', '') or '')

    av = avaliar_contrarrazoes_ro_api(
        client,
        id_proc,
        id_doc_atual=id_doc_int,
        polo_atual=polo_atual,
        autor_atual=autor_atual,
    )
    acao = av.get('acao', 'ignorar')
    logger.info(
        "[PET][CONTRARRAZOES] proc=%s acao=%s ro=%s cr_rcte=%s rcdas=%s/%s motivo=%s",
        id_proc, acao, av.get('tipo_ro'), av.get('tem_cr_rcte'),
        av.get('reus_com_cr'), av.get('total_reus_habilitados'), av.get('motivo'),
    )
    if acao == 'remeter_2_grau':
        res = preparar_remessa_segundo_grau_api(client, id_proc, driver=driver)
        logger.info("[PET][CONTRARRAZOES] Remessa 2º Grau proc=%s resultado=%s", id_proc, res)
        return bool(res.get('ok'))
    return True


executar_contrarrazoes_conhecimento.__name__ = 'contrarrazoes_conhecimento'


_EXCLUSOES_AUDITORIA_POS_INDICACAO_MEIOS = (
    'contrarrazoes',
    'embargos a execucao',
    'agravo de peticao',
    'homologacao de acordo',
    'extincao da execucao',
    'comprovante de recolhimento de custas',
    'deposito judicial',
    'renuncia de mandato',
    'renuncia ao mandato',
    'contestacao ao idpj',
)


def _tentar_roteador_descricao_analise(
    texto: str,
    fase: str,
    polo: str,
    eh_reclamante: bool,
    eh_perito: bool,
    item: Any = None,
    driver: Any = None,
):
    """Camada 1.5 (Ponto 1): usa `item.descricao` para priorizar o núcleo semântico confirmado
    pelo texto cru antes da cascata linear cega de `_detectar_acao_analise`.
    Retorna `(acao_encontrada, familias_afastadas)`."""
    from fluxos.peticao.roteador_descricao import diagnosticar_nucleos_descricao

    desc_raw = getattr(item, 'descricao', '') if item is not None else ''
    if not desc_raw or eh_perito:
        return None, frozenset()

    diag = diagnosticar_nucleos_descricao(desc_raw, fase=fase, texto=texto)
    if not diag.nucleos:
        return None, frozenset()

    em_exec = 'execucao' in fase
    em_liq = 'liquidacao' in fase
    em_conh = 'conhecimento' in fase

    for nuc in diag.nucleos:
        nid = nuc.id
        if nid == 'acordo_descumprimento':
            if _eh_pedido_descumprimento_acordo(texto) or any(
                k in texto for k in ('descumprimento', 'inadimplemento', 'multa estipulada', 'execucao da multa', 'cobranca da multa', 'em atraso')
            ):
                if any(k in texto for k in ('atraso infimo', 'demora insignificante', 'atraso inferior a 5')) or bool(
                    re.search(r'atraso\s+de\s+(?:[1-4]|um|dois|tres|quatro)\s+dias?', texto)
                ):
                    if ato_xpatr5:
                        logger.info('[ROTEADOR_DESC] nucleo=%s -> ato_xpatr5', nid)
                        return (_w(ato_xpatr5),), diag.familias_afastadas
                logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_acordo_descump_ou_iniciar_exec', nid)
                return (executar_acordo_descump_ou_iniciar_exec,), diag.familias_afastadas

        elif nid == 'custas_acordo':
            if (em_liq or em_exec or em_conh) and _eh_juntada_custas(texto, item=item):
                logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_custas_exti_acordo', nid)
                return (executar_custas_exti_acordo,), diag.familias_afastadas

        elif nid == 'acordo_quitacao':
            if (em_exec or em_liq) and _eh_comprovante_direto_acordo(texto, item=item):
                logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_comprovante_acordo_exti', nid)
                return (executar_comprovante_acordo_exti,), diag.familias_afastadas

        elif nid == 'acordo_homologacao':
            desc_n = normalizar_texto(desc_raw)
            if 'custas' not in desc_n and not any(t in texto for t in _TERMOS_COMPROVANTE_CUSTAS_BLOQUEIO_ACORDO):
                if any(k in desc_n or k in texto for k in ('transacao extrajudicial', 'acordo extrajudicial')) and ato_xphte:
                    logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_transacao_hte', nid)
                    return (executar_transacao_hte,), diag.familias_afastadas
                if em_exec and 'acordo parcial' in (desc_n + ' ' + texto) and ato_xpacopar:
                    logger.info('[ROTEADOR_DESC] nucleo=%s -> ato_xpacopar', nid)
                    return (_w(ato_xpacopar),), diag.familias_afastadas
                logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_homologacao_acordo_ou_hte', nid)
                return (executar_homologacao_acordo_ou_hte,), diag.familias_afastadas

        elif nid == 'deposito_liberacao':
            if em_exec and _eh_execucao_provisoria_garantia_integral(texto):
                if driver is None or _eh_cumprimento_provisorio_sentenca_peticao(driver, item):
                    logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_provgarantia_garantia_provisoria', nid)
                    return (executar_provgarantia_garantia_provisoria,), diag.familias_afastadas
            if (em_exec or em_liq) and _eh_comprovante_deposito_judicial_liberacao(texto, item=item):
                logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_liberacao_comprovante_deposito', nid)
                return (executar_liberacao_comprovante_deposito,), diag.familias_afastadas

        elif nid == 'idpj_contestacao':
            if em_exec and _eh_contestacao_idpj(texto, item=item) and ato_cont_idpj:
                logger.info('[ROTEADOR_DESC] nucleo=%s -> ato_cont_idpj', nid)
                return (_w(ato_cont_idpj),), diag.familias_afastadas

        elif nid == 'idpj_pedido':
            if em_exec and eh_reclamante and _eh_pedido_idpj(texto, item=item):
                logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_pedido_idpj_ou_jucesp', nid)
                return (executar_pedido_idpj_ou_jucesp,), diag.familias_afastadas
            if em_exec and eh_reclamante and _eh_juntada_jucesp_idpj(texto, item=item):
                logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_juntada_jucesp_idpj', nid)
                return (executar_juntada_jucesp_idpj,), diag.familias_afastadas

        elif nid == 'auditoria_pesquisas':
            if em_exec and eh_reclamante:
                if _eh_pedido_teimosinha(texto):
                    logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_teimosinha_ou_menos1ano', nid)
                    return (executar_teimosinha_ou_menos1ano,), diag.familias_afastadas
                from fluxos.peticao.auditoria_pesquisas import (
                    eh_pedido_bloqueio_chave_pix_sisbajud,
                    executar_pesquisa_patrimonial_auditada,
                    extrair_pedido_penhora_veiculo,
                    extrair_pesquisas_pedidas,
                )
                if (
                    extrair_pesquisas_pedidas(texto, modo_contextual=True)
                    or eh_pedido_bloqueio_chave_pix_sisbajud(texto)
                    or extrair_pedido_penhora_veiculo(texto)[0]
                ):
                    logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_pesquisa_patrimonial_auditada', nid)
                    return (executar_pesquisa_patrimonial_auditada,), diag.familias_afastadas

        elif nid == 'calculos_impugnacao':
            if (em_liq or em_exec) and polo != 'ativo' and _eh_impugnacao_calculos_liq(texto, item=item):
                logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_impugnacao_calculos_liq', nid)
                return (executar_impugnacao_calculos_liq,), diag.familias_afastadas

        elif nid == 'calculos_apresentacao':
            if (em_liq or em_exec) and _eh_apresentacao_calculos_contexto(texto, item=item):
                if polo == 'passivo' and ato_concor:
                    logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_calculos_passivo', nid)
                    return (executar_calculos_passivo,), diag.familias_afastadas
                if contesta_calc:
                    logger.info('[ROTEADOR_DESC] nucleo=%s -> _executar_contesta_calc_ctx', nid)
                    return (_executar_contesta_calc_ctx,), diag.familias_afastadas
                if ato_respcalc:
                    logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_calculos_resp', nid)
                    return (executar_calculos_resp,), diag.familias_afastadas

        elif nid == 'dilacao_prazo':
            if em_exec and any(x in texto for x in ('pagamento', 'parcela')) and ato_dilacao_pgto:
                logger.info('[ROTEADOR_DESC] nucleo=%s -> ato_dilacao_pgto', nid)
                return (_w(ato_dilacao_pgto),), diag.familias_afastadas
            if any(
                x in texto
                for x in (
                    'dilacao curta', 'breve dilacao', '48 horas', '2 dias', 'dois dias', '3 dias',
                    'tres dias', 'obrigacao de fazer', 'baixa na ctps', 'retificacao da ctps', 'entrega das guias',
                )
            ) and ato_xpdil:
                logger.info('[ROTEADOR_DESC] nucleo=%s -> ato_xpdil', nid)
                return (_w(ato_xpdil),), diag.familias_afastadas
            if ato_dilacao:
                logger.info('[ROTEADOR_DESC] nucleo=%s -> ato_dilacao', nid)
                return (_w(ato_dilacao),), diag.familias_afastadas

        elif nid == 'obrigacao_fazer':
            if (em_liq or em_exec) and not re.search(r'\b(?:dilacao|prorrogacao|prazo\s+(?:suplementar|adicional))\b', texto) and ato_xpcobf:
                logger.info('[ROTEADOR_DESC] nucleo=%s -> ato_xpcobf', nid)
                return (_w(ato_xpcobf),), diag.familias_afastadas

        elif nid == 'aditamento_inicial':
            if em_conh and eh_reclamante:
                logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_aditamento_conhecimento', nid)
                return (executar_aditamento_conhecimento,), diag.familias_afastadas

        elif nid == 'justificativa_ausencia':
            if em_conh and _eh_justificativa_ausencia(texto, item=item):
                logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_justificativa_ausencia', nid)
                return (executar_justificativa_ausencia,), diag.familias_afastadas

        elif nid == 'penhora_rosto_ou_oficio':
            if em_exec:
                if _eh_comprovacao_protocolo_rosto(texto):
                    logger.info('[ROTEADOR_DESC] nucleo=%s -> ato_180 (rosto)', nid)
                    return ((_gigs('1', '', 'xs sob 6'), _w(ato_180)) if ato_180 else (_gigs('1', '', 'xs sob 6'),)), diag.familias_afastadas
                if 'penhora no rosto dos autos' in texto:
                    logger.info('[ROTEADOR_DESC] nucleo=%s -> executar_penhora_rosto_ou_sobrest', nid)
                    return (executar_penhora_rosto_ou_sobrest,), diag.familias_afastadas
                if _eh_comprovacao_protocolo_oficio_aguardar(texto) and ato_ag_oficio30:
                    logger.info('[ROTEADOR_DESC] nucleo=%s -> ato_ag_oficio30', nid)
                    return (_w(ato_ag_oficio30),), diag.familias_afastadas

    return None, diag.familias_afastadas


def _detectar_acao_analise(texto: str, dados: _Dados, item: Any = None, driver: Any = None):
    if not texto:
        return None
    texto = normalizar_texto(texto)
    fase = dados.fase() if dados else ''
    em_exec = 'execucao' in fase
    em_conh = 'conhecimento' in fase
    polo = _polo(item) if item is not None else ''
    eh_reclamante = (polo == 'ativo') if item is not None else True
    eh_perito = bool(getattr(item, 'eh_perito', False))

    if _RE_CONTRARRAZOES_PECA.search(texto) and 'interpor o presente recurso' not in texto[:1500]:
        if em_conh and 'contraminuta' not in texto[:1500]:
            return (executar_contrarrazoes_conhecimento,)
        return None
    if _RE_ESPOLIO_TERMO.search(texto) and _RE_ESPOLIO_CONTEXTO_DADOS.search(texto):
        return None
    if not eh_perito and _RE_MANIF_ESCL_PERICIAIS_TEXTO.search(texto):
        return None

    # Camada 1.5 (Ponto 1): Roteador Prioritário por Descrição
    acao_desc, familias_afastadas = _tentar_roteador_descricao_analise(
        texto, fase, polo, eh_reclamante, eh_perito, item=item, driver=driver
    )
    if acao_desc is not None:
        return acao_desc

    if any(x in texto for x in ['exames medicos', 'exames complementares', 'possa concluir o laudo']):
        return (_w(ato_exames_perito),) if ato_exames_perito else None

    if em_exec and eh_reclamante and _eh_pedido_teimosinha(texto):
        return (executar_teimosinha_ou_menos1ano,)

    if _eh_pedido_descumprimento_acordo(texto):
        if any(x in texto for x in ['atraso infimo', 'demora insignificante', 'atraso de 1 dia', 'atraso de 2 dias', 'atraso de 3 dias', 'atraso de 4 dias', 'atraso inferior a 5']):
            return (_w(ato_xpatr5),) if ato_xpatr5 else None
        return (executar_acordo_descump_ou_iniciar_exec,)

    if _RE_CONTRAMINUTA_AI.search(texto):
        return None

    if em_exec and _eh_contestacao_idpj(texto, item=item):
        return (_w(ato_cont_idpj),) if ato_cont_idpj else None

    if em_exec and eh_reclamante and _eh_pedido_idpj(texto, item=item):
        return (executar_pedido_idpj_ou_jucesp,)
    if em_exec and eh_reclamante and _eh_juntada_jucesp_idpj(texto, item=item):
        return (executar_juntada_jucesp_idpj,)

    bloco_pedidos = _extrair_bloco_pedidos(texto)
    if em_exec:
        from fluxos.peticao.auditoria_pesquisas import (
            eh_pedido_bloqueio_chave_pix_sisbajud,
            executar_pesquisa_patrimonial_auditada,
            extrair_pesquisas_pedidas,
        )
        pesquisas_pedidas_exec = extrair_pesquisas_pedidas(texto)
        if pesquisas_pedidas_exec or eh_pedido_bloqueio_chave_pix_sisbajud(texto):
            return (executar_pesquisa_patrimonial_auditada,)
    if em_exec and _eh_pedido_convenio(texto, r'\bccs\b') and _eh_pedido_convenio(texto, r'\bcensec\b') and _eh_pedido_convenio(texto, r'\binfojud\b'):
        return (_gigs("1", "", "xs cumprir"), _w(ato_conv)) if ato_conv else (_gigs("1", "", "xs cumprir"),)
    if em_exec and _eh_pedido_convenio(texto, r'\bcensec\b') and 'ccs' not in bloco_pedidos:
        return (_gigs("1", "", "xs censec"), _w(ato_censec)) if ato_censec else (_gigs("1", "", "xs censec"),)
    if em_exec and _eh_pedido_convenio(texto, r'\bccs\b'):
        return (_gigs("1", "", "xs ccs"), _w(ato_ccs)) if ato_ccs else (_gigs("1", "", "xs ccs"),)
    if em_exec and _eh_pedido_convenio(texto, r'\bsniper\b') and not any(x in bloco_pedidos for x in ['ccs', 'censec', 'infojud']):
        return (
            (_gigs("1", "", "xs sniper"), _gigs("1", "", "xs sigilo"), _w(ato_sniper))
            if ato_sniper
            else (_gigs("1", "", "xs sniper"), _gigs("1", "", "xs sigilo"))
        )
    if (
        eh_reclamante
        and em_exec
        and 'infojud' in bloco_pedidos
        and not any(x in bloco_pedidos for x in ['ccs', 'censec'])
        and _termo_proximo(bloco_pedidos, 'infojud', _PARTICULAS_PEDIDO_INFOJUD, max_dist=200)
        and not _RE_NEGACAO_CONVENIO_GERAL.search(bloco_pedidos)
    ):
        return (_gigs("1", "", "xs infojud"), _w(ato_infojud)) if ato_infojud else (_gigs("1", "", "xs infojud"),)
    if _eh_pedido_oficio_plataformas(texto):
        return (_w(ato_uber),) if ato_uber else None
    if _eh_pedido_convenio(texto, r'\bcrc[\s\-]?jud\b'):
        return (_gigs("1", "", "xs serp"), _w(ato_serp)) if ato_serp else (_gigs("1", "", "xs serp"),)

    if em_exec and _eh_pedido_oficio_cartoes(texto):
        return (executar_oficio_cartoes,) if ato_cartao else None
    if ('penhora no rosto' in texto or 'rosto dos autos' in texto) and em_exec:
        if _eh_comprovacao_protocolo_rosto(texto):
            return (_gigs('1', '', 'xs sob 6'), _w(ato_180)) if ato_180 else (_gigs('1', '', 'xs sob 6'),)
        if 'penhora no rosto dos autos' in texto:
            return (executar_penhora_rosto_ou_sobrest,)
    if em_exec and _eh_comprovacao_protocolo_oficio_aguardar(texto):
        return (_w(ato_ag_oficio30),) if ato_ag_oficio30 else None
    if re.search(
        r'\b(?:(?:dilacao|prorrogacao)\s+(?:d[eo]s?\s+)?prazos?|dilacao\s+(?:ora\s+)?(?:postulada|requerida|pretendida|solicitada)|prazo\s+(?:suplementar|adicional))\b',
        texto,
    ):
        if em_exec and any(x in texto for x in ['pagamento', 'parcela']):
            return (_w(ato_dilacao_pgto),) if ato_dilacao_pgto else None
        if any(
            x in texto
            for x in [
                'dilacao curta',
                'breve dilacao',
                '48 horas',
                '2 dias',
                'dois dias',
                '3 dias',
                'tres dias',
                'obrigacao de fazer',
                'baixa na ctps',
                'retificacao da ctps',
                'entrega das guias',
            ]
        ):
            return (_w(ato_xpdil),) if ato_xpdil else None
        return (_w(ato_dilacao),) if ato_dilacao else None
    if em_conh and _eh_justificativa_ausencia(texto, item=item):
        return (executar_justificativa_ausencia,)
    if em_conh and eh_reclamante and any(
        x in texto
        for x in [
            'aditamento a peticao inicial',
            'aditamento da peticao inicial',
            'aditamento a inicial',
            'aditamento da inicial',
            'emenda a peticao inicial',
            'emenda da peticao inicial',
            'emenda a inicial',
        ]
    ):
        return (executar_aditamento_conhecimento,)
    if any(x in texto for x in ['audiencia virtual', 'audiencia telepresencial', 'link da audiencia']) and em_conh:
        testemunha_fora_sp = (
            'testemunha' in texto
            and any(x in texto for x in ['fora de sp', 'fora de sao paulo', 'outro estado', 'outra comarca', 'carta precatoria'])
        )
        if testemunha_fora_sp:
            return (_w(ato_xptest),) if ato_xptest else None
        return (_w(ato_indef_aud_virtual),) if ato_indef_aud_virtual else None
    if em_conh and _eh_manifestacao_laudo_peticao(item, texto):
        if driver is None:
            return (solicitar_esclarecimentos_perito_peticao,)
        try:
            from Fix.variaveis import cliente_para
            from fluxos.peticao.api.contexto_api import avaliar_manifestacoes_laudo_api
            client = cliente_para(driver)
            id_proc = _id_processo_peticao(driver, item)
            id_doc_atual = None
            bruto = str(getattr(item, 'id_item', '') or '').strip()
            if bruto.isdigit():
                id_doc_atual = int(bruto)
            info_laudo = avaliar_manifestacoes_laudo_api(
                client,
                id_proc,
                id_doc_atual=id_doc_atual,
                polo_atual=polo,
                autor_atual=str(getattr(item, 'nome_usuario', '') or ''),
            )
            if info_laudo.get('contexto_ok'):
                if (
                    not info_laudo.get('todas_manifestaram')
                    or info_laudo.get('ja_solicitado')
                    or info_laudo.get('pericia_encerrada')
                    or not info_laudo.get('id_pericia')
                ):
                    return None
                return (solicitar_esclarecimentos_perito_peticao,)
        except Exception as e:
            logger.warning('[PET_ESCL_LAUDO] %s: falha ao verificar contexto de laudo: %s', getattr(item, 'numero_processo', '-'), e)
    if 'impugnacao ao laudo' in texto and em_conh and not any(x in texto for x in ['quesitos complementares', 'esclarecimentos']):
        return (_w(ato_impug_nada),) if ato_impug_nada else None
    if ('idpj' in texto or 'desconsideracao da personalidade' in texto) and em_exec:
        if (any(x in texto for x in ['contestacao', 'impugnacao']) and 'suscitad' in texto) or 'contestacao ao idpj' in texto or 'contestacao do idpj' in texto:
            return (_w(ato_cont_idpj),) if ato_cont_idpj else None
        if not any(x in texto for x in ['jucesp', 'contrato social', 'ficha cadastral']):
            return (_w(ato_jucesp_idpj),) if ato_jucesp_idpj else None

    if em_conh and _eh_peticao_quesitos(texto, item=item):
        if _tem_indicacao_assistente(texto):
            if _eh_peticao_proprio_assistente(texto, item) or _despacho_admitiu_assistentes(driver, item):
                return None
            return (_gigs("1", "", "xs audx"), _w(ato_assistente)) if ato_assistente else (_gigs("1", "", "xs audx"),)
        return 'flag_apagar'

    if 'discordancia aos esclarecimentos' in texto:
        return 'flag_apagar'
    if em_conh and _eh_replica_ou_razoes_finais_texto(texto, item=item):
        return (executar_replica_ou_razoes_finais_apagar,)
    if not eh_perito and 'assistente tecnico' in texto:
        if _eh_peticao_proprio_assistente(texto, item) or _despacho_admitiu_assistentes(driver, item):
            return None
        return (_gigs("1", "", "xs audx"), _w(ato_assistente)) if ato_assistente else (_gigs("1", "", "xs audx"),)
    em_liq = 'liquidacao' in fase
    if (em_liq or em_exec or em_conh) and _eh_juntada_custas(texto, item=item):
        return (executar_custas_exti_acordo,)
    if (em_exec or em_liq) and _eh_comprovante_direto_acordo(texto, item=item):
        return (executar_comprovante_acordo_exti,)
    if em_exec and _eh_execucao_provisoria_garantia_integral(texto):
        if driver is None:
            return (executar_provgarantia_garantia_provisoria,)
        if _eh_cumprimento_provisorio_sentenca_peticao(driver, item):
            return (executar_provgarantia_garantia_provisoria,)
    if (em_exec or em_liq) and _eh_comprovante_deposito_judicial_liberacao(texto, item=item):
        return (executar_liberacao_comprovante_deposito,)

    # --- Novos modelos xp* (triagem complementar, preservando precedencia acima) ---
    if (em_liq or em_exec) and polo != 'ativo' and _eh_impugnacao_calculos_liq(texto, item=item):
        return (executar_impugnacao_calculos_liq,)
    if (em_liq or em_exec) and _eh_apresentacao_calculos_contexto(texto, item=item):
        if polo == 'passivo' and ato_concor:
            return (executar_calculos_passivo,)
        if contesta_calc:
            return (_executar_contesta_calc_ctx,)
        if ato_respcalc:
            return (executar_calculos_resp,)
    if any(x in texto for x in ['juizo universal', 'habilitacao de credito', 'habilitacao do credito', 'certidao para habilitacao']):
        return (_w(ato_xpcju),) if ato_xpcju else None
    _RENUNCIA_PAR2_EXCLUSOES = (
        '§ 2', '§2', 'paragrafo 2', 'paragrafo segundo',
        'continuara sendo representad', 'continua representad',
        'outros advogados', 'dispensa-se a comunicacao', 'deixou de notificar',
    )
    if (any(x in texto for x in ['renuncia de mandato', 'renuncia ao mandato', 'renuncia aos poderes']) or (
        'renuncia' in texto and any(x in texto for x in ['art. 112', 'art 112', '112 do cpc'])
    )) and not any(x in texto for x in _RENUNCIA_PAR2_EXCLUSOES):
        return (_w(ato_xp112),) if ato_xp112 else None
    if any(x in texto for x in ['adiamento de audiencia', 'adiamento da audiencia', 'redesignacao de audiencia', 'redesignacao da audiencia', 'adiar a audiencia']) and em_conh:
        return (_w(ato_xp765),) if ato_xp765 else None
    if any(x in texto for x in ['autos principais', 'processo principal']) and any(x in texto for x in ['suspens', 'sobrest', 'aguardar retorno']) and em_exec:
        return (_w(ato_xpsusp),) if ato_xpsusp else None
    _desc_it_norm = normalizar_texto(getattr(item, 'descricao', '') or '') if item is not None else ''
    _eh_custas_bloqueio_acordo = (
        'custas' in _desc_it_norm
        or any(x in texto for x in _TERMOS_COMPROVANTE_CUSTAS_BLOQUEIO_ACORDO)
    )
    if any(x in texto for x in ['homologacao de transacao extrajudicial', 'transacao extrajudicial', 'acordo extrajudicial']) and not ('custas' in texto or 'habilitacao' in texto or _eh_custas_bloqueio_acordo):
        return (executar_transacao_hte,) if ato_xphte else None
    if any(x in texto for x in ['acordo parcial', 'homologacao parcial do acordo', 'homologacao de acordo parcial']) and em_exec:
        return (_w(ato_xpacopar),) if ato_xpacopar else None
    if any(x in texto for x in [
        'homologacao de acordo',
        'homologacao do acordo',
        'minuta de acordo',
        'ratificacao do acordo',
        'ratificacao de acordo',
        'ratifica o acordo',
    ]) and not _eh_custas_bloqueio_acordo and not any(
        x in texto for x in ['parcial', 'extrajudicial', 'descumprimento', 'inadimplemento']
    ):
        return (executar_homologacao_acordo_ou_hte,)
    if any(x in texto for x in ['art. 434', 'art 434', 'documento tardio', 'documentos tardios', 'juntada tardia', 'preclusao documental']) and em_conh:
        return (_w(ato_xp434),) if ato_xp434 else None
    if any(x in texto for x in ['documento novo', 'documentos novos', 'juntada de documento novo']) and em_conh:
        return (_w(ato_xpdocrda),) if ato_xpdocrda else None
    if (
        any(x in texto for x in ['cumprimento de obrigacao de fazer', 'cumprimento da obrigacao de fazer', 'obrigacao de fazer cumprida', 'baixa em ctps', 'retificacao em ctps', 'anotacao na ctps', 'anotacao em ctps', 'anotacao de saida em ctps', 'anotacao da ctps', 'ctps digital'])
        and not re.search(r'\b(?:dilacao|prorrogacao|prazo\s+(?:suplementar|adicional))\b', texto)
        and (em_liq or em_exec)
    ):
        return (_w(ato_xpcobf),) if ato_xpcobf else None
    if any(x in texto for x in ['urgencia perito', 'perito em atraso', 'laudo em atraso', 'intimacao urgente do perito', 'cobranca de laudo']):
        return (_w(ato_xpperurg),) if ato_xpperurg else None
    if any(x in texto for x in ['atraso infimo', 'demora insignificante']) or (
        'multa' in texto and 'parcela' in texto and any(x in texto for x in ['paga com atraso', 'quitada com atraso', 'atraso inferior a 5'])
    ):
        return (_w(ato_xpatr5),) if ato_xpatr5 else None
    if any(x in texto for x in ['resolucao 185', 'resolucao csjt 185', 'habilitacao individual', 'solicitar habilitacao']) and em_conh:
        return (_w(ato_xp185),) if ato_xp185 else None
    if ('tema 75' in texto or ('penhora' in texto and any(x in texto for x in ['beneficio previdenciario', 'salario minimo', 'aposentadoria']))) and em_exec:
        return (_w(ato_xptema75),) if ato_xptema75 else None
    if any(x in texto for x in ['indicios de atividade', 'indicios materiais minimos', 'empresa em atividade']) and em_exec:
        return (_w(ato_xpsisin),) if ato_xpsisin else None
    if any(x in texto for x in ['planilha detalhada de calculos', 'ausencia de planilha', 'sem planilha de calculos']) and em_liq:
        return (_w(ato_xp2dc),) if ato_xp2dc else None
    if 'sisbajud' in texto and 'argos' in texto and em_exec:
        return (_w(ato_xpargos),) if ato_xpargos else None
    if any(x in texto for x in ['resultado serpjud', 'retorno serpjud', 'pesquisa serpjud', 'serpjud-pnb']) and em_exec:
        return (_w(ato_xpserp),) if ato_xpserp else None
    if any(x in texto for x in ['resultado renajud', 'retorno renajud', 'pesquisa renajud']) and em_exec:
        return (_w(ato_xprena),) if ato_xprena else None
    if any(x in texto for x in ['art. 836', 'art 836', 'questao ja decidida', 'materia ja decidida']):
        return (_w(ato_xp836),) if ato_xp836 else None

    # Fallback contextual em Execução (Ponto 2): petição do exequente sem regra específica
    # após despacho anterior de indicação (ou reiteração) de meios -> Auditoria de Execução contextual.
    if (
        em_exec
        and eh_reclamante
        and not eh_perito
        and 'auditoria_pesquisas' not in familias_afastadas
        and not any(exc in texto for exc in _EXCLUSOES_AUDITORIA_POS_INDICACAO_MEIOS)
    ):
        from fluxos.peticao.auditoria_pesquisas import executar_auditoria_pos_indicacao_meios
        return (executar_auditoria_pos_indicacao_meios,)
    return None


def _nfase(item) -> str:
    return normalizar_texto(item.fase or '')


def _polo(item) -> str:
    raw = getattr(item, 'polo', '') or getattr(item, 'tipo_polo', '') or ''
    return normalizar_texto(str(raw))


_STATUS_AUDIENCIA_INATIVA = frozenset({
    'c', 'cancelada', 'cancelado',
    'f', 'finalizada', 'finalizado',
    'r', 'realizada', 'realizado', 'redesignada', 'redesignado',
    'e', 'excluida', 'excluido',
    'n', 'nao realizada', 'nao realizado',
})


def _audiencia_esta_designada(audi: dict) -> bool:
    if not isinstance(audi, dict):
        return False
    raw_st = audi.get('status') or audi.get('statusDescricao') or audi.get('situacao') or ''
    if isinstance(raw_st, dict):
        raw_st = raw_st.get('codigo') or raw_st.get('sigla') or raw_st.get('descricao') or ''
    st = normalizar_texto(str(raw_st)).strip()
    if not st:
        return True
    if st in ('m', 'marcada', 'marcado', 'designada', 'designado', 'agendada', 'agendado'):
        return True
    return st not in _STATUS_AUDIENCIA_INATIVA


def _tipo_audiencia_designada_de_lista(audiencias: list) -> str:
    """Retorna string normalizada com os tipos das audiencias designadas do processo."""
    tipos: list[str] = []
    for audi in audiencias or []:
        if not isinstance(audi, dict) or not _audiencia_esta_designada(audi):
            continue
        tipo_obj = audi.get('tipo')
        bruto = (
            audi.get('descricaoTipoAudiencia')
            or audi.get('tipoAudiencia')
            or (tipo_obj.get('descricao') if isinstance(tipo_obj, dict) else tipo_obj)
            or ''
        )
        t_norm = normalizar_texto(str(bruto)).strip()
        if t_norm:
            tipos.append(t_norm)
    return ' | '.join(tipos)


def _decidir_esclarecimentos_conhecimento(tipo_aud_designada: str) -> str:
    """Decide esclarecimentos periciais em Conhecimento conforme a audiencia designada:
    - julgamento ou encerramento -> 'ato_encerra'
    - ordinario, sumarissimo, instrucao (ou ausente) -> 'ato_esc'
    """
    t = normalizar_texto(tipo_aud_designada or '')
    if 'julgamento' in t or 'encerramento' in t:
        return 'ato_encerra'
    return 'ato_esc'


def executar_esclarecimentos_conhecimento(driver, item) -> bool:
    """Esclarecimentos periciais em Conhecimento: consulta audiencia designada via API
    e escolhe ato_encerra (julgamento/encerramento) ou ato_esc (ordinario/sumarissimo/instrucao)."""
    tipo_aud = ''
    try:
        from Fix.variaveis import cliente_para
        client = cliente_para(driver)
        id_proc = str(getattr(item, 'id_processo', '') or '').strip()
        if not id_proc:
            m_url = re.search(r'/processo/(\d+)\b', str(getattr(driver, 'current_url', '') or ''))
            if m_url:
                id_proc = m_url.group(1)
        if client and id_proc:
            auds = client.audiencias_processo(id_proc) or []
            tipo_aud = _tipo_audiencia_designada_de_lista(auds)
    except Exception as e:
        logger.warning('[PET_ESCL] Falha ao consultar audiencias de %s: %s', getattr(item, 'numero_processo', '-'), e)

    decisao = _decidir_esclarecimentos_conhecimento(tipo_aud)
    logger.info(
        '[PET_ESCL] %s | audiencia_designada=%r -> %s',
        getattr(item, 'numero_processo', '-'),
        tipo_aud or '-',
        decisao,
    )
    if decisao == 'ato_encerra' and ato_encerra:
        res = ato_encerra(driver)
        return bool(res[0] if isinstance(res, tuple) else res)
    if ato_esc:
        res = ato_esc(driver)
        return bool(res[0] if isinstance(res, tuple) else res)
    return False


executar_esclarecimentos_conhecimento.__name__ = 'esclarecimentos_conhecimento'


def _id_processo_peticao(driver, item) -> str:
    id_proc = str(getattr(item, 'id_processo', '') or '').strip()
    if not id_proc:
        m_url = re.search(r'/processo/(\d+)\b', str(getattr(driver, 'current_url', '') or ''))
        if m_url:
            id_proc = m_url.group(1)
    if not id_proc and getattr(item, 'numero_processo', ''):
        try:
            from Fix.variaveis import cliente_para
            client = cliente_para(driver)
            id_proc = str(client.id_processo_por_numero(item.numero_processo) or '').strip()
        except Exception:
            id_proc = ''
    return id_proc


def _eh_manifestacao_laudo_peticao(item, texto: str) -> bool:
    if getattr(item, 'eh_perito', False):
        return False
    tipo = normalizar_texto(getattr(item, 'tipo_peticao', '') or '')
    desc = normalizar_texto(getattr(item, 'descricao', '') or '')
    if any(
        x in tipo
        for x in (
            'contestacao', 'replica', 'razoes finais', 'recurso', 'agravo',
            'embargos', 'quesitos', 'parecer do assistente', 'apresentacao de laudo',
        )
    ):
        return False
    texto_n = normalizar_texto(texto or '')
    rotulo = f'{tipo} {desc}'
    if 'laudo' not in texto_n and 'laudo' not in rotulo:
        return False
    return bool(_RE_MANIFESTACAO_LAUDO_PET.search(f'{rotulo} {texto_n}'))


def solicitar_esclarecimentos_perito_peticao(driver, item) -> bool:
    """Se todas as partes com adv/PJDP já se manifestaram sobre o laudo, solicita
    esclarecimentos ao perito em 5 dias. Caso falte manifestação de alguma parte, não age."""
    try:
        from Fix.variaveis import cliente_para
        from fluxos.peticao.api.contexto_api import (
            avaliar_manifestacoes_laudo_api,
            solicitar_esclarecimentos_perito_api,
        )
        client = cliente_para(driver)
    except Exception as e:
        logger.error('[PET_ESCL_LAUDO] Falha ao obter cliente API: %s', e)
        return False

    id_proc = _id_processo_peticao(driver, item)
    if not id_proc:
        logger.warning('[PET_ESCL_LAUDO] id_processo ausente — nao e possivel solicitar esclarecimentos')
        return False

    id_doc_atual = None
    bruto = str(getattr(item, 'id_item', '') or '').strip()
    if bruto.isdigit():
        id_doc_atual = int(bruto)
    info = avaliar_manifestacoes_laudo_api(
        client,
        id_proc,
        id_doc_atual=id_doc_atual,
        polo_atual=_polo(item),
        autor_atual=str(getattr(item, 'nome_usuario', '') or ''),
    )
    num_proc = getattr(item, 'numero_processo', '-')
    if not info.get('contexto_ok'):
        logger.info('[PET_ESCL_LAUDO] %s: sem contexto de laudo/despacho/audiencia -> skip', num_proc)
        return True
    if info.get('pericia_encerrada'):
        logger.info('[PET_ESCL_LAUDO] %s: pericia encerrada (%s) -> skip', num_proc, info.get('situacao_pericia'))
        return True
    if info.get('ja_solicitado'):
        logger.info('[PET_ESCL_LAUDO] %s: esclarecimentos ja solicitados (%s) -> skip', num_proc, info.get('situacao_pericia'))
        return True
    if not info.get('todas_manifestaram'):
        logger.info(
            '[PET_ESCL_LAUDO] %s: faltam manifestacoes (%s/%s) -> skip',
            num_proc, info.get('partes_manifestadas'), info.get('total_partes_habilitadas'),
        )
        return True
    if not info.get('id_pericia'):
        logger.warning('[PET_ESCL_LAUDO] %s: pericia do laudo nao identificada de forma unica -> skip', num_proc)
        return True

    res = solicitar_esclarecimentos_perito_api(
        client,
        id_proc,
        info.get('id_pericia'),
        info.get('nome_perito') or '',
        prazo_dias=5,
    )
    if res.get('ok'):
        logger.info(
            '[PET_ESCL_LAUDO] %s: esclarecimentos solicitados ao perito %s (pericia=%s, doc=%s, prazo=5 dias)',
            num_proc, info.get('nome_perito') or '-', info.get('id_pericia'), res.get('id_documento'),
        )
        return True
    logger.error('[PET_ESCL_LAUDO] %s: falha ao solicitar esclarecimentos: %s', num_proc, res)
    return False


solicitar_esclarecimentos_perito_peticao.__name__ = 'solicitar_esclarecimentos_perito'


def _regras(item, driver=None):
    """Tabela unica: (bucket, condicao, acoes)."""
    tipo   = normalizar_texto(item.tipo_peticao or '')
    desc   = normalizar_texto(item.descricao or '')
    tarefa = normalizar_texto(item.tarefa or '')
    f      = _nfase(item)
    polo   = _polo(item)
    perito = getattr(item, 'eh_perito', False)
    parte_n = normalizar_texto(getattr(item, 'parte', '') or '')
    eh_interno_juizo = (
        tipo.startswith('planilha de atualizacao')
        or any(p in parte_n for p in ('servidor', 'magistrado', 'juiz', 'diretor de secretaria', 'assessor'))
    )

    return [
        ('ignorar',  eh_interno_juizo,                                                                      None),
        ('ignorar',  'embargos de declaracao' in tipo,                                                      None),
        ('execucao_direta', 'conhecimento' in f and any(x in tipo or x in desc for x in ('contrarrazoes', 'contra-razoes', 'contra razoes')), (executar_contrarrazoes_conhecimento,)),
        ('ignorar',  any(x in tipo or x in desc for x in ('contrarrazoes', 'contra-razoes', 'contra razoes')), None),
        ('ignorar',  not perito and 'apresentacao de esclarecimentos' not in tipo and bool(_RE_MANIF_ESCL_PERICIAIS_DESC.search(desc)), None),
        ('apagar',   'parecer do assistente' in desc,                                                      None),
        ('apagar',   'razoes finais' in tipo or 'carta convite' in tipo,                                    None),
        ('apagar',   'conhecimento' in f and 'manifestacao' in tipo and any(x in desc for x in ['replica', 'razoes finais', 'preposicao', 'substabelecimento']), None),
        ('apagar',   'replica' in tipo and 'conhecimento' in f,                                             None),
        ('apagar',   'aguardando cumprimento de acordo' in tarefa and not any(x in desc for x in ['descumprimento', 'inadimplemento', 'custas']), None),
        ('apagar',   'manifestacao' in tipo and any(x in desc for x in ['carta de preposicao', 'substabelecimento']), None),
        ('apagar',   'substabelecimento com reserva' in tipo,                                               None),
        ('apagar',   'triagem inicial' in f,                                                                None),
        ('apagar',   'contestacao' in tipo and 'conhecimento' in f,                                        None),
        ('apagar',   'contestacao' in desc and 'conhecimento' in f,                                        None),
        ('execucao_direta', perito and 'esclarecimentos' in tipo and 'liquidacao' in f and ato_escliq,  (_w(ato_escliq),)),
        ('execucao_direta', perito and 'esclarecimentos' in tipo and 'conhecimento' in f,              (executar_esclarecimentos_conhecimento,)),
        ('execucao_direta', perito and 'esclarecimentos' in tipo and ato_esc,                          (_w(ato_esc),)),
        ('execucao_direta', perito and 'apresentacao de laudo pericial' in tipo and ato_laudo,          (_w(ato_laudo), finalizar_pericia_peticao)),
        ('execucao_direta', perito and 'indicacao de data' in tipo and ato_datalocal,                  (_gigs("-1", "", "xs aud"), _w(ato_datalocal))),
        ('execucao_direta', perito and any(x in desc for x in ['exames', 'prontuario', 'solicitacao']) and ato_exames_perito, (_w(ato_exames_perito),)),
        ('analise',         perito and 'manifestacao' in tipo,                                           None),
        ('execucao_direta', perito and ato_laudo,                                                        (_w(ato_laudo),)),
        ('execucao_direta', 'agravo de instrumento' in tipo and ('liquidacao' in f or 'execucao' in f) and ato_inste, (_w(ato_inste),)),
        ('execucao_direta', 'agravo de instrumento' in tipo and ato_instc,                                             (_w(ato_instc),)),
        ('execucao_direta', 'agravo de peticao' in tipo and agravo_peticao,                         (lambda driver, item: checar_habilitacao(item, driver) if 'habilitacao' in tipo and callable(checar_habilitacao) else agravo_peticao(item, driver),)),
        ('execucao_direta', 'embargos a execucao' in tipo and 'execucao' in f and ato_emb_exec,                        (_w(ato_emb_exec),)),
        ('execucao_direta', 'recurso ordinario' in tipo and 'conhecimento' in f and polo in ('ativo', 'passivo'), (executar_recurso_ordinario,)),
        ('execucao_direta', 'habilitacao' in tipo and callable(checar_habilitacao),        (lambda driver, item: checar_habilitacao(item, driver),)),
        ('execucao_direta', ('ratificacao do acordo' in desc or ('ratifica' in desc and 'acordo' in desc)) and 'custas' not in desc and (ato_xpacopad or ato_de_hte or ato_homacordo), (executar_homologacao_acordo_ou_hte,)),
        ('execucao_direta', 'desistencia' in tipo and 'conhecimento' in f and ato_desistencia, (_w(ato_desistencia),)),
        ('execucao_direta', ('emenda' in tipo or 'aditamento' in tipo or 'aditamento' in desc or 'emenda a inicial' in desc or 'emenda da inicial' in desc) and 'conhecimento' in f and (ato_inicialsub or ato_aditamento), (executar_aditamento_conhecimento,)),
        ('execucao_direta', tipo == 'acordo' and 'ratificacao do acordo' not in desc and not ('ratifica' in desc and 'acordo' in desc) and ato_ratificar_acordo, (_w(ato_ratificar_acordo),)),
        ('execucao_direta', 'conhecimento' in f and ('quesitos' in tipo or 'quesitos' in desc) and callable(def_quesitos), (lambda driver, item: def_quesitos(item, driver),)),
        ('execucao_direta', 'coaf' in desc and ato_naocoaf,                                               (_w(ato_naocoaf),)),
        ('execucao_direta', 'simba' in desc and ato_naosimba,                                              (_w(ato_naosimba),)),
        ('execucao_direta', ('teimosinha' in desc or 'sisbajud' in desc) and not any(x in desc for x in ['suspens', 'cancel', 'revog', 'flexibiliz', 'desbloque']) and ato_teim, (executar_teimosinha_ou_menos1ano,)),
        ('execucao_direta', 'recurso adesivo' in tipo and ato_adesivo,                                   (_w(ato_adesivo),)),
        ('execucao_direta', 'apresentacao de calculos' in tipo and polo == 'passivo' and ('liquidacao' in f or 'execucao' in f) and ato_concor, (executar_calculos_passivo,)),
        ('execucao_direta', 'calculos' in tipo and 'planilha de atualizacao' not in tipo and (contesta_calc or ato_respcalc), (executar_calculos_contesta,)),
        ('execucao_direta', ('contestacao' in tipo or 'impugnacao' in tipo) and polo == 'passivo' and 'execucao' in f and 'idpj' in desc and ato_cont_idpj, (_w(ato_cont_idpj),)),
        ('execucao_direta', 'desconsideracao da personalidade' in tipo and polo == 'ativo' and 'execucao' in f and (ato_idpjgeral or ato_jucesp), (executar_pedido_idpj_ou_jucesp,)),
        ('execucao_direta', 'assistente' in tipo,                                         (executar_assistente_tecnico_condicional,)),
        ('execucao_direta', 'impugnacao' in tipo and ('liquidacao' in f or 'execucao' in f) and 'idpj' not in desc and polo != 'ativo' and ato_concor, (executar_impugnacao_calculos_liq,)),
        ('execucao_direta', _cond_impugnacao_liq(item, driver=driver) and ato_concor,                                 (_w(ato_concor),)),
        ('execucao_direta', 'caged' in desc,                                              (_gigs("-1", "", "xs pec"), _w(ato_prevjud)) if ato_prevjud else (_gigs("-1", "", "xs pec"),)),
        ('execucao_direta', 'concordancia' in desc and 'liquidacao' in f,               (_gigs("1", "Silas", "Homologacao"),)),
        ('execucao_direta', ('liquidacao' in f or 'execucao' in f or 'conhecimento' in f) and 'custas' in desc and not any(x in desc for x in ('isencao de custas', 'dispensa de custas')), (executar_custas_exti_acordo,)),
        ('execucao_direta', ('liquidacao' in f or 'execucao' in f) and _eh_desc_comprovante_acordo(desc), (executar_comprovante_acordo_exti,)),
        ('execucao_direta', bool(re.search(r'comprovante|deposito|pagamento|guia', desc)) and not any(x in desc for x in ('dados bancarios', 'bloqueio', 'bloqueado', 'alvara', 'custas')) and not (('liquidacao' in f or 'execucao' in f) and ('custas' in desc or _eh_desc_comprovante_acordo(desc))), (executar_liberacao_comprovante_deposito,)),
        ('execucao_direta', any(x in desc for x in ['certidao de credito', 'juizo universal', 'habilitacao de credito', 'habilitacao do credito']) and ato_xpcju, (_w(ato_xpcju),)),
        ('execucao_direta', any(x in desc for x in ['adiamento de audiencia', 'adiamento da audiencia', 'redesignacao de audiencia', 'redesignacao da audiencia']) and 'conhecimento' in f and ato_xp765, (_w(ato_xp765),)),
        ('execucao_direta', (any(x in desc for x in ['transacao extrajudicial', 'acordo extrajudicial']) or 'transacao extrajudicial' in tipo) and 'custas' not in desc and ato_xphte, (executar_transacao_hte,)),
        ('execucao_direta', 'acordo parcial' in desc and 'execucao' in f and ato_xpacopar, (_w(ato_xpacopar),)),
        ('execucao_direta', 'obrigacao de fazer' in desc and not any(x in desc for x in ('dilacao', 'prorrogacao')) and ('liquidacao' in f or 'execucao' in f) and ato_xpcobf, (_w(ato_xpcobf),)),
        ('execucao_direta', 'documento novo' in desc and 'conhecimento' in f and polo == 'ativo' and ato_xpdocrda, (_w(ato_xpdocrda),)),
        ('execucao_direta', 'autos principais' in desc and ('suspens' in desc or 'sobrest' in desc) and 'execucao' in f and ato_xpsusp, (_w(ato_xpsusp),)),
        ('execucao_direta', 'dilacao' in desc and any(x in desc for x in ['curta', '2 dias', '3 dias', '48 horas']) and ato_xpdil, (_w(ato_xpdil),)),
        ('analise',  True,                                                        None),
    ]


peticao_registry = RuleRegistry(
    "peticao",
    ['ignorar', 'apagar', 'execucao_direta', 'analise'],
)

peticao_registry.register(r'embargos de declaracao', 'ignorar', None)
peticao_registry.register(r'contra(?:r|[-\s])razoes', 'ignorar', None)
peticao_registry.register(r'parecer do assistente', 'apagar', None)
peticao_registry.register(r'(?:razoes finais|carta convite)', 'apagar', None)
peticao_registry.register(r'aguardando cumprimento de acordo', 'apagar', None)
peticao_registry.register(r'triagem inicial', 'apagar', None)
peticao_registry.register(r'contestacao', 'apagar', None)
peticao_registry.register(r'esclarecimentos', 'execucao_direta', None)
peticao_registry.register(r'apresentacao de laudo pericial', 'execucao_direta', None)
peticao_registry.register(r'indicacao de data', 'execucao_direta', None)
peticao_registry.register(r'(?:exames|prontuario|solicitacao)', 'execucao_direta', None)
peticao_registry.register(r'agravo de instrumento', 'execucao_direta', None)
peticao_registry.register(r'agravo de peticao', 'execucao_direta', None)
peticao_registry.register(r'embargos a execucao', 'execucao_direta', None)
peticao_registry.register(r'recurso ordinario', 'execucao_direta', None)
peticao_registry.register(r'habilitacao', 'execucao_direta', None)
peticao_registry.register(r'ratificacao do acordo', 'execucao_direta', None)
peticao_registry.register(r'desistencia', 'execucao_direta', None)
peticao_registry.register(r'(?:emenda|aditamento)', 'execucao_direta', None)
peticao_registry.register(r'^acordo$', 'execucao_direta', None)
peticao_registry.register(r'coaf', 'execucao_direta', None)
peticao_registry.register(r'simba', 'execucao_direta', None)
peticao_registry.register(r'(?:teimosinha|sisbajud)', 'execucao_direta', None)
peticao_registry.register(r'recurso adesivo', 'execucao_direta', None)
peticao_registry.register(r'apresentacao de calculos', 'execucao_direta', None)
peticao_registry.register(r'idpj', 'execucao_direta', None)
peticao_registry.register(r'assistente', 'execucao_direta', None)
peticao_registry.register(r'caged', 'execucao_direta', None)
peticao_registry.register(r'concordancia', 'execucao_direta', None)
peticao_registry.register(r'comprovante|deposito|pagamento|guia', 'execucao_direta', None)
peticao_registry.register(r'(?:certidao de credito|juizo universal|habilitacao de credito)', 'execucao_direta', None)
peticao_registry.register(r'renuncia(?: de mandato| ao mandato)?', 'execucao_direta', None)
peticao_registry.register(r'(?:adiamento|redesignacao) (?:de|da) audiencia', 'execucao_direta', None)
peticao_registry.register(r'(?:transacao|acordo) extrajudicial', 'execucao_direta', None)
peticao_registry.register(r'acordo parcial', 'execucao_direta', None)
peticao_registry.register(r'obrigacao de fazer', 'execucao_direta', None)
peticao_registry.register(r'documento novo', 'execucao_direta', None)
peticao_registry.register(r'autos principais', 'execucao_direta', None)
peticao_registry.register(r'dilacao', 'execucao_direta', None)


def classificar(item) -> str:
    """Bucket pelo primeiro match em _regras (sem driver — pura API)."""
    for bucket, cond, _ in _regras(item):
        if cond:
            return bucket
    return 'analise'


def resolver_acao(item, driver=None):
    """Acao pelo primeiro match em _regras."""
    for _, cond, acao in _regras(item, driver):
        if cond:
            return acao
    return None


def _nome_acao(acao) -> str:
    """Nome legivel de uma acao (tupla, callable ou None)."""
    if acao is None:
        return 'nenhuma acao'
    if isinstance(acao, tuple):
        partes = [_nome_acao(a) for a in acao]
        return ' + '.join(p for p in partes if p)
    args_gigs = getattr(acao, '_gigs_args', None)
    if args_gigs:
        dias, resp, obs = args_gigs
        return (
            f"criar_gigs(dias={dias if dias else '-'}, "
            f"responsavel={resp if resp else '-'}, "
            f"observacao={obs if obs else '-'})"
        )
    nome = getattr(acao, '__name__', None)
    if nome and nome != '<lambda>':
        return nome
    interno = getattr(acao, 'f', None) or getattr(acao, '__wrapped__', None)
    nome_interno = getattr(interno, '__name__', None)
    if nome_interno and nome_interno != '<lambda>':
        return nome_interno
    return 'acao (lambda)'


def explicar(item, driver=None) -> dict:
    """Explica a decisao das regras para um item, SEM executar nada."""
    regras = _regras(item, driver)
    for i, (bucket, cond, acao) in enumerate(regras, 1):
        if cond:
            indice = i
            total = len(regras)
            if bucket == 'analise' and acao is None:
                nome = 'analise de texto (analise_pet)'
            elif bucket == 'apagar' and acao is None:
                nome = 'apagar (sem marcar GIGS)'
            else:
                nome = _nome_acao(acao)
            return {
                'bucket': bucket,
                'indice_regra': indice,
                'total_regras': total,
                'acao': acao,
                'nome_acao': nome,
            }
    return {
        'bucket': 'analise',
        'indice_regra': None,
        'total_regras': len(regras),
        'acao': None,
        'nome_acao': 'nenhuma regra casou -> analise',
    }
