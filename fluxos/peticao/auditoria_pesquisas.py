"""fluxos/peticao/auditoria_pesquisas.py — Auditoria de pesquisas patrimoniais na timeline (API-first).

Espelha 1:1 a lógica de `RoboPJE/src/robo/peticao/auditoria-pesquisas.ts` (expandida a partir de
`RoboPJE/src/modules/processo/check.ts`), verificando pesquisas já realizadas na timeline,
aplicando prazos por pesquisa (INFOJUD/RENAJUD/ARISP-ONR = 365d; SISBAJUD/Teimosinha = 180d;
demais = única vez) e gerando relatório inicial tagueado (completo ou complementar sem repetição).
"""

from __future__ import annotations

import html as _html
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

from fluxos.prazo.p2b_core import normalizar_texto
from fluxos.peticao.suporte_pet import get_module_logger

logger = get_module_logger(__name__)

TAG_RELATORIO_ATTR = 'data-pje-relatorio-pesquisas'

_RE_RELATORIO_ANTERIOR = re.compile(
    r'(?:data-pje-relatorio-pesquisas'
    r'|compulsando\s+os\s+autos,\s+verifico\s+que\s+(?:ja\s+foram\s+realizadas\s+as\s+seguintes\s+pesquisas|ainda\s+nao\s+foram\s+realizadas\s+pesquisas\s+patrimoniais)'
    r'|em\s+complemento\s+ao\s+relatorio\s+de\s+pesquisas\s+constante'
    r'|conforme\s+relatorio\s+de\s+pesquisas\s+ja\s+constante)',
    re.IGNORECASE,
)

_RE_EXPEDICAO_OU_FALHA = re.compile(
    r'\b(?:'
    r'expedicao|expedido|expedida|remessa\s+de\s+oficio|solicitacao\s+de\s+pesquisa'
    r'|impossibilidade|problemas?\s+tecnicos?|indisponibilidade\s+do\s+sistema|nao\s+foi\s+possivel'
    r')\b'
)

_RE_VERBO_PEDIDO_PESQ = re.compile(
    r'\b(?:'
    r'requer\w*|solicit\w*|pleite\w*|pugn\w*|postul\w*|expedi\w*|ofici\w*|pesquis\w*|consult\w*'
    r'|realiz\w*|determin\w*|defer\w*|utiliz\w*|ativ\w*|inclu\w*|cadastr\w*|bloque\w*|quebra|busca|diligenc\w*|convenios?|meios|prosseguimento'
    r')\b'
)

_RE_NEGACAO_PEDIDO_PESQ = re.compile(
    r'\b(?:'
    r'suspens\w*|cancel\w*|revog\w*|desbloque\w*|flexibiliz\w*|levantamento|nao\s+alcanca'
    r'|ja\s+(?:realizad\w*|deferid\w*|determinad\w*|expedid\w*|ordenad\w*|efetuad\w*|cumprid\w*|deferiu|determinou|houve)'
    r'|anteriormente\s+(?:requerid\w*|deferid\w*|determinad\w*|expedid\w*)'
    r'|foi\s+cumprid\w*|ineficacia\s+(?:parcial\s+)?da\s+constricao'
    r'|testamentos?\s+publicos?|registro\s+central\s+de\s+testamentos|rcto|colegio\s+notarial|inexistencia\s+de\s+testamento'
    r'|sem\s+prejuizo\s+d[eo]s?\s+(?:regular\s+)?(?:cumprimento|pesquisas?|diligencias?|convenios?|consultas?)'
    r')\b'
)

_RE_MENCAO_DESCRITIVA_BASES_PESQ = re.compile(
    r'\b(?:entre\s+as\s+bases\s+(?:ja\s+)?integradas|bases\s+(?:de\s+dados\s+)?(?:ja\s+)?integradas'
    r'|incorpora\s+bases\s+de\s+dados|sistemas?\s+integrad[oa]s?)\b'
)

_RE_CHAVE_PIX = re.compile(r'\bchaves?\s+pix\b')
_RE_PEDIDO_CHAVE_PIX_SISBAJUD = re.compile(
    r'(?:bloqueio|bloquear|expedicao|ordem|consulta|requer\w*|solicit\w*|pleite\w*|determin\w*|defer\w*)'
    r'[^.;\n]{0,140}\bchaves?\s+pix\b'
    r'|\bchaves?\s+pix\b[^.;\n]{0,140}(?:bloqueio|bloquear|sisbajud|modulo\s+de\s+localizacao|instituicoes\s+financeiras)'
)
_RE_TEIMOSINHA_EXPLICITA = re.compile(
    r'\b(?:teimosinha|repeticao\s+programada|reiteracao\s+automatica|reiteracoes\s+automaticas|bloqueio\s+permanente)\b'
)
_RE_OUTROS_REQUERIMENTOS = re.compile(
    r'\b(?:'
    r'suspensao\s+da\s+cnh|apreensao\s+da\s+cnh|cnh\s+e/?ou\s+passaporte|suspensao\s+d[eo]\s+passaporte'
    r'|criptoativos?|abcripto|bitcoin|corretoras?\s+(?:de\s+)?cripto'
    r'|protesto\s+da\s+decisao|certidao\s+para\s+protesto|protesto\s+judicial|protesto\s+d[eo]\s+credito'
    r'|medidas?\s+coercitivas?\s+atipicas?'
    r'|cartoes?\s+de\s+credito|operadoras?\s+de\s+cartao|maquininhas?'
    r'|quebra\s+de\s+sigilo\s+bancario'
    r')\b'
)
_PESQUISAS_COM_COMANDO_PROPRIO = frozenset({
    'sisbajud',
    'renajud',
    'arisp',
    'infojud',
    'cnib',
    'serasajud',
    'ccs',
    'censec',
    'crcjud',
    'sniper',
})


@dataclass
class ConfigPesquisaMonitorada:
    id: str
    nome: str
    politica: str  # 'prazo_dias' | 'unica_vez'
    prazo_dias: Optional[int]
    termos_peticao: list[str]
    termos_timeline: list[str]
    ativa: bool = True


CATALOGO_PESQUISAS_PADRAO: list[ConfigPesquisaMonitorada] = [
    ConfigPesquisaMonitorada(
        id='sisbajud',
        nome='SISBAJUD / Teimosinha',
        politica='prazo_dias',
        prazo_dias=180,
        termos_peticao=[r'\bsisbajud\b', r'\bteimosinha\b', r'\bbacenjud\b', r'\brepeticao\s+programada\b'],
        termos_timeline=[r'\bsisbajud\b', r'\bbacenjud\b', r'\bteimosinha\b', r'\bbloqueio\s+parcial\b', r'\bconsulta\s+negativa\s+sisbajud\b'],
    ),
    ConfigPesquisaMonitorada(
        id='infojud',
        nome='INFOJUD',
        politica='prazo_dias',
        prazo_dias=365,
        termos_peticao=[r'\binfojud\b', r'\bdirpf\b', r'\bdecred\b', r'\bdimob\b', r'\be[\s\-]?financeira\b'],
        termos_timeline=[r'\binfojud\b', r'\bdirpf\b', r'\bdecred\b', r'\bdimob\b', r'\be[\s\-]?financeira\b'],
    ),
    ConfigPesquisaMonitorada(
        id='renajud',
        nome='RENAJUD',
        politica='prazo_dias',
        prazo_dias=365,
        termos_peticao=[r'\brenajud\b'],
        termos_timeline=[r'\brenajud\b'],
    ),
    ConfigPesquisaMonitorada(
        id='arisp',
        nome='ARISP / ONR',
        politica='prazo_dias',
        prazo_dias=365,
        termos_peticao=[r'\barisp\b', r'\bonr\b', r'\bsrei\b', r'\bregistro\s+de\s+imoveis\b'],
        termos_timeline=[r'\barisp\b', r'\bonr\b', r'\bsrei\b', r'\bregistro\s+de\s+imoveis\b'],
    ),
    ConfigPesquisaMonitorada(
        id='ccs',
        nome='CCS',
        politica='unica_vez',
        prazo_dias=None,
        termos_peticao=[r'\bccs\b', r'\bcadastro\s+de\s+clientes\s+do\s+sistema\s+financeiro\b'],
        termos_timeline=[r'\bccs\b', r'\bcadastro\s+de\s+clientes\s+do\s+sistema\s+financeiro\b'],
    ),
    ConfigPesquisaMonitorada(
        id='censec',
        nome='CENSEC',
        politica='unica_vez',
        prazo_dias=None,
        termos_peticao=[r'\bcensec\b', r'\bcentral\s+notarial\b'],
        termos_timeline=[r'\bcensec\b', r'\bcentral\s+notarial\b'],
    ),
    ConfigPesquisaMonitorada(
        id='crcjud',
        nome='CRCJUD / SERPJUD',
        politica='unica_vez',
        prazo_dias=None,
        termos_peticao=[r'\bcrc[\s\-]?jud\b', r'\bserp[\s\-]?jud\b'],
        termos_timeline=[r'\bcrc[\s\-]?jud\b', r'\bserp[\s\-]?jud\b'],
    ),
    ConfigPesquisaMonitorada(
        id='sniper',
        nome='SNIPER',
        politica='unica_vez',
        prazo_dias=None,
        termos_peticao=[r'\bsniper\b'],
        termos_timeline=[r'\bsniper\b'],
    ),
    ConfigPesquisaMonitorada(
        id='cnib',
        nome='CNIB',
        politica='unica_vez',
        prazo_dias=None,
        termos_peticao=[r'\bcnib\b', r'\bindisponibilidade\s+de\s+bens\b'],
        termos_timeline=[r'\bcnib\b', r'\bindisponibilidade\s+(?:geral\s+)?de\s+bens\b', r'\bindisp\b'],
    ),
    ConfigPesquisaMonitorada(
        id='serasajud',
        nome='SERASAJUD',
        politica='unica_vez',
        prazo_dias=None,
        termos_peticao=[r'\bserasajud\b', r'\bserasa\b'],
        termos_timeline=[r'\bserasajud\b', r'\bserasa\b', r'\bapjur\b'],
    ),
    ConfigPesquisaMonitorada(
        id='prevjud',
        nome='PREVJUD',
        politica='unica_vez',
        prazo_dias=None,
        termos_peticao=[r'\bprevjud\b'],
        termos_timeline=[r'\bprevjud\b', r'\bdossie[_\s]extrato[_\s]cnis\b', r'\bextrato\s+cnis\b'],
    ),
    ConfigPesquisaMonitorada(
        id='cnseg',
        nome='CNSEG',
        politica='unica_vez',
        prazo_dias=None,
        termos_peticao=[r'\bcnseg\b'],
        termos_timeline=[r'\bcnseg\b'],
    ),
    ConfigPesquisaMonitorada(
        id='infoseg',
        nome='INFOSEG',
        politica='unica_vez',
        prazo_dias=None,
        termos_peticao=[r'\binfoseg\b'],
        termos_timeline=[r'\binfoseg\b'],
    ),
    ConfigPesquisaMonitorada(
        id='siscoaf',
        nome='SISCOAF / COAF',
        politica='unica_vez',
        prazo_dias=None,
        termos_peticao=[r'\bsiscoaf\b', r'\bcoaf\b'],
        termos_timeline=[r'\bsiscoaf\b', r'\bcoaf\b'],
    ),
    ConfigPesquisaMonitorada(
        id='simba',
        nome='SIMBA',
        politica='unica_vez',
        prazo_dias=None,
        termos_peticao=[r'\bsimba\b'],
        termos_timeline=[r'\bsimba\b'],
    ),
]


def carregar_catalogo_pesquisas(caminho_override: Optional[Path] = None) -> list[ConfigPesquisaMonitorada]:
    """Carrega o catálogo padrão, permitindo overrides opcionais via JSON."""
    base = [ConfigPesquisaMonitorada(**vars(c)) for c in CATALOGO_PESQUISAS_PADRAO]
    path = caminho_override or (Path(__file__).resolve().parent / 'pesquisas_config.json')
    if not path.exists():
        return base
    try:
        raw = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(raw, list):
            return base
        por_id = {c.id: c for c in base}
        ordem: list[str] = [c.id for c in base]
        for it in raw:
            if not isinstance(it, dict) or not it.get('id'):
                continue
            cid = str(it['id']).strip().lower()
            politica = 'prazo_dias' if str(it.get('politica') or '') == 'prazo_dias' else 'unica_vez'
            prazo_raw = it.get('prazo_dias')
            prazo_dias = int(prazo_raw) if (politica == 'prazo_dias' and prazo_raw is not None) else None
            cfg = ConfigPesquisaMonitorada(
                id=cid,
                nome=str(it.get('nome') or cid.upper()),
                politica=politica,
                prazo_dias=prazo_dias,
                termos_peticao=[str(x) for x in (it.get('termos_peticao') or [rf'\b{re.escape(cid)}\b'])],
                termos_timeline=[str(x) for x in (it.get('termos_timeline') or [rf'\b{re.escape(cid)}\b'])],
                ativa=bool(it.get('ativa', True)),
            )
            por_id[cid] = cfg
            if cid not in ordem:
                ordem.append(cid)
        return [por_id[k] for k in ordem]
    except Exception as e:
        logger.warning('[AUD_PESQ] Falha ao ler override %s: %s', path, e)
        return base


@dataclass
class OcorrenciaPesquisaTimeline:
    pesquisa_id: str
    pesquisa_nome: str
    id_unico: str
    id_doc: str
    data_iso: str
    data_br: str
    titulo: str
    is_anexo: bool = False
    eh_certidao_pesquisa: bool = False


@dataclass
class RelatorioAnteriorRef:
    id_unico: str
    id_doc: str
    data_iso: str
    data_br: str


@dataclass
class ResultadoAuditoriaTimeline:
    ocorrencias_por_pesquisa: dict[str, OcorrenciaPesquisaTimeline] = field(default_factory=dict)
    relatorio_anterior: Optional[RelatorioAnteriorRef] = None


@dataclass
class DecisaoPesquisasPatrimoniais:
    pedidas: list[str]
    deferiveis: list[str]
    indeferidas_prazo: list[tuple[ConfigPesquisaMonitorada, OcorrenciaPesquisaTimeline, int]]
    indeferidas_unica_vez: list[tuple[ConfigPesquisaMonitorada, OcorrenciaPesquisaTimeline]]
    relatorio_itens: list[OcorrenciaPesquisaTimeline]
    relatorio_anterior: Optional[RelatorioAnteriorRef]
    html_bloco_pos_vistos: str
    html_corpo_agrupado: Optional[str]
    pede_chave_pix_sisbajud: bool
    tem_outros_requerimentos: bool
    ids_indeferidos: list[str]
    plano_acao: str  # 'conv' | 'censec' | 'ccs' | 'sniper' | 'infojud' | 'serp' | 'teim' | 'renajud' | 'menos1ano' | 'ja_realizados' | 'nenhum'
    gigs_obs: Optional[str]
    gigs_extras: tuple[str, ...] = ()
    gigs_acoes: tuple[tuple[str, str, str], ...] = ()
    deferir_penhora_veiculo: bool = False
    placas_penhora_veiculo: tuple[str, ...] = ()
    especificar_veiculos_penhora: bool = False
    qtd_veiculos_penhora: int = 0
    pede_penhora_imovel: bool = False
    requer_sigilo: bool = False


def _extrair_data_iso_br(raw: Any) -> tuple[str, str]:
    s = str(raw or '').strip()
    m = re.search(r'(\d{4})-(\d{2})-(\d{2})', s)
    if m:
        iso = f'{m.group(1)}-{m.group(2)}-{m.group(3)}'
        br = f'{m.group(3)}/{m.group(2)}/{m.group(1)}'
        return iso, br
    m2 = re.search(r'(\d{2})/(\d{2})/(\d{4})', s)
    if m2:
        iso = f'{m2.group(3)}-{m2.group(2)}-{m2.group(1)}'
        br = f'{m2.group(1)}/{m2.group(2)}/{m2.group(3)}'
        return iso, br
    return '', ''


def _dias_entre(data_iso: str, hoje: Optional[date] = None) -> Optional[int]:
    if not data_iso or len(data_iso) < 10:
        return None
    try:
        dt = datetime.strptime(data_iso[:10], '%Y-%m-%d').date()
        ref = hoje or date.today()
        return max(0, (ref - dt).days)
    except Exception:
        return None


def _eh_certidao_devolucao_pesquisa(item: dict) -> bool:
    """Mesma heurística do check.ts para certidão de devolução de ordem / mandado de pesquisa patrimonial."""
    titulo = normalizar_texto(str(item.get('titulo') or ''))
    desc = normalizar_texto(f"{item.get('nomeDocumento') or ''} {item.get('descricao') or ''}")
    low = f'{titulo} {desc}'.strip()
    if _RE_EXPEDICAO_OU_FALHA.search(low):
        return False
    if any(
        k in low
        for k in (
            'devolucao de ordem',
            'devolucao de pesquisa',
            'ordem de pesquisa',
            'pesquisa patrimonial',
            'certidao de devolucao',
            'certidao de oficial',
            'oficial de justica',
        )
    ):
        return True
    if re.search(r'\bargos\b', low):
        return True
    return False


def _registrar_ocorrencia_mais_recente(
    mapa: dict[str, OcorrenciaPesquisaTimeline],
    oc: OcorrenciaPesquisaTimeline,
) -> None:
    prev = mapa.get(oc.pesquisa_id)
    if prev is None:
        mapa[oc.pesquisa_id] = oc
        return
    if oc.data_iso > prev.data_iso:
        mapa[oc.pesquisa_id] = oc
    elif oc.data_iso == prev.data_iso:
        if oc.eh_certidao_pesquisa and not prev.eh_certidao_pesquisa:
            # Na mesma data, prefere o ID da certidão de pesquisa pai (permite agrupar pesquisas da mesma certidão)
            mapa[oc.pesquisa_id] = oc
        elif not prev.eh_certidao_pesquisa and oc.is_anexo and not prev.is_anexo:
            # Fora de certidão de pesquisa, prefere o ID específico do anexo da pesquisa
            mapa[oc.pesquisa_id] = oc


def _casar_pesquisas_em_texto(
    texto_norm: str,
    catalogo: list[ConfigPesquisaMonitorada],
) -> list[ConfigPesquisaMonitorada]:
    encontradas: list[ConfigPesquisaMonitorada] = []
    if not texto_norm:
        return encontradas
    for cfg in catalogo:
        if not cfg.ativa:
            continue
        if any(re.search(pat, texto_norm) for pat in cfg.termos_timeline):
            encontradas.append(cfg)
    return encontradas


_RE_INSTAURACAO_IDPJ = re.compile(
    r'\b(?:'
    r'defiro\s+a\s+instauracao\s+do\s+incidente\s+de\s+desconsideracao'
    r'|instauracao\s+do\s+incidente\s+de\s+desconsideracao\s+da\s+personalidade'
    r'|instauro\s+o\s+incidente\s+de\s+desconsideracao'
    r'|instauracao\s+d[eo]\s+idpj'
    r'|(?:idpj|desconsideracao\s+da\s+personalidade)[^.\n]{0,180}suspendendo\s+o\s+feito'
    r'|art\.?\s*855[\-\s]*a,\s*§?\s*2[ºo°]?\s+da\s+clt'
    r')\b'
)
_RE_SENTENCA_IDPJ_CONTEUDO = re.compile(
    r'\b(?:'
    r'incidente\s+de\s+desconsideracao|desconsideracao\s+da\s+personalidade|idpj'
    r'|julgo\s+(?:procedente|improcedente|parcialmente\s+procedente)\s+o\s+incidente'
    r')\b'
)
_RE_TRANSITO_JULGADO = re.compile(r'\btransito\s+em\s+julgado\b')
_RE_MOV_JULG_IDPJ = re.compile(
    r'\b(?:julgad[oa]s?\s+(?:procedente|improcedente)|procedencia|improcedencia|extint[oa])\b'
    r'.{0,160}\b(?:incidente\s+de\s+desconsideracao|desconsideracao\s+da\s+personalidade|idpj)\b'
    r'|\b(?:incidente\s+de\s+desconsideracao|desconsideracao\s+da\s+personalidade|idpj)\b'
    r'.{0,160}\b(?:julgad[oa]s?\s+(?:procedente|improcedente)|procedencia|improcedencia)\b'
)
_QUANT_VEIC_OPT = (
    r'(?:(?:todos\s+os|referidos?|citados?|mencionados?|indicados?|supracitados?|'
    r'dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|quatorze|catorze|quinze|'
    r'dezesseis|dezessete|dezoito|dezenove|vinte|\d{1,3})\s+)?'
)
_RE_PLACA_VEICULO = re.compile(r'\b([A-Z]{3}-?[0-9][A-Z0-9][0-9]{2})\b')
_RE_PEDIDO_PENHORA_VEICULO = re.compile(
    r'\b(?:'
    r'penhora(?:,\s*avaliacao(?:\s+e\s+remocao)?)?\s+d[eo]s?\s+' + _QUANT_VEIC_OPT + r'veiculos?'
    r'|penhorar(?:,\s*avaliar(?:\s+e\s+(?:nomear\s+depositario|remover))?)?\s+(?:d[eo]s?\s+|os?\s+)?' + _QUANT_VEIC_OPT + r'veiculos?'
    r'|penhora\s+sobre\s+(?:os?\s+)?' + _QUANT_VEIC_OPT + r'veiculos?'
    r'|penhora\s+(?:dos?\s+)?direitos.{0,45}sobre\s+(?:os?\s+)?' + _QUANT_VEIC_OPT + r'veiculos?'
    r'|mandado\s+de\s+penhora.{0,60}veiculos?'
    r'|restricao\s+de\s+circulacao'
    r'|restricao\s+total\s+(?:sobre|no|nos)\s+(?:o\s+|os\s+)?' + _QUANT_VEIC_OPT + r'veiculos?'
    r'|penhora\s+d[eo]\s+veiculo'
    r'|remocao\s+d[eo]s?\s+' + _QUANT_VEIC_OPT + r'veiculos?'
    r')\b'
)
_RE_RENAJUD_CONSTRICAO_CONCRETA = re.compile(
    r'\b(?:'
    r'restricao\s+de\s+circulacao'
    r'|restricao\s+total'
    r'|restricao\s+de\s+transferencia'
    r'|bloqueio\s+de\s+circulacao'
    r'|veiculos?\s+de\s+placas?'
    r'|placa\s+[a-z]{3}-?[0-9][a-z0-9][0-9]{2}'
    r'|ambos\s+os\s+veiculos'
    r'|penhora(?:,\s*avaliacao(?:\s+e\s+remocao)?)?\s+d[eo]s?\s+' + _QUANT_VEIC_OPT + r'veiculos?'
    r'|veiculos?\s+indicados?\s+na\s+pesquisa\s+renajud'
    r')\b'
)
_RE_ARISP_PENHORA_CONCRETA = re.compile(
    r'\b(?:'
    r'penhora\s+d[eo]s?\s+(?:direitos\s+aquisitivos|imoveis|imovel|apartamentos?|terrenos?|matriculas?)'
    r'[^.;\n]{0,80}(?:indicad[oa]s?\s+na\s+pesquisa\s+arisp|pesquisa\s+arisp|arisp\s+(?:de\s+)?id)'
    r'|imoveis?\s+indicados?\s+na\s+pesquisa\s+arisp'
    r')\b'
)
_RE_INFOJUD_REFERENCIA_EXISTENTE = re.compile(
    r'\b(?:'
    r'(?:com\s+fundamento|com\s+base|conforme|segundo)\s+nos?\s+dados\s+d[ao]\s+(?:e-?financeira|infojud)'
    r'|(?:dados|extrato|informacoes)\s+d[ao]\s+(?:e-?financeira|infojud)\s+(?:de\s+)?id\b'
    r')\b'
)
_NUMEROS_EXTENSO_VEIC: dict[str, int] = {
    'um': 1, 'uma': 1, 'dois': 2, 'duas': 2, 'tres': 3,
    'quatro': 4, 'cinco': 5, 'seis': 6, 'sete': 7, 'oito': 8, 'nove': 9, 'dez': 10,
    'onze': 11, 'doze': 12, 'treze': 13, 'quatorze': 14, 'catorze': 14, 'quinze': 15,
    'dezesseis': 16, 'dezessete': 17, 'dezoito': 18, 'dezenove': 19, 'vinte': 20,
    'trinta': 30, 'quarenta': 40, 'cinquenta': 50,
}
_RE_QTD_VEIC_NUM = re.compile(
    r'\b(\d{1,3})\s*(?:\([^)]{1,25}\)\s*)?(?:veiculos?|automoveis?|carros?)\b'
)
_RE_QTD_VEIC_EXT = re.compile(
    r'\b(' + '|'.join(_NUMEROS_EXTENSO_VEIC.keys()) + r')\s+(?:veiculos?|automoveis?|carros?)\b'
)
_RE_PEDIDO_PENHORA_IMOVEL = re.compile(
    r'\b(?:'
    r'penhora\s+d[eo]s?\s+(?:direitos\s+aquisitivos|imovel|imoveis|apartamento|fracao\s+ideal|terreno)'
    r'|penhora\s+(?:sobre|do)\s+(?:o\s+)?(?:imovel|apartamento|bem\s+imovel)'
    r'|averbacao\s+da\s+penhora\s+na\s+(?:referida\s+)?matricula'
    r')\b'
)
_PREFIXOS_NAO_PLACA = frozenset({'OAB', 'CPF', 'CEP', 'ART', 'CID', 'CNJ', 'TRT', 'TST', 'CPC', 'CLT', 'IDP', 'PJE', 'TRF', 'STJ', 'STF'})

_MAPA_GIGS_PESQUISA: dict[str, str] = {
    'sisbajud': 'xs teimosinha',
    'infojud': 'xs infojud',
    'renajud': 'xs renajud',
    'arisp': 'xs arisp',
    'cnib': 'xs cnib',
    'serasajud': 'xs serasajud',
    'ccs': 'xs ccs',
    'censec': 'xs censec',
    'crcjud': 'xs serp',
    'sniper': 'xs sniper',
    'penhora_veiculo': 'xs penhora veiculo',
}
_PESQUISAS_SIGILOSAS = frozenset({'sisbajud', 'sniper', 'infojud'})
_IDS_ARGOS = frozenset({'sisbajud', 'renajud', 'arisp', 'cnib', 'serasajud', 'infojud'})


def extrair_pedido_penhora_veiculo(texto_peticao: str) -> tuple[bool, list[str]]:
    """Detecta pedido concreto de restrição/penhora de veículo(s) já localizado(s) e extrai suas placas."""
    if not texto_peticao:
        return False, []
    from fluxos.peticao.regras_execucao import _extrair_bloco_pedidos

    texto_norm = normalizar_texto(texto_peticao)
    bloco = _extrair_bloco_pedidos(texto_norm)
    tem_pedido = bool(_RE_PEDIDO_PENHORA_VEICULO.search(bloco))
    if not tem_pedido:
        return False, []

    placas: list[str] = []
    vistas: set[str] = set()
    # Extrai placas no texto original preservando maiúsculas (evita confundir com IDs/artigos)
    for m in _RE_PLACA_VEICULO.finditer(texto_peticao):
        raw = m.group(1).upper().replace('-', '')
        if raw[:3] in _PREFIXOS_NAO_PLACA:
            continue
        antes_curto = normalizar_texto(texto_peticao[max(0, m.start() - 25):m.start()])
        if 'placa anterior' in antes_curto or 'placa antiga' in antes_curto:
            continue
        # Confirma contexto de placa/veículo próximo (180 chars)
        ini = max(0, m.start() - 180)
        fim = min(len(texto_peticao), m.end() + 180)
        ctx = normalizar_texto(texto_peticao[ini:fim])
        if not any(k in ctx for k in ('placa', 'veiculo', 'renajud', 'chassi', 'ford', 'kia', 'fiat', 'honda', 'toyota', 'volkswagen', 'chevrolet', 'hyundai', 'renault', 'circulacao', 'transferencia', 'penhora')):
            continue
        if raw not in vistas:
            vistas.add(raw)
            placas.append(raw)
    return True, placas


def extrair_qtd_veiculos_penhora(texto_peticao: str, placas: Optional[list[str] | tuple[str, ...]] = None) -> int:
    """Estima a quantidade de veículos objeto do pedido de penhora (por placas, numeral ou extenso)."""
    maior = len([p for p in (placas or ()) if str(p).strip()])
    if not texto_peticao:
        return maior
    from fluxos.peticao.regras_execucao import _extrair_bloco_pedidos

    texto_norm = normalizar_texto(texto_peticao)
    bloco = _extrair_bloco_pedidos(texto_norm)
    for alvo in (bloco, texto_norm):
        achou_no_alvo = False
        for m in _RE_QTD_VEIC_NUM.finditer(alvo):
            try:
                v = int(m.group(1))
            except ValueError:
                continue
            if 0 < v <= 200:
                maior = max(maior, v)
                achou_no_alvo = True
        for m in _RE_QTD_VEIC_EXT.finditer(alvo):
            v = _NUMEROS_EXTENSO_VEIC.get(m.group(1), 0)
            if v > 0:
                maior = max(maior, v)
                achou_no_alvo = True
        if achou_no_alvo:
            break
    return maior


def pede_penhora_imovel_texto(texto_peticao: str) -> bool:
    """Retorna True se o bloco de pedidos requerer penhora de imóvel / direitos aquisitivos sobre imóvel."""
    if not texto_peticao:
        return False
    from fluxos.peticao.regras_execucao import _extrair_bloco_pedidos

    bloco = _extrair_bloco_pedidos(normalizar_texto(texto_peticao))
    return bool(_RE_PEDIDO_PENHORA_IMOVEL.search(bloco))


def _expediente_vencido_ou_fechado(exp: dict, hoje_iso: str) -> bool:
    if not isinstance(exp, dict):
        return False
    if exp.get('fechado') is True or exp.get('prazoVencido') is True:
        return True
    if exp.get('prazoVencido') is False:
        return False
    for campo in ('dataPrazoLegal', 'prazoLegal', 'dataFinalPrazo', 'dataPrazo'):
        val = str(exp.get(campo) or '').strip()
        if len(val) >= 10 and re.match(r'^\d{4}-\d{2}-\d{2}', val):
            return val[:10] < hoje_iso
    return False


def verificar_idpj_suspende_execucao_api(
    client: Any,
    id_proc: str,
    *,
    timeline: Optional[list[dict]] = None,
    expedientes: Optional[list[dict]] = None,
    max_atos_ler: int = 8,
    hoje: Optional[date] = None,
) -> tuple[bool, str]:
    """Verifica se há instauração de IDPJ em curso suspendendo a execução (art. 134, § 3º, CPC / art. 855-A, CLT):
    - Procura a decisão/despacho mais recente que instaurou IDPJ;
    - Busca movimento de procedência/improcedência do incidente na timeline (além da Sentença de IDPJ) como referência temporal;
    - Se NÃO houver julgamento (sentença/movimento de procedência/improcedência) posterior à instauração -> retorna (True, motivo);
    - Se houver julgamento posterior:
      * Se houver trânsito em julgado posterior -> (False, '');
      * Se o julgamento já ocorreu há > 30 dias e não há expediente vinculado por `idDocumento == id_sent` comprovadamente em aberto -> (False, '');
      * Só retorna (True, motivo) se existir expediente vinculado à própria sentença (ou criado em até 15 dias do julgamento recente <= 30d) ainda em aberto.
    """
    from fluxos.peticao.api.contexto_api import extrair_texto_documento_api, obter_timeline_documentos

    tl = timeline if timeline is not None else obter_timeline_documentos(client, id_proc, com_movimentos=True)
    if not tl:
        return False, ''

    def _chave_ord(doc: dict) -> tuple[str, int]:
        iso, _ = _extrair_data_iso_br(doc.get('data') or doc.get('dataInclusao') or doc.get('atualizadoEm'))
        did = str(doc.get('id') or doc.get('idDocumento') or '0').strip()
        return (iso or '', int(did) if did.isdigit() else 0)

    atos_judiciais: list[dict] = []
    certidoes_transito: list[dict] = []
    movs_julgamento_idpj: list[dict] = []
    for doc in tl:
        if not isinstance(doc, dict):
            continue
        tipo_norm = normalizar_texto(str(doc.get('tipo') or doc.get('tipoDocumento') or ''))
        tit_norm = normalizar_texto(str(doc.get('titulo') or doc.get('descricao') or ''))
        rotulo = f'{tipo_norm} {tit_norm}'
        if _RE_TRANSITO_JULGADO.search(rotulo):
            certidoes_transito.append(doc)
        if _RE_MOV_JULG_IDPJ.search(rotulo):
            movs_julgamento_idpj.append(doc)
        uid = str(doc.get('idUnicoDocumento') or '').strip()
        if not uid:
            continue
        if any(k in tipo_norm for k in ('decisao', 'sentenca', 'despacho')):
            atos_judiciais.append(doc)

    atos_judiciais.sort(key=_chave_ord, reverse=True)
    movs_julgamento_idpj.sort(key=_chave_ord, reverse=True)

    decisao_idpj: Optional[dict] = None
    sentenca_idpj: Optional[dict] = None
    lidos = 0
    for doc in atos_judiciais:
        if lidos >= max_atos_ler:
            break
        tipo_norm = normalizar_texto(str(doc.get('tipo') or doc.get('tipoDocumento') or ''))
        id_doc = str(doc.get('id') or doc.get('idDocumento') or '').strip()
        if not id_doc:
            continue
        if 'despacho' in tipo_norm and decisao_idpj is None and sentenca_idpj is None:
            tit_norm = normalizar_texto(str(doc.get('titulo') or ''))
            if 'idpj' not in tit_norm and 'desconsideracao' not in tit_norm:
                continue
        lidos += 1
        try:
            txt = extrair_texto_documento_api(client, id_proc, id_doc, timeout=12) if client else ''
        except Exception:
            txt = ''
        if not txt:
            continue
        txt_norm = normalizar_texto(txt)

        if 'sentenca' in tipo_norm and _RE_SENTENCA_IDPJ_CONTEUDO.search(txt_norm):
            if sentenca_idpj is None:
                sentenca_idpj = doc
            continue
        if _RE_INSTAURACAO_IDPJ.search(txt_norm):
            decisao_idpj = doc
            break

    if decisao_idpj is None:
        return False, ''

    chave_dec = _chave_ord(decisao_idpj)
    uid_dec = str(decisao_idpj.get('idUnicoDocumento') or decisao_idpj.get('id') or '').strip()

    mov_julg_post = next((m for m in movs_julgamento_idpj if _chave_ord(m)[0] >= chave_dec[0] and _chave_ord(m) > chave_dec), None)
    sent_post = sentenca_idpj if (sentenca_idpj is not None and _chave_ord(sentenca_idpj) > chave_dec) else None

    # Sem sentença nem movimento de julgamento de IDPJ posterior à decisão de instauração -> execução suspensa!
    if sent_post is None and mov_julg_post is None:
        return True, f'IDPJ instaurado na decisão ID {uid_dec} ainda sem sentença de julgamento'

    ref_julg = sent_post or mov_julg_post
    assert ref_julg is not None
    chave_julg = _chave_ord(ref_julg)
    # Se o movimento tem data mais recente, usa sua data como referência temporal
    if mov_julg_post is not None and _chave_ord(mov_julg_post)[0] > chave_julg[0]:
        chave_julg = _chave_ord(mov_julg_post)

    id_sent = str(sent_post.get('id') or sent_post.get('idDocumento') or '').strip() if sent_post else ''
    uid_sent = str((sent_post or ref_julg).get('idUnicoDocumento') or id_sent or ref_julg.get('id') or '').strip()

    # Se há certidão/movimento de trânsito em julgado posterior ao julgamento de IDPJ -> execução liberada!
    if any(_chave_ord(c) > chave_julg for c in certidoes_transito):
        return False, ''

    data_ref = hoje or date.today()
    hoje_iso = data_ref.isoformat()
    dias_desde_julg = _dias_entre(chave_julg[0], data_ref) if chave_julg[0] else None

    # Verifica expedientes vinculados especificamente à sentença de IDPJ
    exps_raw = expedientes
    if exps_raw is None and client:
        try:
            exps_raw = client.expedientes_processo(id_proc) or []
        except Exception as e:
            logger.debug('[AUD_PESQ] Falha ao consultar expedientes IDPJ proc=%s: %s', id_proc, e)
            exps_raw = []

    exps_ativos = [e for e in (exps_raw or []) if isinstance(e, dict) and not e.get('cancelado')]
    exps_sent_diretos = [
        e for e in exps_ativos
        if id_sent and str(e.get('idDocumento') or e.get('idDocumentoExpediente') or '').strip() == id_sent
    ]

    if exps_sent_diretos:
        if not all(_expediente_vencido_ou_fechado(e, hoje_iso) for e in exps_sent_diretos):
            return True, f'Prazo da sentença de IDPJ ID {uid_sent} ainda em curso'
        return False, ''

    # Sem expediente vinculado diretamente ao ID da sentença:
    # Se o julgamento (sentença/movimento de procedência/improcedência) já ocorreu há > 30 dias -> NUNCA acusa prazo em aberto!
    if dias_desde_julg is not None and dias_desde_julg > 30:
        return False, ''

    # Para julgamento recente (<= 30 dias), aceita apenas expedientes criados numa janela de até 15 dias após o julgamento
    exps_janela: list[dict] = []
    if chave_julg[0]:
        for e in exps_ativos:
            e_iso, _ = _extrair_data_iso_br(e.get('dataCriacao') or e.get('dataExpedicao') or e.get('data'))
            if not e_iso or e_iso < chave_julg[0]:
                continue
            try:
                delta_exp = (date.fromisoformat(e_iso) - date.fromisoformat(chave_julg[0])).days
            except ValueError:
                continue
            if 0 <= delta_exp <= 15:
                exps_janela.append(e)

    if exps_janela:
        if not all(_expediente_vencido_ou_fechado(e, hoje_iso) for e in exps_janela):
            return True, f'Prazo da sentença de IDPJ ID {uid_sent} ainda em curso'
        return False, ''

    # Julgamento muito recente (<= 15 dias) ainda sem expediente fechado/vencido -> cautela
    if dias_desde_julg is not None and dias_desde_julg <= 15:
        return True, f'Sentença de IDPJ ID {uid_sent} recente ({dias_desde_julg}d) ainda sem expediente vencido'

    return False, ''


def auditar_pesquisas_timeline_api(
    client: Any,
    id_proc: str,
    catalogo: Optional[list[ConfigPesquisaMonitorada]] = None,
    *,
    timeline: Optional[list[dict]] = None,
    max_certidoes_ler: int = 4,
    max_despachos_relatorio: int = 5,
) -> ResultadoAuditoriaTimeline:
    """Varre a timeline (expandindo check.ts) e detecta pesquisas já realizadas + relatório anterior tagueado."""
    from fluxos.peticao.api.contexto_api import extrair_texto_documento_api, obter_timeline_documentos

    cats = catalogo if catalogo is not None else carregar_catalogo_pesquisas()
    tl = timeline if timeline is not None else obter_timeline_documentos(client, id_proc)
    if not tl:
        return ResultadoAuditoriaTimeline()

    mapa: dict[str, OcorrenciaPesquisaTimeline] = {}
    certidoes_para_ler: list[tuple[str, dict]] = []
    despachos_candidatos: list[dict] = []

    for doc in tl:
        if not isinstance(doc, dict):
            continue
        uid = str(doc.get('idUnicoDocumento') or '').strip()
        id_doc = str(doc.get('id') or doc.get('idDocumento') or '').strip()
        tipo_norm = normalizar_texto(str(doc.get('tipo') or doc.get('tipoDocumento') or ''))
        titulo_raw = str(doc.get('titulo') or '').strip()
        titulo_norm = normalizar_texto(titulo_raw)
        desc_norm = normalizar_texto(f"{doc.get('nomeDocumento') or ''} {doc.get('descricao') or ''}")
        polo_norm = normalizar_texto(str(doc.get('tipoPolo') or doc.get('polo') or ''))
        papel_norm = normalizar_texto(str(doc.get('papelUsuarioDocumento') or ''))
        data_iso, data_br = _extrair_data_iso_br(doc.get('data') or doc.get('dataInclusao') or doc.get('atualizadoEm'))

        # 1) Guarda despachos/decisões assinados (com data e uid) para detectar relatório anterior tagueado
        if uid and data_iso and ('despacho' in tipo_norm or 'decisao' in tipo_norm):
            despachos_candidatos.append(doc)
            continue

        # 2) Ignora petições das partes / advogados
        if polo_norm in ('ativo', 'passivo') or papel_norm == 'advogado':
            continue

        low = f'{tipo_norm} {titulo_norm} {desc_norm}'.strip()

        # 3) Analisa anexos do documento (ex.: Restrição no SERASAJUD, CNIB, SISBAJUD, DOSSIE_Extrato_CNIS)
        eh_cert_pesq_pai = bool(uid and _eh_certidao_devolucao_pesquisa(doc))
        anexos = doc.get('anexos') if isinstance(doc.get('anexos'), list) else []
        for ax in anexos:
            if not isinstance(ax, dict):
                continue
            ax_tit = str(ax.get('titulo') or ax.get('nomeDocumento') or '').strip()
            ax_norm = normalizar_texto(f"{ax_tit} {ax.get('descricao') or ''}")
            if not ax_norm or _RE_EXPEDICAO_OU_FALHA.search(ax_norm):
                continue
            # Quando o documento pai é certidão de pesquisa/devolução, usa o ID e data da certidão pai para agrupar no relatório
            ax_uid = uid if eh_cert_pesq_pai else str(ax.get('idUnicoDocumento') or uid or id_doc).strip()
            ax_id = id_doc if eh_cert_pesq_pai else str(ax.get('id') or id_doc).strip()
            ax_iso, ax_br = _extrair_data_iso_br(ax.get('data') or ax.get('atualizadoEm') or data_iso)
            oc_iso = (data_iso or ax_iso) if eh_cert_pesq_pai else (ax_iso or data_iso)
            oc_br = (data_br or ax_br) if eh_cert_pesq_pai else (ax_br or data_br)
            for cfg in _casar_pesquisas_em_texto(ax_norm, cats):
                _registrar_ocorrencia_mais_recente(
                    mapa,
                    OcorrenciaPesquisaTimeline(
                        pesquisa_id=cfg.id,
                        pesquisa_nome=cfg.nome,
                        id_unico=ax_uid,
                        id_doc=ax_id,
                        data_iso=oc_iso,
                        data_br=oc_br,
                        titulo=titulo_raw if eh_cert_pesq_pai else (ax_tit or titulo_raw),
                        is_anexo=True,
                        eh_certidao_pesquisa=eh_cert_pesq_pai,
                    ),
                )

        # 4) Ignora certidões de expedição ou impossibilidade/problemas técnicos para o documento principal
        if _RE_EXPEDICAO_OU_FALHA.search(low):
            continue

        # 5) Match direto no título/descrição do documento principal (ex.: Teimosinha, BLOQUEIO PARCIAL, CNSEG, PREVJUD)
        if uid and data_iso:
            for cfg in _casar_pesquisas_em_texto(low, cats):
                _registrar_ocorrencia_mais_recente(
                    mapa,
                    OcorrenciaPesquisaTimeline(
                        pesquisa_id=cfg.id,
                        pesquisa_nome=cfg.nome,
                        id_unico=uid,
                        id_doc=id_doc,
                        data_iso=data_iso,
                        data_br=data_br,
                        titulo=titulo_raw,
                        is_anexo=False,
                        eh_certidao_pesquisa=eh_cert_pesq_pai,
                    ),
                )

        # 6) Marca certidões de devolução de ordem de pesquisa / mandado de oficial para leitura de conteúdo
        if id_doc and uid and data_iso and _eh_certidao_devolucao_pesquisa(doc):
            certidoes_para_ler.append((data_iso, doc))

    # Lê as certidões de devolução de pesquisa / oficial mais recentes para extrair convênios internos (ARGOS, mandados)
    certidoes_para_ler.sort(key=lambda x: x[0], reverse=True)
    for data_iso, doc in certidoes_para_ler[:max_certidoes_ler]:
        id_doc = str(doc.get('id') or doc.get('idDocumento') or '').strip()
        uid = str(doc.get('idUnicoDocumento') or '').strip()
        _, data_br = _extrair_data_iso_br(data_iso)
        titulo_raw = str(doc.get('titulo') or '').strip()
        try:
            txt_cert = extrair_texto_documento_api(client, id_proc, id_doc, timeout=15) if client else ''
        except Exception as e:
            logger.debug('[AUD_PESQ] Falha ao ler certidao %s: %s', id_doc, e)
            txt_cert = ''
        if not txt_cert:
            continue
        txt_norm = normalizar_texto(txt_cert)
        # Só considera certidão de oficial se realmente tratar de pesquisa patrimonial / ferramentas digitais
        if 'oficial de justica' in normalizar_texto(titulo_raw):
            if not any(k in txt_norm for k in ('ferramentas digitais', 'pesquisa patrimonial', 'sisbajud', 'renajud', 'infojud', 'cnib', 'serasajud', 'arisp')):
                continue
        for cfg in _casar_pesquisas_em_texto(txt_norm, cats):
            _registrar_ocorrencia_mais_recente(
                mapa,
                OcorrenciaPesquisaTimeline(
                    pesquisa_id=cfg.id,
                    pesquisa_nome=cfg.nome,
                    id_unico=uid,
                    id_doc=id_doc,
                    data_iso=data_iso,
                    data_br=data_br,
                    titulo=titulo_raw,
                    is_anexo=False,
                    eh_certidao_pesquisa=True,
                ),
            )

    # Detecta relatório de pesquisas já inserido em despacho/decisão anterior (mais recente)
    relatorio_anterior: Optional[RelatorioAnteriorRef] = None
    despachos_candidatos.sort(
        key=lambda d: _extrair_data_iso_br(d.get('data') or d.get('dataInclusao') or d.get('atualizadoEm'))[0],
        reverse=True,
    )
    for doc in despachos_candidatos[:max_despachos_relatorio]:
        id_doc = str(doc.get('id') or doc.get('idDocumento') or '').strip()
        uid = str(doc.get('idUnicoDocumento') or '').strip()
        data_iso, data_br = _extrair_data_iso_br(doc.get('data') or doc.get('dataInclusao') or doc.get('atualizadoEm'))
        if not id_doc or not uid:
            continue
        try:
            txt_desp = extrair_texto_documento_api(client, id_proc, id_doc, timeout=12) if client else ''
        except Exception:
            txt_desp = ''
        if not txt_desp:
            continue
        if _RE_RELATORIO_ANTERIOR.search(txt_desp) or _RE_RELATORIO_ANTERIOR.search(normalizar_texto(txt_desp)):
            relatorio_anterior = RelatorioAnteriorRef(
                id_unico=uid,
                id_doc=id_doc,
                data_iso=data_iso,
                data_br=data_br,
            )
            break

    return ResultadoAuditoriaTimeline(
        ocorrencias_por_pesquisa=mapa,
        relatorio_anterior=relatorio_anterior,
    )


def eh_pedido_bloqueio_chave_pix_sisbajud(texto_peticao: str) -> bool:
    """Identifica pedido contextual de bloqueio de chave(s) PIX via SISBAJUD."""
    if not texto_peticao:
        return False
    from fluxos.peticao.regras_execucao import _extrair_bloco_pedidos

    bloco = _extrair_bloco_pedidos(normalizar_texto(texto_peticao))
    if not _RE_CHAVE_PIX.search(bloco):
        return False
    if 'sisbajud' not in bloco and 'modulo de localizacao' not in bloco and 'bloqueio' not in bloco:
        return False
    for m in _RE_CHAVE_PIX.finditer(bloco):
        ini = max(0, m.start() - 220)
        fim = min(len(bloco), m.end() + 220)
        trecho = bloco[ini:fim]
        if re.search(r'\b(?:desbloque\w*|cancel\w*|revog\w*|suspens\w*)\s+(?:de\s+|das?\s+)?chaves?\s+pix\b', trecho):
            continue
        if _RE_PEDIDO_CHAVE_PIX_SISBAJUD.search(trecho):
            return True
    return False


def tem_outros_requerimentos_sem_comando(
    texto_peticao: str,
    deferiveis: list[str],
    pedidas: list[str],
) -> bool:
    """Retorna True se houver pedidos na petição que não são abarcados por comando próprio no despacho."""
    if any(pid not in _PESQUISAS_COM_COMANDO_PROPRIO for pid in deferiveis):
        return True
    if any(pid not in _PESQUISAS_COM_COMANDO_PROPRIO for pid in pedidas):
        return True
    if not texto_peticao:
        return False
    from fluxos.peticao.regras_execucao import _extrair_bloco_pedidos

    bloco = _extrair_bloco_pedidos(normalizar_texto(texto_peticao))
    for m in _RE_OUTROS_REQUERIMENTOS.finditer(bloco):
        ini = max(0, m.start() - 200)
        fim = min(len(bloco), m.end() + 200)
        if _RE_VERBO_PEDIDO_PESQ.search(bloco[ini:fim]):
            return True
    return False


def _extrair_sentenca_ao_redor(texto: str, start: int, end: int, max_dist: int = 200) -> str:
    """Retorna apenas a sentença (delimitada por ponto final ou quebra de linha) que contém [start, end],
    evitando que frases ou seções vizinhas contaminem a checagem de negação/histórico."""
    lim_esq = max(0, start - max_dist)
    lim_dir = min(len(texto), end + max_dist)
    esq = texto.rfind('.', lim_esq, start)
    esq_nl = texto.rfind('\n', lim_esq, start)
    ini = max(lim_esq, (max(esq, esq_nl) + 1) if max(esq, esq_nl) >= 0 else lim_esq)
    dir_p = texto.find('.', end, lim_dir)
    dir_nl = texto.find('\n', end, lim_dir)
    cands = [p for p in (dir_p, dir_nl) if p >= 0]
    fim = min(cands) if cands else lim_dir
    return texto[ini:fim]


def extrair_pesquisas_pedidas(
    texto_peticao: str,
    catalogo: Optional[list[ConfigPesquisaMonitorada]] = None,
    *,
    modo_contextual: bool = False,
) -> list[str]:
    """Extrai quais pesquisas do catálogo estão efetivamente sendo PEDIDAS na petição
    (excluindo menções de histórico, suspensão, chave PIX isolada ou ressalvas 'sem prejuízo' / 'já deferidas').
    Quando `modo_contextual=True` (pós-despacho de indicação de meios), se o bloco formal de pedidos não
    encontrar nada, faz uma segunda passagem sobre o texto completo aceitando menções válidas fora de
    negações/menções descritivas."""
    if not texto_peticao:
        return []
    from fluxos.peticao.regras_execucao import _extrair_bloco_pedidos

    cats = catalogo if catalogo is not None else carregar_catalogo_pesquisas()
    texto_norm = normalizar_texto(texto_peticao)
    bloco = _extrair_bloco_pedidos(texto_norm)

    def _varrer(alvo: str, exigir_verbo: bool) -> list[str]:
        encontradas: list[str] = []
        for cfg in cats:
            if not cfg.ativa:
                continue
            encontrou_pedido = False
            for pat in cfg.termos_peticao:
                for m in re.finditer(pat, alvo):
                    sentenca = _extrair_sentenca_ao_redor(alvo, m.start(), m.end(), max_dist=200)
                    if _RE_NEGACAO_PEDIDO_PESQ.search(sentenca):
                        continue
                    if _RE_MENCAO_DESCRITIVA_BASES_PESQ.search(sentenca):
                        continue
                    if cfg.id == 'sisbajud' and _RE_CHAVE_PIX.search(sentenca) and not _RE_TEIMOSINHA_EXPLICITA.search(sentenca):
                        continue
                    if cfg.id == 'renajud' and _RE_RENAJUD_CONSTRICAO_CONCRETA.search(sentenca):
                        # Pedido concreto de restrição/penhora sobre veículo já localizado não é reiteração de pesquisa RENAJUD
                        continue
                    if cfg.id == 'arisp' and _RE_ARISP_PENHORA_CONCRETA.search(sentenca):
                        # Pedido concreto de penhora de imóvel já localizado na ARISP não é nova consulta ARISP
                        continue
                    if cfg.id == 'infojud' and _RE_INFOJUD_REFERENCIA_EXISTENTE.search(sentenca):
                        # Menção aos dados já obtidos da e-Financeira/INFOJUD como fundamento de outro pedido não é nova pesquisa INFOJUD
                        continue
                    if not exigir_verbo:
                        encontrou_pedido = True
                        break
                    if cfg.id == 'sisbajud':
                        if _RE_VERBO_PEDIDO_PESQ.search(sentenca):
                            encontrou_pedido = True
                            break
                        continue
                    ini = max(0, m.start() - 220)
                    fim = min(len(alvo), m.end() + 220)
                    trecho = alvo[ini:fim]
                    if _RE_VERBO_PEDIDO_PESQ.search(trecho):
                        encontrou_pedido = True
                        break
                if encontrou_pedido:
                    break
            if encontrou_pedido:
                encontradas.append(cfg.id)
        return encontradas

    pedidas = _varrer(bloco, exigir_verbo=True)
    if not pedidas and modo_contextual:
        pedidas = _varrer(texto_norm, exigir_verbo=True)
        if not pedidas:
            pedidas = _varrer(texto_norm, exigir_verbo=False)
    return pedidas


_ESTILO_P_JUST = 'text-align: justify; text-indent: 2em; margin-bottom: 8px;'
_ESTILO_P_LISTA = 'text-align: justify; margin-left: 2em; margin-bottom: 8px;'


def _p_just(conteudo: str) -> str:
    return f'<p style="{_ESTILO_P_JUST}">{conteudo}</p>'


def _formatar_pontos_letras(pontos: list[str]) -> list[str]:
    """Formata os pontos deliberativos com paragrafação, texto justificado e letras a), b), c)... quando há 2+ pontos."""
    limpos = [p.strip() for p in pontos if p and p.strip()]
    if not limpos:
        return []
    if len(limpos) == 1:
        return [_p_just(limpos[0])]
    saida: list[str] = []
    for idx, txt in enumerate(limpos):
        letra = chr(ord('a') + idx) if idx < 26 else str(idx + 1)
        saida.append(_p_just(f'<strong>{letra})</strong> {txt}'))
    return saida


def _formatar_linhas_relatorio_pesquisas(ocs: list[OcorrenciaPesquisaTimeline]) -> list[str]:
    """Agrupa pesquisas da mesma certidão (id_unico, data_br) numa única linha do relatório."""
    grupos: list[tuple[str, str, list[OcorrenciaPesquisaTimeline]]] = []
    idx_por_chave: dict[tuple[str, str], int] = {}
    for oc in ocs:
        chave = (oc.id_unico or '', oc.data_br or '')
        if chave in idx_por_chave:
            grupos[idx_por_chave[chave]][2].append(oc)
        else:
            idx_por_chave[chave] = len(grupos)
            grupos.append((oc.id_unico or '', oc.data_br or '', [oc]))

    linhas: list[str] = []
    for i, (id_unico, data_br, itens) in enumerate(grupos, 1):
        nomes = ', '.join(dict.fromkeys(_html.escape(o.pesquisa_nome) for o in itens))
        eh_cert = any(o.eh_certidao_pesquisa for o in itens) or len(itens) > 1
        if eh_cert:
            linhas.append(f'{i}. {nomes} - certidão ID {_html.escape(id_unico)} - {_html.escape(data_br)}')
        else:
            linhas.append(f'{i}. {nomes}, ID {_html.escape(id_unico)}, {_html.escape(data_br)}')
    return linhas


def gerar_html_relatorio_pesquisas(
    auditoria: ResultadoAuditoriaTimeline,
    *,
    indeferidas_unica_vez: Optional[list[tuple[ConfigPesquisaMonitorada, OcorrenciaPesquisaTimeline]]] = None,
    indeferidas_prazo: Optional[list[tuple[ConfigPesquisaMonitorada, OcorrenciaPesquisaTimeline, int]]] = None,
    incluir_indeferimento_parcial: bool = False,
    hoje: Optional[date] = None,
) -> tuple[str, list[OcorrenciaPesquisaTimeline]]:
    """Monta o HTML tagueado do relatório inicial (completo ou complementar sem repetir histórico)."""
    ref_hoje = (hoje or date.today()).isoformat()
    todas_ocs = sorted(
        auditoria.ocorrencias_por_pesquisa.values(),
        key=lambda o: (o.data_iso or '', o.pesquisa_nome),
        reverse=True,
    )
    rel_ant = auditoria.relatorio_anterior

    partes_html: list[str] = []
    if rel_ant:
        novas = [o for o in todas_ocs if o.data_iso and rel_ant.data_iso and o.data_iso > rel_ant.data_iso]
        itens_exibidos = novas
        attr_ref = f' data-pje-relatorio-ref="{_html.escape(rel_ant.id_unico)}"'
        if novas:
            linhas = _formatar_linhas_relatorio_pesquisas(novas)
            corpo_lista = ';<br/>'.join(linhas) + '.'
            partes_html.append(
                f'<div {TAG_RELATORIO_ATTR}="1" data-pje-relatorio-modo="complementar"{attr_ref} data-pje-relatorio-data="{ref_hoje}">'
                f'<p style="{_ESTILO_P_JUST}">Em complemento ao relatório de pesquisas constante do despacho de ID {_html.escape(rel_ant.id_unico)} ({_html.escape(rel_ant.data_br)}), verifico que foram realizadas posteriormente as seguintes pesquisas:</p>'
                f'<p style="{_ESTILO_P_LISTA}">{corpo_lista}</p>'
                f'</div>'
            )
        else:
            partes_html.append(
                f'<div {TAG_RELATORIO_ATTR}="1" data-pje-relatorio-modo="complementar"{attr_ref} data-pje-relatorio-data="{ref_hoje}">'
                f'<p style="{_ESTILO_P_JUST}">Conforme relatório de pesquisas já constante do despacho de ID {_html.escape(rel_ant.id_unico)} ({_html.escape(rel_ant.data_br)}), não houve novas pesquisas realizadas posteriormente nos autos.</p>'
                f'</div>'
            )
    else:
        itens_exibidos = todas_ocs
        if todas_ocs:
            linhas = _formatar_linhas_relatorio_pesquisas(todas_ocs)
            corpo_lista = ';<br/>'.join(linhas) + '.'
            partes_html.append(
                f'<div {TAG_RELATORIO_ATTR}="1" data-pje-relatorio-modo="completo" data-pje-relatorio-data="{ref_hoje}">'
                f'<p style="{_ESTILO_P_JUST}">Compulsando os autos, verifico que já foram realizadas as seguintes pesquisas:</p>'
                f'<p style="{_ESTILO_P_LISTA}">{corpo_lista}</p>'
                f'</div>'
            )
        else:
            partes_html.append(
                f'<div {TAG_RELATORIO_ATTR}="1" data-pje-relatorio-modo="completo" data-pje-relatorio-data="{ref_hoje}">'
                f'<p style="{_ESTILO_P_JUST}">Compulsando os autos, verifico que ainda não foram realizadas pesquisas patrimoniais anteriores nos autos.</p>'
                f'</div>'
            )

    if incluir_indeferimento_parcial:
        if indeferidas_unica_vez:
            desc_un = ', '.join(
                f'{_html.escape(cfg.nome)} (ID {_html.escape(oc.id_unico)}, {_html.escape(oc.data_br)})'
                for cfg, oc in indeferidas_unica_vez
            )
            partes_html.append(
                f'<p>Indefiro a reiteração de {desc_un}, por se tratar de expediente(s) já realizado(s) nos autos, nos termos do art. 765 da CLT e parágrafo único do art. 370 do CPC.</p>'
            )
        if indeferidas_prazo:
            desc_pr = ', '.join(
                f'{_html.escape(cfg.nome)} (ID {_html.escape(oc.id_unico)}, {_html.escape(oc.data_br)} — prazo mínimo de {cfg.prazo_dias} dias)'
                for cfg, oc, _dias in indeferidas_prazo
            )
            partes_html.append(
                f'<p>Indefiro, por ora, a reiteração de {desc_pr}, uma vez que realizado(s) há menos do lapso temporal aplicável, nos termos do art. 765 da CLT e parágrafo único do art. 370 do CPC.</p>'
            )

    return '\n'.join(partes_html), itens_exibidos


_ORDEM_ARGOS: list[tuple[str, str]] = [
    ('sisbajud', 'SISBAJUD'),
    ('renajud', 'RENAJUD'),
    ('arisp', 'ARISP'),
    ('infojud', 'INFOJUD'),
    ('cnib', 'CNIB'),
    ('serasajud', 'SERASAJUD'),
]

_CLAUSULA_SIGILO_DADOS = (
    'juntando-se aos autos os documentos obtidos com visibilidade apenas aos advogados habilitados, '
    'ficando, desde já, proibida a sua reprodução, total ou parcial, inclusive para utilização em outros processos, '
    'sob as penas do art. 153, § 1-A, do Código Penal combinado com o art. 198 do CTN, '
    'ressaltando-se que os litigantes responderão legalmente em caso de divulgação e/ou disponibilização indevida '
    'de dados protegidos por sigilo.'
)


def _formatar_lista_pt(itens: list[str]) -> str:
    if not itens:
        return ''
    if len(itens) == 1:
        return itens[0]
    return ', '.join(itens[:-1]) + ' e ' + itens[-1]


_TEXTO_INDEF_CHAVE_PIX = (
    'Indefiro o bloqueio de chave pix via SISBAJUD, pois não se trata de funcionalidade presente no sistema.'
)
_TEXTO_DEMAIS_REQUERIMENTOS = (
    'Demais requerimentos poderão ser reiterados caso infrutífera(s) a(s) medida(s).'
)
_TEXTO_ADVERTENCIA_SUBROGATORIA = (
    'Informo, ainda, reiteração de medida sub-rogatória já empregada, desprovido de novo fundamento, '
    'será apenas juntado independente de despacho, em respeito ao art. 878 da CLT, eis que é obrigação '
    'da parte promover a execução.'
)
_TEXTO_PRAZO_8_DIAS_MEIOS = (
    'Concedo o prazo de OITO dias para apresentação de meios eficazes para prosseguimento, '
    'sob pena de sobrestamento do feito e fluência do prazo prescricional.'
)


def detectar_inversao_polo_execucao(texto_peticao: str = '', polo_peticao: str = '') -> bool:
    """Detecta inversão de polo na execução (reclamada / patrono da reclamada executando o reclamante)."""
    p_norm = normalizar_texto(polo_peticao or '')
    if p_norm in ('p', 'passivo', 'reu', 'reclamada', 'reclamado'):
        return True
    t_norm = normalizar_texto(texto_peticao or '')
    if not t_norm:
        return False
    if (
        ('requerente/exequente' in t_norm or 'exequente' in t_norm)
        and ('a reclamada' in t_norm or 'pela reclamada' in t_norm or 'honorarios sucumbenciais' in t_norm)
        and 'reclamante' in t_norm
    ):
        return True
    return False


def montar_html_despacho_agrupado(
    html_relatorio: str,
    deferiveis: list[str],
    indeferidas_unica_vez: list[tuple[ConfigPesquisaMonitorada, OcorrenciaPesquisaTimeline]],
    indeferidas_prazo: list[tuple[ConfigPesquisaMonitorada, OcorrenciaPesquisaTimeline, int]],
    *,
    pede_chave_pix_sisbajud: bool = False,
    tem_outros_requerimentos: bool = False,
    polo_invertido: bool = False,
    deferir_penhora_veiculo: bool = False,
    placas_penhora_veiculo: Optional[list[str] | tuple[str, ...]] = None,
    especificar_veiculos_penhora: bool = False,
    pede_penhora_imovel: bool = False,
) -> Optional[str]:
    """Agrupa o relatório tagueado + deferimentos combinados sem repetições:
    1) Grupo ARGOS (SISBAJUD, RENAJUD, ARISP, INFOJUD, CNIB, SERASAJUD)
    2) Grupo Complementares (Teimosinha, CCS, SNIPER, CENSEC, SERPJUD)
    3) Penhora concreta de veículo(s) (baseada em pesquisa RENAJUD anterior)
    + indeferimento chave PIX + indeferimentos barrados + imóvel indeferido / cláusula residual."""
    tem_deferimento = bool(deferiveis) or bool(deferir_penhora_veiculo)
    if not tem_deferimento and not indeferidas_unica_vez and not indeferidas_prazo and not pede_chave_pix_sisbajud:
        return None

    ref_exequente_pela = 'pela reclamada exequente' if polo_invertido else 'pela parte exequente'
    ref_exequente_art = 'A reclamada exequente' if polo_invertido else 'A parte exequente'
    ref_executado_gen = 'da parte reclamante executada' if polo_invertido else 'das executadas'
    ref_executado_sig = 'do(a) reclamante executado(a)' if polo_invertido else 'do(s) executado(s)'
    ref_end_executado = 'do(a) reclamante executado(a)' if polo_invertido else 'do executado'

    def_set = set(deferiveis)
    blocos: list[str] = [html_relatorio]
    pontos: list[str] = []

    if tem_deferimento:
        argos_deferidos = [label for pid, label in _ORDEM_ARGOS if pid in def_set]
        tem_sisbajud = 'sisbajud' in def_set
        sigilo_dados_inserido = False
        houve_pesquisa_deferida = bool(deferiveis)

        # Grupo 1 — Novas pesquisas ARGOS
        if len(argos_deferidos) >= 2 or any(k in def_set for k in ('arisp', 'cnib', 'serasajud')):
            lista_str = _formatar_lista_pt(argos_deferidos)
            substantivo = 'aos convênios' if len(argos_deferidos) > 1 else 'ao convênio'
            pontos.append(
                f'Em que pese a ausência de comprovação, {ref_exequente_pela}, de alteração da situação '
                f'fática/financeira {ref_executado_gen}, diante do lapso temporal decorrido desde a realização '
                'da última tentativa de penhora de bens, defiro o pedido, devendo a Secretaria providenciar '
                f'consulta {substantivo} {lista_str} através do sistema ARGOS, {_CLAUSULA_SIGILO_DADOS}'
            )
            sigilo_dados_inserido = True
        elif len(argos_deferidos) == 1:
            unico = next(pid for pid, _ in _ORDEM_ARGOS if pid in def_set)
            if unico == 'sisbajud':
                pontos.append(
                    'Defiro a realização da pesquisa através do convênio SISBAJUD, desta feita com '
                    'cadastramento da opção &ldquo;TEIMOSINHA&rdquo;. Ressalto que a Secretaria está '
                    'autorizada, desde já, a cadastrar quantas ordens forem necessárias para melhor eficácia da medida.'
                )
            elif unico == 'infojud':
                pontos.append(
                    f'Realize-se a pesquisa INFOJUD (DIRPF, ECF, DECRED, DOI, DIMOB e E-FINANCEIRA) '
                    f'através do sistema ARGOS, {_CLAUSULA_SIGILO_DADOS}'
                )
                sigilo_dados_inserido = True
            elif unico == 'renajud':
                pontos.append(
                    f'Em que pese a ausência de comprovação, {ref_exequente_pela}, de alteração da situação '
                    f'fática/financeira {ref_executado_gen}, diante do lapso temporal decorrido desde a realização '
                    'da última tentativa, defiro o pedido para realização de pesquisa através do convênio '
                    'RENAJUD, devendo a Secretaria providenciá-lo através do sistema ARGOS, incluindo-se '
                    'restrição total nos veículos em caso de resultado positivo.'
                )

        # Grupo 2 — Complementares (CCS, SNIPER, CENSEC, CRCJUD/SERPJUD) encadeados sem repetir cláusula de sigilo
        complementares_desc: list[str] = []
        comp_precisa_sigilo = False
        if 'ccs' in def_set:
            complementares_desc.append('CCS')
            comp_precisa_sigilo = True
        if 'sniper' in def_set:
            complementares_desc.append('SNIPER (ANACJUD, EMBARCAÇÕES, BEM DECLARADO, SNGB e SANÇÕES)')
            comp_precisa_sigilo = True
        if 'censec' in def_set:
            complementares_desc.append('CENSEC')
        if 'crcjud' in def_set:
            complementares_desc.append(
                'SERPJUD (RCPN - Busca de Registro Civil, ONR - Pesquisa Nacional de Bens Imóveis - PNB, '
                'Pesquisa RCPJ e Consulta Nacional SERP &ndash; CNG RTDPJ &ndash; Bens Móveis)'
            )

        if complementares_desc:
            verbo_comp = 'Providencie ainda a Secretaria' if argos_deferidos else 'Providencie a Secretaria'
            subst_comp = 'as pesquisas junto aos convênios' if len(complementares_desc) > 1 else 'a pesquisa junto ao convênio'
            lista_comp = _formatar_lista_pt(complementares_desc)
            if comp_precisa_sigilo and not sigilo_dados_inserido:
                pontos.append(f'{verbo_comp} {subst_comp} {lista_comp}, {_CLAUSULA_SIGILO_DADOS}')
                sigilo_dados_inserido = True
            elif comp_precisa_sigilo and sigilo_dados_inserido:
                pontos.append(f'{verbo_comp} {subst_comp} {lista_comp}, observadas as mesmas regras de sigilo acima.')
            else:
                pontos.append(f'{verbo_comp} {subst_comp} {lista_comp}, conforme solicitado.')

        # Grupo 3 — Penhora concreta de veículo(s) (baseada em pesquisa RENAJUD anterior)
        if deferir_penhora_veiculo:
            if especificar_veiculos_penhora:
                suj_exeq = 'a reclamada exequente' if polo_invertido else 'o exequente'
                pontos.append(
                    f'Especifique {suj_exeq}, inicialmente, 03 (três) veículos para penhora, '
                    'com a devida qualificação de endereço. Poderá indicar mais, '
                    'se o total de localidades não ultrapassar três.'
                )
            else:
                placas_limpas = [_html.escape(str(p).strip().upper()) for p in (placas_penhora_veiculo or ()) if str(p).strip()]
                if placas_limpas:
                    placas_str = _formatar_lista_pt(placas_limpas)
                    pontos.append(
                        f'Inclua-se restrição total sobre o(s) veículo(s) placa(s) {placas_str} junto ao RENAJUD '
                        f'e expeça-se mandado para sua penhora e avaliação, a ser cumprido no endereço '
                        f'{ref_end_executado} cadastrado na autuação.'
                    )
                else:
                    pontos.append(
                        f'Inclua-se restrição total sobre o(s) veículo(s) indicado(s) junto ao RENAJUD '
                        f'e expeça-se mandado para sua penhora e avaliação, a ser cumprido no endereço '
                        f'{ref_end_executado} cadastrado na autuação.'
                    )

        # Item único agrupando todos os indeferimentos (PIX, única vez, prazo e imóvel)
        partes_indef: list[str] = []
        if pede_chave_pix_sisbajud:
            partes_indef.append(
                'o bloqueio de chave pix via SISBAJUD, pois não se trata de funcionalidade presente no sistema'
            )
        if indeferidas_unica_vez:
            desc_un = ', '.join(
                f'{_html.escape(cfg.nome)} (ID {_html.escape(oc.id_unico)}, {_html.escape(oc.data_br)})'
                for cfg, oc in indeferidas_unica_vez
            )
            partes_indef.append(
                f'a reiteração de {desc_un}, por se tratar de expediente(s) já realizado(s) nos autos, '
                'nos termos do art. 765 da CLT e parágrafo único do art. 370 do CPC'
            )
        if indeferidas_prazo:
            desc_pr = ', '.join(
                f'{_html.escape(cfg.nome)} (ID {_html.escape(oc.id_unico)}, {_html.escape(oc.data_br)} — prazo mínimo de {cfg.prazo_dias} dias)'
                for cfg, oc, _dias in indeferidas_prazo
            )
            partes_indef.append(
                f'por ora, a reiteração de {desc_pr}, uma vez que realizado(s) há menos do '
                'lapso temporal aplicável, nos termos do art. 765 da CLT e parágrafo único do art. 370 do CPC'
            )
        if pede_penhora_imovel:
            partes_indef.append('o pedido de penhora de imóvel' if partes_indef else 'por ora, o pedido de penhora de imóvel')

        if partes_indef:
            prefixo = 'Indefiro, ' if partes_indef[0].startswith('por ora, ') else 'Indefiro '
            if len(partes_indef) == 1:
                pontos.append(f'{prefixo}{partes_indef[0]}.')
            else:
                corpo_indef = '; '.join(partes_indef[:-1]) + '; bem como ' + partes_indef[-1]
                pontos.append(f'{prefixo}{corpo_indef}.')

        blocos.extend(_formatar_pontos_letras(pontos))

        # Fechamento único (prazo de cumprimento + sigilo de decisão + reiteração por último)
        if houve_pesquisa_deferida:
            blocos.append(_p_just('Aguarde-se o cumprimento por trinta dias.'))
        if tem_sisbajud:
            blocos.append(
                _p_just(
                    'Esta decisão permanecerá em sigilo até o encerramento da pesquisa SISBAJUD, '
                    f'com vistas a se evitar tentativa de frustração da execução por parte {ref_executado_sig}, '
                    'com fundamento no art. 765 da CLT.'
                )
            )
        if pede_penhora_imovel or tem_outros_requerimentos:
            if partes_indef:
                blocos.append(
                    _p_just(
                        'Os pedidos indeferidos por ora e os demais requerimentos poderão ser reiterados '
                        'caso infrutíferas as medidas ora deferidas.'
                    )
                )
            else:
                blocos.append(_p_just(_TEXTO_DEMAIS_REQUERIMENTOS))
    else:
        # Nada deferido -> monta os indeferimentos numerados por letras + fechamento com 8 dias
        if indeferidas_prazo:
            ids_pr = ', '.join(dict.fromkeys(_html.escape(oc.id_unico) for _c, oc, _d in indeferidas_prazo if oc.id_unico))
            pontos.append(
                f'Indefiro a realização de expediente realizado há menos de um ano, conforme certidão ID {ids_pr}, '
                'nos termos do art. 765 da CLT e parágrafo único do art. 370 do CPC.'
            )
        if indeferidas_unica_vez:
            ids_un = ', '.join(dict.fromkeys(_html.escape(oc.id_unico) for _c, oc in indeferidas_unica_vez if oc.id_unico))
            pontos.append(
                f'{ref_exequente_art} solicita expedientes já realizados e frustrados, conforme certidão ID {ids_un}, '
                'e não indica meios efetivos, nem sequer fundamentando os seus requerimentos, razão pela qual indefiro '
                'os pedidos formulados, nos termos do art. 765 da CLT e parágrafo único do art. 370 do CPC.'
            )
        if pede_chave_pix_sisbajud:
            pontos.append(_TEXTO_INDEF_CHAVE_PIX)

        blocos.extend(_formatar_pontos_letras(pontos))

        if indeferidas_prazo or indeferidas_unica_vez:
            blocos.append(_p_just(_TEXTO_ADVERTENCIA_SUBROGATORIA))
        blocos.append(_p_just(_TEXTO_PRAZO_8_DIAS_MEIOS))

    return '\n'.join(b for b in blocos if b)


def decidir_pesquisas_patrimoniais(
    pesquisas_pedidas: list[str],
    auditoria: ResultadoAuditoriaTimeline,
    catalogo: Optional[list[ConfigPesquisaMonitorada]] = None,
    *,
    hoje: Optional[date] = None,
    texto_peticao: str = '',
    pede_chave_pix_sisbajud: Optional[bool] = None,
    tem_outros_requerimentos: Optional[bool] = None,
    polo_invertido: Optional[bool] = None,
    polo_peticao: str = '',
) -> DecisaoPesquisasPatrimoniais:
    """Cruza pesquisas pedidas × timeline usando as regras de prazo e escolhe despacho + GIGS + relatório."""
    cats = catalogo if catalogo is not None else carregar_catalogo_pesquisas()
    por_id = {c.id: c for c in cats}

    deferiveis: list[str] = []
    indeferidas_prazo: list[tuple[ConfigPesquisaMonitorada, OcorrenciaPesquisaTimeline, int]] = []
    indeferidas_unica_vez: list[tuple[ConfigPesquisaMonitorada, OcorrenciaPesquisaTimeline]] = []

    for pid in pesquisas_pedidas:
        cfg = por_id.get(pid)
        if not cfg or not cfg.ativa:
            continue
        oc = auditoria.ocorrencias_por_pesquisa.get(pid)
        if oc is None:
            deferiveis.append(pid)
            continue
        if cfg.politica == 'prazo_dias' and cfg.prazo_dias and cfg.prazo_dias > 0:
            dias = _dias_entre(oc.data_iso, hoje=hoje)
            if dias is not None and dias < cfg.prazo_dias:
                indeferidas_prazo.append((cfg, oc, dias))
            else:
                deferiveis.append(pid)
        else:
            indeferidas_unica_vez.append((cfg, oc))

    ids_indeferidos: list[str] = []
    for _cfg, oc, _d in indeferidas_prazo:
        if oc.id_unico and oc.id_unico not in ids_indeferidos:
            ids_indeferidos.append(oc.id_unico)
    for _cfg, oc in indeferidas_unica_vez:
        if oc.id_unico and oc.id_unico not in ids_indeferidos:
            ids_indeferidos.append(oc.id_unico)

    pede_pix = (
        pede_chave_pix_sisbajud
        if pede_chave_pix_sisbajud is not None
        else eh_pedido_bloqueio_chave_pix_sisbajud(texto_peticao)
    )
    pede_penhora_veic, placas_veic = extrair_pedido_penhora_veiculo(texto_peticao)
    deferir_penh_veic = bool(pede_penhora_veic and 'renajud' in auditoria.ocorrencias_por_pesquisa)
    qtd_veic = extrair_qtd_veiculos_penhora(texto_peticao, placas_veic) if deferir_penh_veic else 0
    especificar_veic = bool(deferir_penh_veic and qtd_veic > 3)
    pede_imovel = pede_penhora_imovel_texto(texto_peticao)

    outros_req = (
        tem_outros_requerimentos
        if tem_outros_requerimentos is not None
        else (pede_imovel or tem_outros_requerimentos_sem_comando(texto_peticao, deferiveis, pesquisas_pedidas))
    )

    def_set = set(deferiveis)
    plano_acao = 'nenhum'
    gigs_lista: list[str] = []
    gigs_acoes_lista: list[tuple[str, str, str]] = []

    if not deferiveis and not deferir_penh_veic:
        if indeferidas_prazo:
            plano_acao = 'menos1ano'
        elif indeferidas_unica_vez or pede_pix:
            plano_acao = 'ja_realizados'
    else:
        argos_def_count = len(def_set & _IDS_ARGOS)
        usa_paragrafo_argos = (
            argos_def_count >= 2
            or bool(def_set & {'arisp', 'cnib', 'serasajud'})
            or (argos_def_count == 1 and 'renajud' in def_set)
        )

        def _add_gigs(acao: tuple[str, str, str]) -> None:
            if acao[2] in gigs_lista:
                return
            gigs_acoes_lista.append(acao)
            gigs_lista.append(acao[2])

        if usa_paragrafo_argos:
            _add_gigs(('1', 'Ana', 'Argos'))
        for pid in deferiveis:
            if usa_paragrafo_argos and pid in _IDS_ARGOS:
                continue
            if pid == 'ccs':
                _add_gigs(('', '', 'Bianca - CCS'))
                continue
            g_obs = _MAPA_GIGS_PESQUISA.get(pid)
            if g_obs:
                _add_gigs(('1', '', g_obs))
        if deferir_penh_veic and not especificar_veic:
            g_veic = _MAPA_GIGS_PESQUISA['penhora_veiculo']
            _add_gigs(('1', '', g_veic))
        if ('sisbajud' in def_set or 'sniper' in def_set) and 'xs sigilo' not in gigs_lista:
            _add_gigs(('1', '', 'xs sigilo'))

        if not deferiveis and deferir_penh_veic:
            plano_acao = 'penh_veic'
        elif {'ccs', 'censec', 'infojud'}.issubset(def_set) or (
            len(def_set & {'infojud', 'renajud', 'arisp', 'sisbajud', 'ccs', 'censec', 'crcjud'}) >= 2
        ):
            plano_acao = 'conv'
        elif 'censec' in def_set and 'ccs' not in def_set:
            plano_acao = 'censec'
        elif 'ccs' in def_set:
            plano_acao = 'ccs'
        elif 'sniper' in def_set:
            plano_acao = 'sniper'
        elif 'infojud' in def_set:
            plano_acao = 'infojud'
        elif 'crcjud' in def_set:
            plano_acao = 'serp'
        elif 'sisbajud' in def_set:
            plano_acao = 'teim'
        elif 'renajud' in def_set:
            plano_acao = 'renajud'
        elif 'siscoaf' in def_set:
            plano_acao = 'naocoaf'
        elif 'simba' in def_set:
            plano_acao = 'naosimba'
        else:
            plano_acao = 'conv'

    gigs_obs: Optional[str] = gigs_lista[0] if gigs_lista else None
    gigs_extras: tuple[str, ...] = tuple(gigs_lista[1:]) if len(gigs_lista) > 1 else ()

    html_relatorio_puro, relatorio_itens = gerar_html_relatorio_pesquisas(
        auditoria,
        indeferidas_unica_vez=indeferidas_unica_vez,
        indeferidas_prazo=indeferidas_prazo,
        incluir_indeferimento_parcial=False,
        hoje=hoje,
    )
    eh_polo_inv = (
        bool(polo_invertido)
        if polo_invertido is not None
        else detectar_inversao_polo_execucao(texto_peticao, polo_peticao)
    )
    html_corpo_agrupado = montar_html_despacho_agrupado(
        html_relatorio_puro,
        deferiveis,
        indeferidas_unica_vez,
        indeferidas_prazo,
        pede_chave_pix_sisbajud=pede_pix,
        tem_outros_requerimentos=outros_req,
        polo_invertido=eh_polo_inv,
        deferir_penhora_veiculo=deferir_penh_veic,
        placas_penhora_veiculo=placas_veic,
        especificar_veiculos_penhora=especificar_veic,
        pede_penhora_imovel=pede_imovel,
    )

    return DecisaoPesquisasPatrimoniais(
        pedidas=pesquisas_pedidas,
        deferiveis=deferiveis,
        indeferidas_prazo=indeferidas_prazo,
        indeferidas_unica_vez=indeferidas_unica_vez,
        relatorio_itens=relatorio_itens,
        relatorio_anterior=auditoria.relatorio_anterior,
        html_bloco_pos_vistos=html_relatorio_puro,
        html_corpo_agrupado=html_corpo_agrupado,
        pede_chave_pix_sisbajud=pede_pix,
        tem_outros_requerimentos=outros_req,
        ids_indeferidos=ids_indeferidos,
        plano_acao=plano_acao,
        gigs_obs=gigs_obs,
        gigs_extras=gigs_extras,
        gigs_acoes=tuple(gigs_acoes_lista),
        deferir_penhora_veiculo=deferir_penh_veic,
        placas_penhora_veiculo=tuple(placas_veic),
        especificar_veiculos_penhora=especificar_veic,
        qtd_veiculos_penhora=qtd_veic,
        pede_penhora_imovel=pede_imovel,
        requer_sigilo=any(pid in _PESQUISAS_SIGILOSAS for pid in deferiveis),
    )


def executar_pesquisa_patrimonial_auditada(
    driver: Any,
    item: Any,
    texto_peticao: Optional[str] = None,
    *,
    modo_contextual: bool = False,
) -> bool:
    """Executa a auditoria na timeline, injeta relatório tagueado pós-Vistos, cria GIGS e minuta despacho."""
    from atos.wrappers_ato import (
        ato_ccs,
        ato_censec,
        ato_conv,
        ato_idpjsusp,
        ato_infojud,
        ato_ja_realizados,
        ato_menos1ano,
        ato_naocoaf,
        ato_naosimba,
        ato_penh_veic,
        ato_renajud,
        ato_serp,
        ato_sniper,
        ato_teim,
    )
    from fluxos.peticao.api.contexto_api import (
        executar_wrapper_ato,
        extrair_texto_peticao_com_anexos_api,
        resolver_cliente_e_processo,
    )
    from fluxos.peticao.core.extracao import criar_gigs
    from pje_api.gigs import criar_comentario_api

    num_proc = getattr(item, 'numero_processo', '') or ''
    client, id_proc = resolver_cliente_e_processo(driver, item)
    if not client or not id_proc:
        logger.warning('[AUD_PESQ] %s: cliente/id_proc indisponivel', num_proc)
        return False

    # Desvio pré-auditoria: se há IDPJ instaurado suspendendo a execução (sem sentença ou com prazo ainda em curso),
    # não realiza auditoria/renovação de pesquisas -> dispara ato_idpjsusp (Despacho, autor, 5 dias, modelo 'idpjsusp').
    idpj_suspende, motivo_idpj = verificar_idpj_suspende_execucao_api(client, id_proc)
    if idpj_suspende:
        logger.info('[AUD_PESQ] %s: desvio pre-auditoria (%s) -> ato_idpjsusp', num_proc, motivo_idpj)
        return executar_wrapper_ato(ato_idpjsusp, driver) if ato_idpjsusp else False

    texto = texto_peticao
    if not texto:
        id_doc_pet = str(getattr(item, 'id_item', '') or '').strip()
        if id_doc_pet:
            texto = extrair_texto_peticao_com_anexos_api(client, id_proc, id_doc_pet) or ''

    catalogo = carregar_catalogo_pesquisas()
    pedidas = extrair_pesquisas_pedidas(texto or '', catalogo, modo_contextual=modo_contextual)
    pede_pix = eh_pedido_bloqueio_chave_pix_sisbajud(texto or '')
    pede_penh_veic, _ = extrair_pedido_penhora_veiculo(texto or '')
    if not pedidas and not pede_pix and not pede_penh_veic:
        logger.info('[AUD_PESQ] %s: nenhuma pesquisa/penhora de veiculo identificada nos pedidos (contextual=%s)', num_proc, modo_contextual)
        return False

    auditoria = auditar_pesquisas_timeline_api(client, id_proc, catalogo)
    polo_pet = str(getattr(item, 'polo', '') or getattr(item, 'tipo_polo', '') or '')
    decisao = decidir_pesquisas_patrimoniais(
        pedidas,
        auditoria,
        catalogo,
        texto_peticao=texto or '',
        pede_chave_pix_sisbajud=pede_pix,
        polo_peticao=polo_pet,
    )

    logger.info(
        '[AUD_PESQ] %s | pedidas=%s | deferiveis=%s | indef_prazo=%s | indef_unica=%s | rel_ant=%s -> plano=%s gigs=%s',
        num_proc,
        decisao.pedidas,
        decisao.deferiveis,
        [c.id for c, _, _ in decisao.indeferidas_prazo],
        [c.id for c, _ in decisao.indeferidas_unica_vez],
        decisao.relatorio_anterior.id_unico if decisao.relatorio_anterior else '-',
        decisao.plano_acao,
        decisao.gigs_obs or '-',
    )

    mapa_atos = {
        'conv': ato_conv,
        'censec': ato_censec,
        'ccs': ato_ccs,
        'sniper': ato_sniper,
        'infojud': ato_infojud,
        'serp': ato_serp,
        'teim': ato_teim,
        'renajud': ato_renajud,
        'penh_veic': ato_penh_veic or ato_conv,
        'naocoaf': ato_naocoaf,
        'naosimba': ato_naosimba,
        'menos1ano': ato_menos1ano,
        'ja_realizados': ato_ja_realizados,
    }
    ato_fn = mapa_atos.get(decisao.plano_acao)
    if not ato_fn:
        return False

    gigs_existentes_norm: set[str] = set()
    try:
        ativs_atuais = client.atividades_gigs(id_proc) if hasattr(client, 'atividades_gigs') else None
        for atv in ativs_atuais or []:
            if not isinstance(atv, dict):
                continue
            st = normalizar_texto(str(atv.get('statusAtividade') or atv.get('status') or ''))
            if any(k in st for k in ('concluid', 'cancelad', 'excluid')):
                continue
            obs_at = normalizar_texto(str(atv.get('observacao') or atv.get('descricao') or '')).strip()
            if obs_at:
                gigs_existentes_norm.add(obs_at)
    except Exception as e:
        logger.debug('[AUD_PESQ] %s: falha ao listar GIGS existentes: %s', num_proc, e)

    try:
        coms_atuais = client.comentarios_gigs(id_proc) if hasattr(client, 'comentarios_gigs') else None
        for com in coms_atuais or []:
            if not isinstance(com, dict):
                continue
            obs_com = normalizar_texto(str(com.get('descricao') or com.get('observacao') or '')).strip()
            if obs_com:
                gigs_existentes_norm.add(obs_com)
    except Exception as e:
        logger.debug('[AUD_PESQ] %s: falha ao listar comentarios GIGS existentes: %s', num_proc, e)

    acoes_gigs = decisao.gigs_acoes
    if not acoes_gigs and (decisao.gigs_obs or decisao.gigs_extras):
        acoes_gigs = tuple(('1', '', g) for g in (decisao.gigs_obs, *decisao.gigs_extras) if g)
    for dias_gigs, resp_gigs, obs_gigs in acoes_gigs:
        obs_norm = normalizar_texto(obs_gigs).strip()
        if not obs_norm or obs_norm in gigs_existentes_norm:
            logger.info('[AUD_PESQ] %s: GIGS %r ja existe em aberto no processo — pulado', num_proc, obs_gigs)
            continue
        try:
            eh_comentario = (not str(dias_gigs or '').strip()) and (not str(resp_gigs or '').strip())
            if eh_comentario:
                res_com = criar_comentario_api(client, obs_gigs, id_processo=id_proc)
                if not res_com.get('ok'):
                    logger.warning('[AUD_PESQ] %s: falha ao criar comentario GIGS %s: %s', num_proc, obs_gigs, res_com.get('error'))
            else:
                criar_gigs(driver, dias_gigs, resp_gigs, obs_gigs)
            gigs_existentes_norm.add(obs_norm)
        except Exception as e:
            logger.warning('[AUD_PESQ] %s: falha ao criar GIGS %s: %s', num_proc, obs_gigs, e)

    subs_termos: Optional[dict[str, str]] = None
    if decisao.plano_acao in ('menos1ano', 'ja_realizados') and decisao.ids_indeferidos:
        subs_termos = {'XXXXXXX': ', '.join(decisao.ids_indeferidos)}

    prev_html = getattr(driver, '_pje_injetar_apos_vistos_html', None)
    prev_corpo = getattr(driver, '_pje_substituir_corpo_apos_vistos_html', None)
    prev_subs = getattr(driver, '_pje_substituir_termos_ato', None)
    try:
        if decisao.html_corpo_agrupado:
            setattr(driver, '_pje_substituir_corpo_apos_vistos_html', decisao.html_corpo_agrupado)
        else:
            setattr(driver, '_pje_injetar_apos_vistos_html', decisao.html_bloco_pos_vistos)
        if subs_termos:
            setattr(driver, '_pje_substituir_termos_ato', subs_termos)
        if decisao.requer_sigilo:
            return executar_wrapper_ato(ato_fn, driver, sigilo=True)
        return executar_wrapper_ato(ato_fn, driver)
    finally:
        setattr(driver, '_pje_injetar_apos_vistos_html', prev_html)
        setattr(driver, '_pje_substituir_corpo_apos_vistos_html', prev_corpo)
        setattr(driver, '_pje_substituir_termos_ato', prev_subs)


executar_pesquisa_patrimonial_auditada.__name__ = 'auditoria_pesquisas_patrimoniais'


def executar_auditoria_pos_indicacao_meios(
    driver: Any,
    item: Any,
    texto_peticao: Optional[str] = None,
) -> bool:
    """Fallback contextual em Execução (Ponto 2):
    Quando nenhuma regra específica casou para petição do exequente, verifica se algum dos últimos 2
    despachos/decisões na timeline determinou indicação (ou reiteração) de meios eficazes; em caso
    positivo, aciona a auditoria de execução em `modo_contextual=True`."""
    from fluxos.peticao.contexto_processual import ContextoProcessual

    num_proc = getattr(item, 'numero_processo', '') or ''
    ctx = ContextoProcessual.criar(driver, item, texto=texto_peticao or '')
    if not ctx.client or not ctx.id_proc:
        logger.debug('[AUD_MEIOS] %s: cliente/id_proc indisponivel -> sem acao', num_proc)
        return True
    if not ctx.despacho_anterior_eh_indicacao_meios(qtd=2):
        logger.info('[AUD_MEIOS] %s: despacho anterior nao e de indicacao de meios -> sem acao', num_proc)
        return True
    logger.info('[AUD_MEIOS] %s: despacho anterior de indicacao de meios confirmado -> acionando auditoria contextual', num_proc)
    return executar_pesquisa_patrimonial_auditada(
        driver,
        item,
        texto_peticao=texto_peticao,
        modo_contextual=True,
    )


executar_auditoria_pos_indicacao_meios.__name__ = 'auditoria_pos_indicacao_meios'
