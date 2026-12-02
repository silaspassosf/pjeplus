import logging
logger = logging.getLogger(__name__)

"""
Wrappers para atos judiciais - Instâncias da factory make_ato_wrapper.

Contrato unificado: atos/regras.py registra todos os wrappers
deste modulo no RuleRegistry (bucket 'ato_judicial').
"""

from .judicial_fluxo import make_ato_wrapper


ato_meios = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xsmeios',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    Assinar=False
)


ato_reitmeios = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='reiterame',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    Assinar=False,
    descricao='reiteração de indicação de meios'
)

ato_100 = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='aud100',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    Assinar=False
)

ato_v100 = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='Dr. Victor -Aud p',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    Assinar=False
)

ato_vpp = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='Dr. Victor -Aud u',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    Assinar=False
)

ato_ratif = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xratif',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    Assinar=False
)

ato_unap = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='aud una presenc',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    Assinar=False
)

ato_crda = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='a reclda',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False
)

ato_crte = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xreit',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False
)

# Função auxiliar para inserir relatório conciso SISBAJUD no modelo xsparcial
def _inserir_relatorio_conciso_sisbajud(driver, numero_processo=None, conteudo_relatorio=None, debug=True):
    try:
        from atos.anexos import substituir_marcador_por_conteudo
        import os

        if conteudo_relatorio:
            conteudo = conteudo_relatorio
        else:
            conteudo = _ler_relatorio_conciso_do_processo(driver=driver, numero_processo=numero_processo)
            if not conteudo:
                return False

        if not conteudo:
            return False

        if debug:
            pass

        resultado = substituir_marcador_por_conteudo(
            driver=driver,
            conteudo_customizado=conteudo,
            debug=debug,
            marcador='--'
        )

        return resultado

    except Exception as e:
        if debug:
            logger.error(f'[ATO_BLOQ]  Erro ao inserir relatório conciso: {e}')
            import traceback
            traceback.print_exc()
        return False


def _numero_processo_atual_digitos(driver) -> str:
    """Extrai dígitos do número CNJ do processo atual a partir da API/título/URL para validar o relatório."""
    if not driver:
        return ''
    try:
        from Fix.core import extrair_id_processo
        from Fix.variaveis import cliente_para
        pid = extrair_id_processo(driver)
        if pid:
            c = cliente_para(driver)
            proc = c.processo_por_id(str(pid)) or {}
            num = proc.get('numero') or ''
            dig = ''.join(ch for ch in str(num) if ch.isdigit())
            if len(dig) >= 15:
                return dig
    except Exception:
        pass
    return ''


def _ler_relatorio_conciso_do_processo(driver=None, numero_processo=None) -> str:
    """Retorna o relatório conciso somente se pertencer ao processo atual (evita colar de outro processo)."""
    import json
    import os

    dig_alvo = ''.join(ch for ch in str(numero_processo or '') if ch.isdigit())
    if not dig_alvo and driver is not None:
        dig_alvo = _numero_processo_atual_digitos(driver)

    # 1) Prioriza relatório gerado em memória para o processo atual (ex.: Mandado/Argos)
    mem = getattr(driver, '_sisbajud_relatorio_conciso_atual', None) if driver is not None else None
    if isinstance(mem, tuple) and len(mem) == 2 and mem[1]:
        dig_mem = ''.join(ch for ch in str(mem[0] or '') if ch.isdigit())
        if not dig_alvo or not dig_mem or dig_mem == dig_alvo:
            return str(mem[1]).strip()

    # 2) Arquivo PEC/sisbajud_conciso_ultimo.txt — exige meta.json do mesmo processo
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    arquivo_conciso = os.path.join(base_dir, "PEC", "sisbajud_conciso_ultimo.txt")
    arquivo_meta = os.path.join(base_dir, "PEC", "sisbajud_conciso_ultimo.meta.json")
    if not os.path.exists(arquivo_conciso):
        return ''
    if dig_alvo:
        if not os.path.exists(arquivo_meta):
            logger.warning('[ATO_BLOQ] Ignorando sisbajud_conciso_ultimo.txt sem meta.json (evita colar relatório de outro processo)')
            return ''
        try:
            with open(arquivo_meta, 'r', encoding='utf-8') as fm:
                meta = json.load(fm) or {}
            dig_meta = ''.join(ch for ch in str(meta.get('numero_processo') or '') if ch.isdigit())
            if dig_meta != dig_alvo:
                logger.warning(
                    '[ATO_BLOQ] Ignorando sisbajud_conciso_ultimo.txt de outro processo (meta=%s != atual=%s)',
                    dig_meta, dig_alvo,
                )
                return ''
        except Exception:
            return ''
    with open(arquivo_conciso, 'r', encoding='utf-8') as f:
        return (f.read() or '').strip()


def _obter_substituicoes_relatorio_conciso_api(driver=None):
    """Fornece `{'--': html}` para `ato_judicial_api` sem precisar abrir CKEditor DOM."""
    import html as _html
    try:
        conteudo = _ler_relatorio_conciso_do_processo(driver=driver)
        if not conteudo:
            return {}
        if '<' in conteudo and '>' in conteudo:
            return {'--': conteudo}
        linhas = [_html.escape(ln) for ln in conteudo.splitlines()]
        return {'--': '<br>'.join(linhas)}
    except Exception:
        return {}


_inserir_relatorio_conciso_sisbajud.obter_substituicoes_api = _obter_substituicoes_relatorio_conciso_api

ato_bloq = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xsparcial',
    prazo=None,
    marcar_pec=True,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    inserir_conteudo=_inserir_relatorio_conciso_sisbajud
)

ato_idpj = make_ato_wrapper(
    conclusao_tipo='IDPJ',
    modelo_nome='pjsem',
    prazo=8,
    marcar_pec=True,
    movimento='219 / incidente de desco / polo ativo',
    gigs=None,
    marcar_primeiro_destinatario=False
)

ato_termoE = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xempre',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True
)

ato_antes = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='talantes',
    intimar=False,
    descricao='Edital concomitante',
    marcar_pec=False,
    movimento=None,
    gigs=None
)

ato_termoS = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xsocio',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True
)

ato_pagto = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='desppgto',
    descricao='pagamento após IDPJ',
    prazo=15,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    Assinar=True
)
ato_cp1 = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='. deprec',
    descricao='cumprir cp',
    intimar=False,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    Assinar=False
)

ato_edital = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xsedit',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True
)

ato_edidpj = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xseditid',
    prazo=1,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True
)

ato_reit1 = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='reit1',
    prazo=1,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True
)

ato_reitmd = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='ofposdom',
    prazo=1,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True
)


ato_sobrestamento = make_ato_wrapper(
    conclusao_tipo='Suspensão',
    modelo_nome='suspf',
    prazo=0,
    marcar_pec=False,
    movimento='frustrada',
    gigs=None,
    marcar_primeiro_destinatario=False,
    perito=True,
    descricao='Sobrestamento',
    Assinar=False
)

ato_suspliq = make_ato_wrapper(
    conclusao_tipo='Homologação',
    modelo_nome='susf',
    prazo=0,
    marcar_pec=False,
    gigs=None,
    marcar_primeiro_destinatario=False,
    perito=True,
    descricao='Sobrestamento',
    Assinar=False
)

ato_prov = make_ato_wrapper(
    conclusao_tipo='Suspensão',
    modelo_nome='suspprov',
    prazo=0,
    marcar_pec=False,
    movimento=None,
    gigs="1/xs sob chip (sem responsavel)",
    marcar_primeiro_destinatario=False,
    perito=False,
    descricao='Aguarda principal',
    Assinar=False
)

ato_180 = make_ato_wrapper(
    conclusao_tipo='Sobrestamento',
    modelo_nome='x180',
    prazo=0,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False
)

ato_x90 = make_ato_wrapper(
    conclusao_tipo='Sobrestamento',
    modelo_nome='x90',
    prazo=0,
    marcar_pec=False,
    movimento=None,
    gigs="1/xs chip rosto",
    marcar_primeiro_destinatario=False,
    descricao='Aguarda reserva'
)

ato_pesqliq_original = make_ato_wrapper(
    conclusao_tipo='Homologação de Cálculos',
    modelo_nome='xsbacen',
    prazo=30,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='pesquisas para execucao',
    sigilo=True,
    atribuir_visibilidade_autor=True,
    intimar=False
)

ato_pesqliq = make_ato_wrapper(
    conclusao_tipo='Homologação de Cálculos',
    modelo_nome='xsbacen',
    prazo=30,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    sigilo=True,
    descricao='pesquisas para execucao',
    atribuir_visibilidade_autor=True,
    intimar=False
)

ato_calc2 = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xscalc2',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False
)

ato_meiosub = make_ato_wrapper(
    conclusao_tipo='Decisão Geral',
    modelo_nome='meiosub',
    prazo=None,
    marcar_pec=False,
    movimento='50071',
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False
)

ato_HCL = make_ato_wrapper(
    conclusao_tipo='Homologação de Cálculos',
    modelo_nome='HCCL',
    prazo=15,
    marcar_pec=False,
    movimento=False,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False
)

ato_presc = make_ato_wrapper(
    conclusao_tipo='Extinção',
    modelo_nome='ao-in',
    prazo=8,
    marcar_pec=True,
    movimento='7595',
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Prescrição Intercorrente'
)

ato_fal = make_ato_wrapper(
    conclusao_tipo='Sobrestamento',
    modelo_nome='xsfal',
    prazo=0,
    marcar_pec=False,
    movimento='50142',
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Falência'
)

ato_parcela = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xsparcof',
    prazo=12,
    marcar_pec=True,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False
)

ato_parcof = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='taparc',
    prazo=11,
    descricao='Falta parcela ou penhora mensal',
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False
)

ato_prev = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xprev',
    prazo=10,
    marcar_pec=False,
    marcar_primeiro_destinatario=True,
    descricao='tentativa prevjud'
)
ato_instc = make_ato_wrapper(
    conclusao_tipo='Admissibilidade',
    modelo_nome='instrumento em r',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Recebimento de agravo de Instrumento'
)
ato_laudo = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='Geral - Ciência do laudo pericial',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Ciência Laudo'
)

ato_esc = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='Conhecimento - Ciência dos esclarecimentos do Perito',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Ciência esclarecimentos'
)

ato_escliq = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='aos esclare',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Ciência esclarecimentos'
)

ato_datalocal = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='data da pericia',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Ciência dados perícia'
)

ato_gen = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome=None,
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Despacho'
)

ato_naocoaf = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='ere coaf',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Indefere COAF'
)

ato_naosimba = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='a - indeferime',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Indefere Simba'
)

ato_teim = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='e teimosinha',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    descricao='Teimosinha',
    intimar=False,
    sigilo=True
)

ato_inste = make_ato_wrapper(
    conclusao_tipo='Admissibilidade',
    modelo_nome='instrumento em a',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Recebimento de agravo de Instrumento'
)
ato_agpetidpj = make_ato_wrapper(
    conclusao_tipo='Admissibilidade',
    modelo_nome='o em idpj',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Recebimento de agravo de Petição em IDPJ'
)

ato_agpet = make_ato_wrapper(
    conclusao_tipo='Admissibilidade',
    modelo_nome='recebagp',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Recebimento de agravo de Petição'
)

ato_adesivo = make_ato_wrapper(
    conclusao_tipo='Admissibilidade',
    modelo_nome='recebade',
    prazo=8,
    marcar_pec=False,
    movimento=1059,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Recebimento de Recurso Adesivo'
)

ato_agpinter = make_ato_wrapper(
    conclusao_tipo='Admissibilidade',
    modelo_nome='o interloc',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Não-Recebimento de agravo de Petição'
)
ato_ceju = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='sse na rem',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Interesse CEJUSC'
)

ato_respcalc = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xrespcalc',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Contestar Cálculos'
)

ato_revel = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='revel -',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Revelia - ag prazo cálculos'
)

ato_assistente = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='de assis',
    prazo=1,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Admissão de Assistentes'
)

ato_concor = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='cia com os c',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Informar Concordância'
)

ato_ccs = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='e ccs',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='defere ccs'
)

ato_censec = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='e censec',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='defere censec'
)

ato_serp = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xserp',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='defere SERP'
)

ato_conv = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xconvx',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='despacho'
)

ato_prevjud = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='ere prevjud',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Defere Previdenciário'
)

ato_ed = make_ato_wrapper(
    conclusao_tipo='Embargos',
    modelo_nome=None,
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Sentença de ED'
)

_ato_regadv_base = make_ato_wrapper(
    conclusao_tipo='Despacho',
    descricao='Advogado impedido excluído - regularizar',
    modelo_nome='regadv',
    prazo=10,
    Assinar=True,
    inserir_conteudo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    destinatario='alvo',
    marcar_primeiro_destinatario=False,
)

_ato_regadv2_base = make_ato_wrapper(
    conclusao_tipo='Despacho',
    descricao='Advogado impedido excluído - regularizar',
    modelo_nome='regadv',
    intimar=False,
    Assinar=True,
    inserir_conteudo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
)


def _injetar_conteudo_regadv(kwargs, vinculos=None, conteudo_advdelete=None):
    """Injeta `inserir_conteudo` substituindo `--` pelo texto de `advdelete`."""
    if 'inserir_conteudo' not in kwargs and (vinculos is not None or conteudo_advdelete is not None):
        from .wrappers_anex import formatar_conteudo_advdelete
        from Fix.utils import substituir_marcador_por_conteudo

        conteudo = (
            conteudo_advdelete
            if conteudo_advdelete is not None
            else formatar_conteudo_advdelete(vinculos)
        )

        def _inserir_regadv(drv):
            return substituir_marcador_por_conteudo(
                driver=drv,
                conteudo_customizado=conteudo or '',
                debug=True,
                marcador='--',
            )

        kwargs['inserir_conteudo'] = _inserir_regadv


def ato_regadv(driver, vinculos=None, conteudo_advdelete=None, **kwargs):
    """Despacho de regularização quando a empresa-alvo TEM domicílio eletrônico.

    Preenche o marcador `--` do modelo `regadv` com o mesmo conteúdo formatado
    de `anex_advdelete` e restringe a intimação aos `destinatarios_alvo`.
    """
    if 'destinatarios_alvo' not in kwargs and vinculos:
        alvos = []
        for v in vinculos:
            if isinstance(v, dict):
                parte = (v.get('parte') or '').strip()
                if parte and parte not in alvos:
                    alvos.append(parte)
        if alvos:
            kwargs['destinatarios_alvo'] = alvos
    _injetar_conteudo_regadv(kwargs, vinculos=vinculos, conteudo_advdelete=conteudo_advdelete)
    return _ato_regadv_base(driver, **kwargs)


def ato_regadv2(driver, vinculos=None, conteudo_advdelete=None, **kwargs):
    """Despacho de regularização quando a empresa-alvo NÃO tem domicílio eletrônico.

    Preenche o marcador `--` do modelo `regadv` com o mesmo conteúdo formatado
    de `anex_advdelete`, com `intimar=False` e `Assinar=True`.
    """
    _injetar_conteudo_regadv(kwargs, vinculos=vinculos, conteudo_advdelete=conteudo_advdelete)
    return _ato_regadv2_base(driver, **kwargs)
