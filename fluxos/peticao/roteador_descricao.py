"""fluxos/peticao/roteador_descricao.py — Roteador Prioritário por Descrição (Camada 1.5 / Ponto 1).

Usa o campo `descricao` da petição (mesmo quando protocolada sob tipo genérico como `Manifestação`)
como hipótese inicial de núcleo semântico:
1. Identifica o(s) núcleo(s) sugerido(s) pela descrição;
2. Define quais famílias/regras prioritárias testar PRIMEIRO contra o texto cru da petição;
3. Define quais regras conflitantes afastar quando o texto cru confirma o núcleo da descrição.

Espelhado 1:1 em `RoboPJE/src/robo/peticao/roteador-descricao.ts`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, FrozenSet, List, Optional, Tuple

from fluxos.peticao.contexto_processual import normalizar_ctx


@dataclass(frozen=True)
class NucleoDescricaoSpec:
    id: str
    padrao_desc: re.Pattern[str]
    exclusoes_desc: Tuple[str, ...] = ()
    termos_confirmacao_texto: Tuple[str, ...] = ()
    fases_permitidas: Tuple[str, ...] = ()
    afastar_familias: Tuple[str, ...] = ()


@dataclass(frozen=True)
class DiagnosticoDescricao:
    nucleos: Tuple[NucleoDescricaoSpec, ...]
    familias_afastadas: FrozenSet[str]
    descricao_norm: str


NUCLEOS_DESCRICAO: Tuple[NucleoDescricaoSpec, ...] = (
    NucleoDescricaoSpec(
        id="acordo_descumprimento",
        padrao_desc=re.compile(
            r"\b(?:descumprimento|inadimplemento|execucao\s+d[ae]\s+multa|multa\s+(?:d[eo]\s+)?acordo|atraso\s+(?:no\s+)?(?:pagamento\s+d[eo]\s+)?acordo|parcela\s+em\s+atraso)\b"
        ),
        termos_confirmacao_texto=(
            "acordo", "parcela", "multa", "inadimplemento", "descumprimento", "atraso", "vencida",
        ),
        afastar_familias=("acordo_quitacao", "acordo_homologacao", "deposito_liberacao"),
    ),
    NucleoDescricaoSpec(
        id="custas_acordo",
        padrao_desc=re.compile(r"\b(?:custas|guia\s+gru|recolhimento\s+d[ae]s?\s+custas|pagamento\s+d[ae]s?\s+custas)\b"),
        exclusoes_desc=("isencao de custas", "dispensa de custas", "justica gratuita"),
        termos_confirmacao_texto=("custas", "gru", "recolhimento", "guia", "comprovante"),
        afastar_familias=("acordo_homologacao", "deposito_liberacao"),
    ),
    NucleoDescricaoSpec(
        id="acordo_quitacao",
        padrao_desc=re.compile(
            r"\b(?:quitacao\s+d[eo]\s+acordo|cumprimento\s+d[eo]\s+acordo|comprovante\s+(?:de\s+)?(?:pagamento\s+)?d[eo]\s+acordo|comprova\w*\s+pagamento.{0,40}extincao|pagamento.{0,30}requer\s+extincao)\b"
        ),
        exclusoes_desc=("descumprimento", "inadimplemento", "multa", "atraso", "deposito judicial", "alvara"),
        termos_confirmacao_texto=("acordo", "pagamento", "transferencia", "comprovante", "quitacao", "extincao", "pix", "ted"),
        fases_permitidas=("liquidacao", "execucao"),
        afastar_familias=("deposito_liberacao", "acordo_descumprimento"),
    ),
    NucleoDescricaoSpec(
        id="acordo_homologacao",
        padrao_desc=re.compile(
            r"\b(?:ratificacao\s+d[eo]\s+acordo|homologacao\s+d[eo]\s+acordo|minuta\s+de\s+acordo|transacao\s+extrajudicial|acordo\s+extrajudicial|acordo\s+parcial)\b"
        ),
        exclusoes_desc=("custas", "descumprimento", "inadimplemento", "multa"),
        termos_confirmacao_texto=("acordo", "transacao", "homologacao", "ratificacao", "clausula", "parcela"),
        afastar_familias=("acordo_descumprimento", "deposito_liberacao"),
    ),
    NucleoDescricaoSpec(
        id="deposito_liberacao",
        padrao_desc=re.compile(
            r"\b(?:deposito\s+judicial|guia\s+de\s+deposito|garantia\s+(?:integral|da\s+execucao|do\s+juizo)|comprovante\s+de\s+deposito|guia\s+quitada|pagamento\s+da\s+execucao)\b"
        ),
        exclusoes_desc=("custas", "dados bancarios", "alvara"),
        termos_confirmacao_texto=("deposito", "guia", "comprovante", "pagamento", "garantia", "quitada", "recolhimento"),
        fases_permitidas=("liquidacao", "execucao"),
        afastar_familias=("acordo_quitacao", "calculos_apresentacao"),
    ),
    NucleoDescricaoSpec(
        id="idpj_contestacao",
        padrao_desc=re.compile(
            r"\b(?:contestacao\s+(?:ao|do|de)\s+idpj|impugnacao\s+(?:ao|do|de)\s+idpj|defesa\s+(?:ao|no|em)\s+idpj|manifestacao\s+d[eo]\s+suscitad)\b"
        ),
        termos_confirmacao_texto=("idpj", "desconsideracao", "suscitad", "contestacao", "impugnacao", "defesa"),
        fases_permitidas=("execucao",),
        afastar_familias=("idpj_pedido", "auditoria_pesquisas"),
    ),
    NucleoDescricaoSpec(
        id="idpj_pedido",
        padrao_desc=re.compile(
            r"\b(?:idpj|desconsideracao\s+da\s+personalidade|ficha\s+(?:jucesp|cadastral|simplificada)|jucesp|retificacao\s+d[eo]\s+polo)\b"
        ),
        exclusoes_desc=("contestacao", "impugnacao", "defesa"),
        termos_confirmacao_texto=("idpj", "desconsideracao", "socio", "jucesp", "polo passivo", "ficha", "contrato social"),
        fases_permitidas=("execucao",),
        afastar_familias=("idpj_contestacao",),
    ),
    NucleoDescricaoSpec(
        id="auditoria_pesquisas",
        padrao_desc=re.compile(
            r"\b(?:prosseguimento\s+d[ae]\s+execucao|indicacao\s+de\s+meios|pesquisa\w*\s+patrimonia\w*|sisbajud|teimosinha|renajud|infojud|sniper|ccs|censec|arisp|crcjud|penhora\s+de\s+veiculo|bloqueio\s+de\s+ativos)\b"
        ),
        exclusoes_desc=("suspens", "cancel", "desbloque", "espolio", "inventario"),
        termos_confirmacao_texto=(
            "sisbajud", "teimosinha", "renajud", "infojud", "sniper", "ccs", "censec",
            "arisp", "crcjud", "cnib", "serasajud", "prevjud", "veiculo", "placa", "pix", "meios",
        ),
        fases_permitidas=("execucao",),
        afastar_familias=("idpj_pedido", "cartoes"),
    ),
    NucleoDescricaoSpec(
        id="calculos_impugnacao",
        padrao_desc=re.compile(
            r"\b(?:impugnacao\s+(?:aos?|dos?)\s+calculos?|contestacao\s+(?:aos?|dos?)\s+calculos?|manifestacao\s+sobre\s+(?:os\s+)?calculos?|divergencia\s+d[eo]s?\s+calculos?)\b"
        ),
        exclusoes_desc=("idpj",),
        termos_confirmacao_texto=("calculos", "planilha", "impugna", "art. 879", "art 879", "divergencia", "liquidacao"),
        fases_permitidas=("liquidacao", "execucao"),
        afastar_familias=("calculos_apresentacao",),
    ),
    NucleoDescricaoSpec(
        id="calculos_apresentacao",
        padrao_desc=re.compile(
            r"\b(?:apresentacao\s+de\s+(?:planilha|calculos?)|juntada\s+de\s+(?:planilha|calculos?)|planilha\s+de\s+calculos?|calculos?\s+de\s+liquidacao|pje[\s\-]?calc)\b"
        ),
        exclusoes_desc=("impugnacao", "contestacao", "concordancia", "planilha de atualizacao"),
        termos_confirmacao_texto=("calculo", "planilha", "liquidacao", "pje-calc", "pjecalc", "apresenta", "juntada"),
        fases_permitidas=("liquidacao", "execucao"),
        afastar_familias=("calculos_impugnacao", "deposito_liberacao"),
    ),
    NucleoDescricaoSpec(
        id="dilacao_prazo",
        padrao_desc=re.compile(
            r"\b(?:dilacao\s+de\s+prazo|dilacao\s+do\s+prazo|prorrogacao\s+d[eo]s?\s+prazos?|prazo\s+suplementar|prazo\s+adicional)\b"
        ),
        termos_confirmacao_texto=("dilacao", "prorrogacao", "prazo", "dias", "suplementar", "adicional"),
        afastar_familias=("obrigacao_fazer",),
    ),
    NucleoDescricaoSpec(
        id="obrigacao_fazer",
        padrao_desc=re.compile(
            r"\b(?:obrigacao\s+de\s+fazer|baixa\s+(?:na|em)\s+ctps|anotacao\s+(?:na|em|da)\s+ctps|retificacao\s+(?:na|em|da)\s+ctps|ctps\s+digital|entrega\s+d[ae]s?\s+guias?)\b"
        ),
        exclusoes_desc=("dilacao", "prorrogacao", "prazo suplementar", "prazo adicional"),
        termos_confirmacao_texto=("ctps", "obrigacao de fazer", "guias", "baixa", "anotacao", "retificacao", "cumprimento"),
        fases_permitidas=("liquidacao", "execucao"),
        afastar_familias=("dilacao_prazo",),
    ),
    NucleoDescricaoSpec(
        id="laudo_manifestacao",
        padrao_desc=re.compile(
            r"\b(?:manifestacao\s+(?:sobre|acerca|ao|quanto\s+ao)\s+(?:o\s+)?laudo|impugnacao\s+ao\s+laudo|ciencia\s+d[eo]\s+laudo|concordancia\s+(?:com\s+o\s+)?laudo)\b"
        ),
        exclusoes_desc=("esclarecimentos", "apresentacao de laudo"),
        termos_confirmacao_texto=("laudo", "pericial", "perito", "impugnacao", "manifestacao", "concordancia", "esclarecimentos"),
        fases_permitidas=("conhecimento",),
        afastar_familias=(),
    ),
    NucleoDescricaoSpec(
        id="aditamento_inicial",
        padrao_desc=re.compile(r"\b(?:aditamento\s+(?:a|da)\s+(?:peticao\s+)?inicial|emenda\s+(?:a|da)\s+(?:peticao\s+)?inicial)\b"),
        termos_confirmacao_texto=("aditamento", "emenda", "inicial", "peticao inicial"),
        fases_permitidas=("conhecimento",),
        afastar_familias=(),
    ),
    NucleoDescricaoSpec(
        id="justificativa_ausencia",
        padrao_desc=re.compile(r"\b(?:justificativa\s+de\s+ausencia|atestado\s+medico|reconsideracao\s+d[eo]\s+arquivamento)\b"),
        termos_confirmacao_texto=("ausencia", "audiencia", "atestado", "arquivamento", "justificativa", "reconsideracao"),
        fases_permitidas=("conhecimento",),
        afastar_familias=(),
    ),
    NucleoDescricaoSpec(
        id="penhora_rosto_ou_oficio",
        padrao_desc=re.compile(
            r"\b(?:penhora\s+no\s+rosto|rosto\s+dos\s+autos|protocolo\s+de\s+oficio|comprovante\s+de\s+(?:envio|protocolo)\s+d[eo]\s+oficio)\b"
        ),
        termos_confirmacao_texto=("rosto dos autos", "penhora no rosto", "oficio", "protocolo", "aguardar"),
        fases_permitidas=("execucao",),
        afastar_familias=(),
    ),
)


def diagnosticar_nucleos_descricao(
    descricao: str,
    *,
    fase: str = "",
    texto: str = "",
) -> DiagnosticoDescricao:
    """Identifica núcleos semânticos prioritários sugeridos pela `descricao` e famílias conflitantes a afastar.

    As famílias conflitantes só são efetivamente afastadas quando o `texto` cru da petição
    confirma pelo menos um termo de validação do núcleo (protegendo contra descrições enganosas).
    """
    desc_norm = normalizar_ctx(descricao)
    fase_norm = normalizar_ctx(fase)
    txt_norm = normalizar_ctx(texto)
    if not desc_norm:
        return DiagnosticoDescricao(nucleos=(), familias_afastadas=frozenset(), descricao_norm="")

    casados: List[NucleoDescricaoSpec] = []
    afastadas: set[str] = set()

    for spec in NUCLEOS_DESCRICAO:
        if spec.fases_permitidas and fase_norm:
            if not any(f in fase_norm for f in spec.fases_permitidas):
                continue
        if spec.exclusoes_desc and any(ex in desc_norm for ex in spec.exclusoes_desc):
            continue
        if not spec.padrao_desc.search(desc_norm):
            continue
        # Se há texto cru disponível, exige confirmação mínima no texto para validar o núcleo
        if txt_norm and spec.termos_confirmacao_texto:
            if not any(t in txt_norm for t in spec.termos_confirmacao_texto):
                continue
        casados.append(spec)
        for fam in spec.afastar_familias:
            afastadas.add(fam)

    return DiagnosticoDescricao(
        nucleos=tuple(casados),
        familias_afastadas=frozenset(afastadas),
        descricao_norm=desc_norm,
    )
