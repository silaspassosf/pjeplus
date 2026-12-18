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
    movimento='276',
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

ato_pgarantia = make_ato_wrapper(
    conclusao_tipo='Suspensão',
    modelo_nome='to da provisoria para',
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
    movimento='(196),(595)',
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
    modelo_nome='em idpj',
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
    movimento='(7154),(804),polo ativo',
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


# ────────────────────────────────────────────────────────────────
# Novos wrappers validados na árvore de modelos PJe (Grupo A + B)
# ────────────────────────────────────────────────────────────────

ato_cienc_pesq = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='resultado da pesquisa',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Execução - Ciência RESULTADO da pesquisa',
)

ato_cienc_rte = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='reclamante da peti',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Geral - Ciência à RECLAMANTE da petição para manifestação',
)

ato_cienc_parte = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='outra parte sob pena',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Geral - Manifeste-se sobre petição da OUTRA PARTE sob pena de preclusão',
)

ato_cienc_rda = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='reclamada da peti',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Geral - Ciência à RECLAMADA da petição para manifestação',
)

ato_ro_rda = make_ato_wrapper(
    conclusao_tipo='Admissibilidade',
    modelo_nome='conhecimento - recebimento de ro da reclamada',
    prazo=8,
    marcar_pec=False,
    movimento=1059,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Conhecimento - Recebimento de RO da reclamada',
)

ato_escl_nada = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='esclarecimentos do perito - nada',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Conhecimento - Após esclarecimentos do Perito - Nada a deferir',
)

ato_dilacao = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='geral - defere dila',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Geral - Defere DILAÇÃO de PRAZO',
)

ato_sniper = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='defere sniper',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=True,
    intimar=False,
    descricao='Execução - Defere SNIPER',
)

ato_escl_encerra = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='encerrada a instru',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Conhecimento - Ciência esclarecimentos - ENCERRADA A INSTRUÇÃO',
)

ato_encerra = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='encerrada a i',
    prazo=2,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Ciência esclarecimentos - Encerramento',
)

ato_penh_veic = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='defere penhora de ve',
    prazo=5,
    marcar_pec=True,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Execução - defere penhora de VEÍCULO',
)

ato_justif_aus = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='conhecimento - justificada a aus',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Conhecimento - Justificada a ausência - Arquivem-se',
)

ato_exig_aud = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='exiguidade de prazo',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Conhecimento - Exiguidade de prazo pra aud',
)

ato_aceita_calc = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='se aceitam c',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Liquidação - Informe(m) a(s) reclamada(s) se aceitam cálculos do exequente',
)

ato_emb_exec = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='defesa emb exec',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='E - Intimar apresentar defesa Emb Exec',
)

ato_infojud = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='defere infojud',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=True,
    intimar=False,
    descricao='Execução - Defere INFOJUD',
)

ato_cont_idpj = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='exequente da contesta',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Execução - Ciência ao exequente da CONTESTAÇÃO do IDPJ',
)

ato_per_cont = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='de perito cont',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Liquidação - NOMEAÇÃO de perito contábil',
)

ato_exclui_doc = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='de documentos - precl',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Conhecimento - Exclusão de documentos - preclusão',
)

ato_jucesp_idpj = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='ficha jucesp simplificada',
    prazo=10,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Execução - apresentar ficha JUCESP simplificada para IDPJ',
)

ato_jucesp = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='jucesp si',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='apresentar ficha jucesp',
)

ato_ag_oficio30 = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='por trinta dias',
    prazo=30,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Execução - Aguarde-se resposta ao OFÍCIO por TRINTA dias',
)

ato_prazo_meios = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='mais prazo para meios',
    prazo=10,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Execução - Defere mais prazo para meios',
)

ato_penh_rosto = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='defere penhora no rosto',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Execução - Defere penhora no ROSTO dos autos',
)

ato_desistencia = make_ato_wrapper(
    conclusao_tipo='Extinção',
    modelo_nome='de desist',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='3ª VTZS - C - Homologação de desistência',
)

ato_aditamento = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='recebo aditamento',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Conhecimento - Recebo aditamento - Notifiquem-se reclamadas',
)

ato_inicialsub = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='aditamento - a',
    prazo=2,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Conhecimento - intenção de aditamento - apresentar inicial substitutiva',
)

ato_impug_nada = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='quesitos complementares - nada',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Conhecimento - Após impugnação sem pedido de esclarecimentos e quesitos complementares - Nada a deferir',
)

ato_cartao = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='operadoras de cart',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Execução - Despacho com força de ofício para OPERADORAS DE CARTÃO DE CRÉDITO E PAGAMENTO',
)

ato_exames_perito = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='pedido de exames pelo perito',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Conhecimento - Intima reclamante de pedido de exames pelo perito médico',
)

ato_ro_rte = make_ato_wrapper(
    conclusao_tipo='Admissibilidade',
    modelo_nome='c - recebimento de ro de reclamante',
    prazo=8,
    marcar_pec=False,
    movimento=1059,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='C - Recebimento de RO de reclamante',
)

ato_ro_rte_jg = make_ato_wrapper(
    conclusao_tipo='Admissibilidade',
    modelo_nome='ro de reclamante - just',
    prazo=8,
    marcar_pec=False,
    movimento=1059,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Conhecimento - Recebimento de RO de RECLAMANTE - Justiça Gratuita',
)

ato_ro_ambas = make_ato_wrapper(
    conclusao_tipo='Admissibilidade',
    modelo_nome='conhecimento - recebimento de ros de ambas',
    prazo=8,
    marcar_pec=False,
    movimento=1059,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Conhecimento - Recebimento de ROs de ambas as partes',
)

ato_contestar_calc = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='intime-se reclamada contestar',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Liquidação - Intime-se RECLAMADA CONTESTAR cálculos',
)

ato_idpj_defere = make_ato_wrapper(
    conclusao_tipo='IDPJ',
    modelo_nome='idpj - sócios',
    prazo=15,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Execução - Defere instauração de IDPJ - SÓCIOS',
)

ato_acordo_descump = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='geral - informou descumprimento do acordo',
    prazo=15,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Geral - Informou DESCUMPRIMENTO do ACORDO',
)

ato_indef_aud_virtual = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='indefere aud virtual',
    prazo=1,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Dr. Victor - Indefere aud virtual',
)

ato_ratificar_acordo = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='reclamante ratificar acordo',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Conhecimento - Reclamante ratificar acordo noticiado',
)

ato_exti_acordo = make_ato_wrapper(
    conclusao_tipo='Extinção',
    modelo_nome='reputa cumprido acordo',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='3ª VTZS - L - Extinção reputa cumprido acordo',
)

ato_extiacordo = make_ato_wrapper(
    conclusao_tipo='Extinção',
    modelo_nome='extacor',
    prazo=8,
    marcar_pec=False,
    movimento='(196),(7635)',
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Extinto acordo',
)

ato_menos1ano = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='menos de um ano',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Execução - Indefere expediente realizado HÁ MENOS DE UM ANO',
)

ato_ja_realizados = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='ja realizados',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Execução - Expedientes JÁ REALIZADOS - medida SUB-ROGATÓRIA',
)

ato_renajud = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='defere renajud',
    prazo=30,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='Execução - Defere RENAJUD',
)

ato_idpjsusp = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='idpjsusp',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Execução - Indefere pesquisas - IDPJ suspende execução',
)

ato_dilacao_pgto = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='e - defere dila',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    descricao='E - Defere dilação prazo para pagamento',
)


# ────────────────────────────────────────────────────────────────
# Novos modelos PJe (pasta "Novos modelos Pet" — códigos únicos xp*)
# ────────────────────────────────────────────────────────────────

# --- Geral ---

ato_xp836 = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xp836',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xp836 Já decidido (836)',
)

ato_xpperurg = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xpperurg',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    perito=True,
    sigilo=False,
    descricao='xpperurg Urgência perito',
)

ato_xpcrte = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xpcrte',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    sigilo=False,
    descricao='xpcrte Ciência Rte s/ prazo',
)

ato_xpcrda = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xpcrda',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xpcrda Ciência Rda s/ prazo',
)

ato_xpnprazo = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xpnprazo',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xpnprazo Prazo em curso',
)

ato_xp112 = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xp112',
    prazo=10,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xp112 Renúncia 112 CPC',
)

ato_xpdil = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xpdil',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xpdil Dilação curta',
)

ato_xpratac = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xpratac',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xpratac Ratif. em aud.',
)

ato_xpmant = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xpmant',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xpmant Mantém (protestos)',
)

ato_xpatr5 = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xpatr5',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xpatr5 Atraso ínfimo (<5d)',
)

ato_xpacopad = make_ato_wrapper(
    conclusao_tipo='Sentença',
    modelo_nome='xpacopad',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xpacopad Acordo padrão',
)

ato_de_hte = make_ato_wrapper(
    conclusao_tipo='Sentença',
    modelo_nome='de hte',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='Sentença Homologação HTE',
)

# --- Conhecimento ---

ato_xptest = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xptest',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xptest Testem. fora SP',
)

ato_xpredj = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xpredj',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xpredj Redesigna julg.',
)

ato_xp765 = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xp765',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xp765 Indef. adiamento',
)

ato_xpdocrda = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xpdocrda',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xpdocrda Doc. novo Rda',
)

ato_xp185 = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xp185',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xp185 Hab. indiv. (185)',
)

ato_xphte = make_ato_wrapper(
    conclusao_tipo='Sentença',
    modelo_nome='xphte',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xphte Transação HTE',
)

ato_xp434 = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xp434',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xp434 Art. 434 tardios',
)

# --- Liquidação ---

ato_xp2dc = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xp2dc',
    prazo=2,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xp2dc Planilha 2d',
)

ato_xpcobf = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xpcobf',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    sigilo=False,
    descricao='xpcobf Obrig. cumprida',
)

# --- Execução ---

ato_xpcju = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xpcju',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    sigilo=False,
    descricao='xpcju Cert. juízo univ.',
)

ato_xpsisin = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xpsisin',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    sigilo=False,
    descricao='xpsisin Indícios atividade',
)

ato_xptema75 = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xptema75',
    prazo=8,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    sigilo=False,
    descricao='xptema75 Indef. Tema 75',
)

ato_xpsusp = make_ato_wrapper(
    conclusao_tipo='Suspensão',
    modelo_nome='xpsusp',
    prazo=None,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xpsusp Susp. autos princ.',
)

ato_xpargos = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xpargos',
    prazo=30,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    sigilo=False,
    descricao='xpargos SISBAJUD ARGOS',
)

ato_xpacopar = make_ato_wrapper(
    conclusao_tipo='Homologação de Acordo',
    modelo_nome='xpacopar',
    prazo=30,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=False,
    sigilo=False,
    descricao='xpacopar Acordo parcial',
)

ato_xprosto = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xprosto',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    sigilo=False,
    descricao='xprosto Rosto ofício vênia',
)

ato_xpserp = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xpserp',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    sigilo=False,
    descricao='xpserp Retorno SERPJUD',
)

ato_xprena = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='xprena',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    sigilo=False,
    descricao='xprena Retorno RENAJUD',
)

