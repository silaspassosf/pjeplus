# -*- coding: utf-8 -*-
"""Localização da petição anterior na timeline, extração de núcleo temático e síntese de regex."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Tuple

from .matcher_modelos import limpar_rodape_assinatura, normalizar_ascii
from .tipos import NucleoTematico, PeticaoAnterior


# ---------------------------------------------------------------------------
# 1. Seleção da petição imediatamente anterior na timeline PJe
# ---------------------------------------------------------------------------

_RE_TIPO_ATO_DECISORIO = re.compile(
    r"^(?:despacho|decisao|sentenca|acordao)\b"
)

_RE_RESPOSTA_OFICIO = re.compile(
    r"\b(?:resposta\s+(?:de|a|ao)\s+oficio|oficio\s+(?:resposta|recebido|em\s+resposta))\b"
)

_RE_TIPO_INTERNO_SECRETARIA = re.compile(
    r"(?:"
    r"\bcertidao\b"
    r"|\bintimacao\b"
    r"|\bnotificacao\b"
    r"|\bato\s+ordinatorio\b"
    r"|\bmandado\b"
    r"|\boficio\b"
    r"|\balvara\b"
    r"|\bguia\s+de\s+retirada\b"
    r"|\bedital\b"
    r"|\btermo\s+de\s+conclusao\b"
    r"|\btermo\s+de\s+audiencia\b"
    r"|\bata\s+(?:da|de)\s+audiencia\b"
    r"|\bcomunicacao\b"
    r"|\bexpediente\b"
    r"|\bcarta\s+precatoria\b"
    r"|\bprecatorio\b"
    r"|\brpv\b"
    r"|\brequisicao\s+de\s+pequeno\s+valor\b"
    r"|\baviso\s+de\s+recebimento\b"
    r"|\bcomprovante\s+de\s+devolucao\b"
    r"|\brelatorio\s+de\s+pesquisa\b"
    r"|\bdetalhamento\s+de\s+ordem\b"
    r"|\bminuta\b"
    r")"
)

_TIPOS_GENERICOS: FrozenSet[str] = frozenset(
    {
        "",
        "documento",
        "documento diverso",
        "documentos diversos",
        "outros",
        "outros documentos",
        "anexo",
        "peca",
    }
)

_RE_TITULO_INTERNO_EXPLICITO = re.compile(
    r"^(?:"
    r"certidao\b"
    r"|intimacao\b"
    r"|notificacao\b"
    r"|ato\s+ordinatorio\b"
    r"|mandado\b"
    r"|oficio\b"
    r"|alvara\b"
    r"|guia\s+de\s+retirada\b"
    r"|edital\b"
    r"|termo\s+de\s+conclusao\b"
    r"|termo\s+de\s+audiencia\b"
    r"|ata\s+(?:da|de)\s+audiencia\b"
    r"|comunicacao\b"
    r"|expediente\b"
    r"|carta\s+precatoria\b"
    r"|precatorio\b"
    r"|rpv\b"
    r"|aviso\s+de\s+recebimento\b"
    r"|comprovante\s+de\s+devolucao\b"
    r"|relatorio\s+de\s+pesquisa\b"
    r"|detalhamento\s+de\s+ordem\b"
    r"|minuta\b"
    r")"
)


_PAPEIS_INTERNOS_TL = (
    "servidor",
    "magistrado",
    "diretor de secretaria",
    "assessor",
    "automatizacao",
    "oficial de justica",
    "calculista",
    "distribuidor",
    "secretario",
    "estagiario",
)

_PAPEIS_EXTERNOS_TL = (
    "advogado",
    "perito",
    "procurador",
    "ministerio publico",
    "defensor",
    "parte",
    "terceiro",
    "leiloeiro",
    "administrador judicial",
    "preposto",
    "assistente tecnico",
)

_RE_CERTIDAO_DILIGENCIA = re.compile(
    r"(?:"
    r"pesquisa\s+patrimonial"
    r"|\bprevjud\b"
    r"|\bsniper\b"
    r"|\bsisbajud\b"
    r"|\bbacenjud\b"
    r"|\binfojud\b"
    r"|\brenajud\b"
    r"|\bserp\b"
    r"|\bcensec\b"
    r"|\bccs\b"
    r"|\bsimba\b"
    r"|\bcnib\b"
    r"|devolucao\s+de\s+mandado"
    r"|cumprimento\s+de\s+mandado"
    r"|certidao\s+(?:de\s+)?oficial"
    r"|calculo(?:s)?\s+da\s+contadoria"
    r"|resposta\s+(?:de|ao)\s+oficio"
    r")"
)


def _obter_id_item_timeline(item: Dict[str, Any]) -> str:
    for chave in ("id", "idDocumento", "idUnicoDocumento"):
        val = item.get(chave)
        if val is not None and str(val).strip():
            return str(val).strip()
    return ""


def _eh_documento_interno(
    tipo_norm: str,
    titulo_norm: str,
    papel_norm: str = "",
    usuario_interno: Optional[bool] = None,
) -> bool:
    """Identifica documentos internos/automaticos usando papel/usuarioInterno da timeline + tipo/titulo."""
    if _RE_RESPOSTA_OFICIO.search(tipo_norm) or _RE_RESPOSTA_OFICIO.search(titulo_norm):
        return False

    # Sinais fortes da propria API da timeline do PJe
    if papel_norm:
        if any(p in papel_norm for p in _PAPEIS_EXTERNOS_TL):
            return False
        if any(p in papel_norm for p in _PAPEIS_INTERNOS_TL):
            return True

    if usuario_interno is True:
        # Documento de servidor/juiz e interno (salvo se for explicitamente resposta de oficio)
        return True

    if tipo_norm and tipo_norm not in _TIPOS_GENERICOS:
        return bool(_RE_TIPO_INTERNO_SECRETARIA.search(tipo_norm))

    if titulo_norm:
        return bool(_RE_TITULO_INTERNO_EXPLICITO.search(titulo_norm))

    return False


def _eh_gatilho_diligencia(tipo_norm: str, titulo_norm: str) -> bool:
    blob = f"{tipo_norm} {titulo_norm}".strip()
    return bool(blob and _RE_CERTIDAO_DILIGENCIA.search(blob))


def selecionar_peticao_anterior_detalhada(
    timeline: List[Dict[str, Any]],
    id_doc_ato: int,
    max_recuo: int = 60,
) -> Dict[str, Any]:
    """Localiza a peticao externa anterior ao ato em 2 niveis (direta ou via diligencia/ato intermediario).

    Na timeline PJe, o indice 0 e o documento mais recente; indices maiores
    (idx + 1, idx + 2, ...) sao anteriores no tempo.
    """
    alvo_id = str(id_doc_ato)
    idx_ato: Optional[int] = None
    for i, item in enumerate(timeline):
        if str(item.get("id")) == alvo_id or _obter_id_item_timeline(item) == alvo_id:
            idx_ato = i
            break

    if idx_ato is None:
        return {
            "item": None,
            "distancia": 0,
            "pulados": [],
            "motivo": "ato_nao_encontrado_timeline",
            "vinculo": "",
            "atos_intermediarios": [],
            "gatilhos_intermediarios": [],
        }

    pulados: List[str] = []
    atos_intermediarios: List[str] = []
    gatilhos_intermediarios: List[str] = []

    restantes = len(timeline) - 1 - idx_ato
    limite = restantes if len(timeline) <= 120 else min(max_recuo, restantes)

    for offset in range(1, limite + 1):
        item = timeline[idx_ato + offset]
        tipo_raw = str(item.get("tipo") or item.get("tipoDocumento") or "").strip()
        titulo_raw = str(item.get("titulo") or item.get("descricao") or "").strip()
        papel_raw = str(
            item.get("papelUsuarioDocumento")
            or item.get("papelUsuario")
            or item.get("papel")
            or ""
        ).strip()
        usuario_interno = item.get("usuarioInterno")
        if not isinstance(usuario_interno, bool):
            usuario_interno = None

        tipo_norm = normalizar_ascii(tipo_raw)
        titulo_norm = normalizar_ascii(titulo_raw)
        papel_norm = normalizar_ascii(papel_raw)
        rotulo = f"{tipo_raw}: {titulo_raw}" if titulo_raw and titulo_raw != tipo_raw else (tipo_raw or titulo_raw or "Documento")

        # Outro ato decisorio intermediario: registra e CONTINUA recuando para achar a peticao de origem!
        if _RE_TIPO_ATO_DECISORIO.match(tipo_norm):
            atos_intermediarios.append(rotulo)
            pulados.append(rotulo)
            continue

        if _eh_documento_interno(tipo_norm, titulo_norm, papel_norm=papel_norm, usuario_interno=usuario_interno):
            pulados.append(rotulo)
            if _eh_gatilho_diligencia(tipo_norm, titulo_norm):
                gatilhos_intermediarios.append(rotulo)
            continue

        # Encontrou peticao / peca externa!
        if not atos_intermediarios and not gatilhos_intermediarios:
            vinculo = "direto"
        elif gatilhos_intermediarios:
            vinculo = "via_diligencia"
        else:
            vinculo = "via_ato_intermediario"

        return {
            "item": item,
            "distancia": offset,
            "pulados": pulados,
            "motivo": "",
            "vinculo": vinculo,
            "atos_intermediarios": atos_intermediarios,
            "gatilhos_intermediarios": gatilhos_intermediarios,
        }

    motivo_final = "sem_peticao_entre_atos" if atos_intermediarios else "limite_recuo_sem_peticao"
    return {
        "item": None,
        "distancia": limite,
        "pulados": pulados,
        "motivo": motivo_final,
        "vinculo": "",
        "atos_intermediarios": atos_intermediarios,
        "gatilhos_intermediarios": gatilhos_intermediarios,
    }


def selecionar_peticao_anterior(
    timeline: List[Dict[str, Any]],
    id_doc_ato: int,
    max_recuo: int = 60,
) -> Tuple[Optional[Dict[str, Any]], int, List[str], str]:
    """Wrapper retrocompativel de selecionar_peticao_anterior_detalhada."""
    res = selecionar_peticao_anterior_detalhada(timeline, id_doc_ato, max_recuo=max_recuo)
    return (res["item"], res["distancia"], res["pulados"], res["motivo"])


# ---------------------------------------------------------------------------
# 2. Limpeza de boilerplate e extração de seção de requerimentos
# ---------------------------------------------------------------------------

_RE_LINHA_CABECALHO_PETICAO = re.compile(
    r"(?i)^\s*(?:"
    r"excelent[ií]ssim[oa]\b"
    r"|exm[oa]\.?\s*(?:sr|sra)\.?\b"
    r"|ilustr[ií]ssim[oa]\b"
    r"|ao\s+(?:douto\s+|dd\.?\s+)?ju[ií]zo\s+da\b"
    r"|poder\s+judici[aá]rio\b"
    r"|justi[cç]a\s+do\s+trabalho\b"
    r"|tribunal\s+regional\s+do\s+trabalho\b"
    r"|\d+[aª°]?\s*vara\s+do\s+trabalho\b"
    r"|processo\s*(?:n[º°o\.]*|eletr[oô]nico|trabalhista)?"
    r"\s*[:\-]?\s*\d"
    r"|autos\s*(?:do\s+processo\s*)?(?:n[º°o\.]*)?\s*[:\-]?\s*\d"
    r"|proc\.?\s*(?:n[º°o\.]*)?\s*[:\-]?\s*\d"
    r"|(?:reclamante|reclamad[oa]|autor(?:a)?|r[eé]u|exequente|executad[oa]|embargante|embargad[oa]|agravante|agravad[oa]|recorrente|recorrid[oa])\s*[:\-]"
    r"|n[uú]mero\s+do\s+documento\s*:"
    r"|num\.\s*\d+\s*[-–—]\s*p[aá]g\.?\s*\d+"
    r"|p[aá]gina\s+\d+\s+de\s+\d+"
    r")"
)

_RE_CLAUSULA_QUALIFICACAO = re.compile(
    r"(?is)^.{0,450}?"
    r"(?:j[aá]\s+(?:devidamente\s+)?qualificad[oa]s?\s+nos\s+autos"
    r"|nos\s+autos\s+da\s+(?:reclama[cç][aã]o|a[cç][aã]o)\s+trabalhista)"
    r".{0,350}?"
    r"(?:v(?:em|êm)\s*,?\s*(?:mui\s+)?(?:respeitosamente\s*,?\s*)?"
    r"(?:por\s+(?:interm[eé]dio\s+de\s+)?seu(?:s)?\s+(?:advogad[oa]s?|procurador(?:es|as)?|patron[oa]s?)(?:\s+(?:que\s+esta\s+subscreve|infra[\s\-]?assinad[oa]s?|abaixo[\s\-]?assinad[oa]s?))?\s*,?\s*)?"
    r"(?:[aà]\s+(?:digna\s+|ilustre\s+|honrosa\s+)?presen[cç]a\s+de\s+v(?:ossa|\.)\s*ex(?:cel[eê]ncia|a\.?)\s*,?\s*)?"
    r"(?:por\s+(?:interm[eé]dio\s+de\s+)?seu(?:s)?\s+(?:advogad[oa]s?|procurador(?:es|as)?|patron[oa]s?)(?:\s+(?:que\s+esta\s+subscreve|infra[\s\-]?assinad[oa]s?|abaixo[\s\-]?assinad[oa]s?))?\s*,?\s*)?"
    r")"
)

_RE_FECHO_CORTESIA = re.compile(
    r"(?i)(?:"
    r"\b(?:nestes|nesses)\s+termos\s*,?\s*(?:pede|requer)(?:\s+e\s+espera)?\s+(?:junta(?:da)?\s+e\s+)?deferimento\.?"
    r"|\btermos\s+em\s+que\s*,?\s*(?:pede|requer)(?:\s+e\s+espera)?\s+deferimento\.?"
    r"|\bpede(?:\s+e\s+espera)?\s+deferimento\.?"
    r"|\b(?:documento\s+)?assinado\s+eletronicamente\s+por\b.*"
    r"|\bn[uú]mero\s+do\s+documento\s*:.*"
    r"|\bnum\.\s*\d+\s*[-–—]\s*p[aá]g\.?\s*\d+.*"
    r")"
)

_RE_LINHA_ASSINATURA_ADV = re.compile(
    r"(?i)^\s*(?:oab\s*/?\s*[a-z]{2}\s*(?:n[º°\.]*)?\s*[\d.\-a-z]+|advogad[oa]\s*$|s[aã]o\s+paulo(?:\s*/\s*sp)?\s*,\s*\d{1,2}\s+de\s+[a-zçáéíóúâêôãõ]+\s+de\s+\d{4}\.?)\s*$"
)

_RE_MARCADORES_REQUERIMENTO = re.compile(
    r"(?i)\b(?:"
    r"ante\s+o\s+exposto"
    r"|diante\s+do\s+exposto"
    r"|pelo\s+exposto"
    r"|face\s+ao\s+exposto"
    r"|isto\s+posto"
    r"|vem\s+(?:requerer|informar|apresentar|impugnar|manifestar|comprovar|indicar|discordar|concordar|desistir|ratificar|juntar|esclarecer|pleitear|solicitar|postular|opor|interpor)"
    r"|requer(?:er|-se|emos|imentos?)?"
    r"|pede(?:-se|m)?"
    r"|pleiteia(?:m)?"
    r"|solicita(?:m|-se)?"
    r"|pugna(?:m)?"
    r"|postula(?:m)?"
    r"|dos?\s+pedidos?"
    r")"
)


def limpar_boilerplate_peticao(texto: str) -> str:
    """Remove endereçamento, qualificação pura, fecho e rodapés PJe preservando miolo e pedidos."""
    if not texto:
        return ""

    s = str(texto).replace("\r\n", "\n").replace("\r", "\n")
    s = limpar_rodape_assinatura(s)

    # Remove rodapés PJe distribuídos entre páginas de PDF.
    s = re.sub(r"(?im)^\s*num\.\s*\d+\s*[-–—]\s*p[aá]g\.?\s*\d+\s*$", "", s)
    s = re.sub(r"(?im)^\s*n[uú]mero\s+do\s+documento\s*:.*$", "", s)
    s = re.sub(r"(?im)^\s*assinado\s+eletronicamente\s+por:.*$", "", s)
    s = re.sub(r"(?im)^\s*https?://pje\.trt2[^\s]*\s*$", "", s)

    linhas = s.split("\n")
    filtradas: List[str] = []
    em_cabecalho = True

    for idx, linha in enumerate(linhas):
        st = linha.strip()
        if not st:
            if filtradas and filtradas[-1] != "":
                filtradas.append("")
            continue

        # Remove cabeçalho no início do documento (primeiras ~25 linhas).
        if em_cabecalho and idx < 25:
            if _RE_LINHA_CABECALHO_PETICAO.match(st):
                continue
            # Continuação curta de endereçamento em caixa alta (ex.: "DA COMARCA DE SÃO PAULO - SP").
            if len(st) <= 90 and st.isupper() and any(
                w in normalizar_ascii(st)
                for w in ("vara", "trabalho", "juiz", "comarca", "regiao", "tribunal", "processo", "sao paulo")
            ):
                continue
            em_cabecalho = False

        if _RE_LINHA_ASSINATURA_ADV.match(st):
            continue

        # Limpa cláusula de fecho dentro da linha.
        st_sem_fecho = _RE_FECHO_CORTESIA.sub("", st).strip()
        if not st_sem_fecho:
            continue

        filtradas.append(st_sem_fecho)

    texto_reunido = "\n".join(filtradas)

    # Quebra em parágrafos para higienizar qualificações preservando pedidos no mesmo parágrafo.
    paragrafos = [p.strip() for p in re.split(r"\n{2,}", texto_reunido) if p.strip()]
    paragrafos_limpos: List[str] = []
    for p in paragrafos:
        p_norm = normalizar_ascii(p)
        m_qual = _RE_CLAUSULA_QUALIFICACAO.match(p)
        if m_qual:
            restante = p[m_qual.end() :].lstrip(" ,;:-–—")
            # Se o que sobrou for apenas fórmula vazia ("expor e requerer o que segue:"), descarta.
            restante_norm = normalizar_ascii(restante)
            if len(restante_norm) < 18 or re.fullmatch(
                r"(?:expor\s+e\s+)?(?:requerer|dizer|manifestar|informar)\s+(?:o\s+que\s+segue|conforme\s+segue|nos\s+termos\s+abaixo)[:.]?",
                restante_norm,
            ):
                continue
            p = restante
        elif (
            "ja devidamente qualificad" in p_norm
            and "presenca de vossa excelencia" in p_norm
            and len(p_norm) < 260
            and not _RE_MARCADORES_REQUERIMENTO.search(p_norm)
        ):
            continue

        paragrafos_limpos.append(p)

    resultado = "\n\n".join(paragrafos_limpos).strip()
    resultado = re.sub(r"\n{3,}", "\n\n", resultado)
    return resultado


def extrair_secao_requerimentos(texto_limpo: str, max_chars: int = 2500) -> str:
    """Seleciona parágrafos/frases com marcadores de pedido/objeto, preservando o final."""
    if not texto_limpo or not texto_limpo.strip():
        return ""

    blocos = [b.strip() for b in re.split(r"\n{2,}", texto_limpo) if b.strip()]
    if len(blocos) <= 1:
        # Se não houver divisão em parágrafos, divide por quebras simples ou frases.
        blocos = [b.strip() for b in texto_limpo.split("\n") if b.strip()]
    if len(blocos) <= 1:
        blocos = [b.strip() for b in re.split(r"(?<=[.!?;])\s+", texto_limpo) if b.strip()]

    selecionados_idx: List[int] = []
    selecionados_set = set()

    for i, bloco in enumerate(blocos):
        if _RE_MARCADORES_REQUERIMENTO.search(bloco):
            if i not in selecionados_set:
                selecionados_idx.append(i)
                selecionados_set.add(i)
            # Se o bloco termina abrindo itens (":" ou "requer:"), inclui até 2 blocos seguintes.
            if bloco.rstrip().endswith(":") or len(bloco) < 140:
                for nxt in (i + 1, i + 2):
                    if nxt < len(blocos) and nxt not in selecionados_set:
                        selecionados_idx.append(nxt)
                        selecionados_set.add(nxt)

    if not selecionados_idx:
        # Fallback: pega trecho final (onde normalmente estão os pedidos) se longo.
        if len(texto_limpo) <= max_chars:
            return texto_limpo.strip()
        return texto_limpo[-max_chars:].strip()

    # Monta preservando os trechos mais próximos do final quando excede max_chars.
    selecionados = [blocos[i] for i in sorted(selecionados_idx)]
    junto = "\n\n".join(selecionados)
    if len(junto) <= max_chars:
        return junto

    # Prioriza os blocos finais e, se sobrar espaço, o primeiro bloco (objeto inicial).
    escolhidos_reverso: List[str] = []
    tamanho = 0
    for bloco in reversed(selecionados):
        custo = len(bloco) + (2 if escolhidos_reverso else 0)
        if tamanho + custo <= max_chars:
            escolhidos_reverso.append(bloco)
            tamanho += custo
        elif not escolhidos_reverso:
            escolhidos_reverso.append(bloco[-max_chars:])
            tamanho = max_chars
            break
        else:
            break

    escolhidos = list(reversed(escolhidos_reverso))
    return "\n\n".join(escolhidos).strip()


# ---------------------------------------------------------------------------
# 3. Fuzzy matching otimizado em Python puro (Levenshtein + janelas de tokens)
# ---------------------------------------------------------------------------

def distancia_levenshtein_normalizada(a: str, b: str) -> float:
    """Similaridade baseada em distância de Levenshtein normalizada em [0.0, 1.0]."""
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0

    len_a = len(a)
    len_b = len(b)
    max_len = max(len_a, len_b)

    # Corte rápido de prefixo e sufixo idênticos para reduzir o núcleo do DP.
    inicio = 0
    min_len = min(len_a, len_b)
    while inicio < min_len and a[inicio] == b[inicio]:
        inicio += 1

    fim_a = len_a
    fim_b = len_b
    while fim_a > inicio and fim_b > inicio and a[fim_a - 1] == b[fim_b - 1]:
        fim_a -= 1
        fim_b -= 1

    sa = a[inicio:fim_a]
    sb = b[inicio:fim_b]
    if not sa:
        return 1.0 - (len(sb) / float(max_len))
    if not sb:
        return 1.0 - (len(sa) / float(max_len))

    # Garante len(sb) <= len(sa) para menor consumo de memória.
    if len(sa) < len(sb):
        sa, sb = sb, sa

    prev = list(range(len(sb) + 1))
    for i, ch_a in enumerate(sa, start=1):
        curr = [i] + [0] * len(sb)
        for j, ch_b in enumerate(sb, start=1):
            custo = 0 if ch_a == ch_b else 1
            ins = curr[j - 1] + 1
            dele = prev[j] + 1
            sub = prev[j - 1] + custo
            curr[j] = ins if ins < dele and ins < sub else (dele if dele < sub else sub)
        prev = curr

    dist = prev[-1]
    return max(0.0, 1.0 - (dist / float(max_len)))


def _bigramas_chars(texto: str) -> Counter:
    if len(texto) < 2:
        return Counter({texto: 1}) if texto else Counter()
    return Counter(texto[i : i + 2] for i in range(len(texto) - 1))


def _fuzzy_match_frase_pretokenizado(
    frase_norm: str,
    alvo_tokens: Sequence[str],
    alvo_bigrams: Counter,
    alvo_total_bigrams: int,
    texto_norm: str,
    texto_tokens: Sequence[str],
    limiar: float = 0.80,
    texto_token_pos: Optional[Dict[str, List[int]]] = None,
) -> Tuple[float, str]:
    """Busca fuzzy rapida ancorada por tokens/prefixos (evita varrer todas as janelas)."""
    if not frase_norm or not texto_norm:
        return (0.0, "")

    if frase_norm in texto_norm:
        return (1.0, frase_norm)

    n = len(alvo_tokens)
    m = len(texto_tokens)
    if n == 0 or m == 0:
        return (0.0, "")

    # Pre-filtro rapido por tokens ancora (>= 4 chars): seleciona apenas posicoes promissoras!
    ancoras = [t for t in alvo_tokens if len(t) >= 4] or list(alvo_tokens)
    posicoes_cand: set = set()

    if texto_token_pos is not None:
        for anc in ancoras:
            hits = texto_token_pos.get(anc)
            if hits:
                for pos in hits:
                    ini = max(0, pos - n + 1)
                    fim = min(m - 1, pos)
                    for p in range(ini, fim + 1):
                        posicoes_cand.add(p)
            elif len(anc) >= 5:
                pref = anc[:4]
                hits_p = texto_token_pos.get(f"__p4_{pref}")
                if hits_p:
                    for pos in hits_p[:12]:
                        ini = max(0, pos - n + 1)
                        fim = min(m - 1, pos)
                        for p in range(ini, fim + 1):
                            posicoes_cand.add(p)
    else:
        anc_set = set(ancoras)
        prefs = {a[:4] for a in ancoras if len(a) >= 5}
        for pos, tok in enumerate(texto_tokens):
            if tok in anc_set or (len(tok) >= 4 and tok[:4] in prefs):
                ini = max(0, pos - n + 1)
                fim = min(m - 1, pos)
                for p in range(ini, fim + 1):
                    posicoes_cand.add(p)

    if not posicoes_cand:
        return (0.0, "")

    alvo_len = len(frase_norm)
    melhor_score = 0.0
    melhor_trecho = ""
    tamanhos = [n] if n < 3 else [n, n - 1, n + 1]

    # Limita avaliacao a no maximo 30 posicoes ancoradas
    for i in sorted(posicoes_cand)[:30]:
        for tam in tamanhos:
            if tam <= 0 or i + tam > m:
                continue
            janela = " ".join(texto_tokens[i : i + tam])
            j_len = len(janela)
            min_l = j_len if j_len < alvo_len else alvo_len
            max_l = alvo_len if j_len < alvo_len else j_len
            if (min_l / float(max_l)) < limiar:
                continue

            if alvo_total_bigrams >= 4:
                jan_bigrams = _bigramas_chars(janela)
                inter = sum((alvo_bigrams & jan_bigrams).values())
                if (inter / float(alvo_total_bigrams)) < (limiar - 0.25):
                    continue

            score = distancia_levenshtein_normalizada(frase_norm, janela)
            if score > melhor_score:
                melhor_score = score
                melhor_trecho = janela
                if melhor_score >= 0.96:
                    return (round(melhor_score, 4), melhor_trecho)

    if melhor_score >= limiar:
        return (round(melhor_score, 4), melhor_trecho)
    return (0.0, "")


def fuzzy_match_frase(
    frase_alvo: str,
    texto_norm: str,
    limiar: float = 0.80,
) -> Tuple[float, str]:
    """Busca fuzzy rápida de frase sobre janelas de tokens em texto normalizado."""
    frase_limpa = re.sub(r"[^a-z0-9]+", " ", normalizar_ascii(frase_alvo)).strip()
    texto_limpo = re.sub(r"[^a-z0-9]+", " ", normalizar_ascii(texto_norm)).strip()
    if not frase_limpa or not texto_limpo:
        return (0.0, "")

    if frase_limpa in texto_limpo:
        return (1.0, frase_limpa)

    alvo_tokens = frase_limpa.split()
    texto_tokens = texto_limpo.split()
    alvo_bigrams = _bigramas_chars(frase_limpa)
    alvo_total = sum(alvo_bigrams.values())

    return _fuzzy_match_frase_pretokenizado(
        frase_norm=frase_limpa,
        alvo_tokens=alvo_tokens,
        alvo_bigrams=alvo_bigrams,
        alvo_total_bigrams=alvo_total,
        texto_norm=texto_limpo,
        texto_tokens=texto_tokens,
        limiar=limiar,
    )


# ---------------------------------------------------------------------------
# 4. Catálogo de 40 núcleos temáticos trabalhistas + descoberta livre
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DefinicaoNucleo:
    """Definição de um núcleo temático trabalhista no catálogo."""

    nucleo_id: str
    rotulo: str
    regexes: Tuple[str, ...]
    frases_fuzzy: Tuple[str, ...]
    sinais_tipo_titulo: Tuple[str, ...] = ()
    afinidade_perito: int = 0  # +1 típico de perito, -1 típico de parte, 0 neutro


_CATALOGO_NUCLEOS: Tuple[DefinicaoNucleo, ...] = (
    DefinicaoNucleo(
        nucleo_id="acordo_homologacao",
        rotulo="Homologação de Acordo",
        regexes=(
            r"\b(?:homologacao\s+(?:de|do)\s+acordo|homologar\s+o\s+acordo|requer(?:em)?\s+a\s+homologacao\s+(?:de|do)\s+acordo)\b",
            r"\b(?:entabularam|celebraram|firmaram|compuseram)\s+(?:o\s+presente\s+)?acordo\b",
            r"\b(?:minuta|termo|peticao)\s+de\s+acordo\b",
            r"\bacordo\s+(?:judicial|extrajudicial|trabalhista)\s+(?:para\s+homologacao|firmado|celebrado)\b",
        ),
        frases_fuzzy=(
            "homologacao de acordo",
            "requerem a homologacao do acordo",
            "celebraram o presente acordo",
            "termo de acordo judicial",
        ),
        sinais_tipo_titulo=(r"\b(?:acordo|homologacao\s+de\s+acordo|transacao)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="acordo_descumprimento",
        rotulo="Descumprimento de Acordo",
        regexes=(
            r"\b(?:descumprimento|inadimplemento|inadimplencia)\s+(?:de|do)\s+acordo\b",
            r"\b(?:nao\s+(?:cumpriu|pagou|quitou|efetuou)\s+(?:a\s+parcela|o\s+acordo)|atraso\s+no\s+pagamento\s+d[ao]\s+(?:parcela|acordo))\b",
            r"\b(?:execucao\s+da\s+clausula\s+penal|vencimento\s+antecipado\s+das\s+parcelas|multa\s+por\s+descumprimento\s+de\s+acordo)\b",
            r"\bnoticia\s+(?:o\s+)?descumprimento\s+d[eo]\s+acordo\b",
        ),
        frases_fuzzy=(
            "descumprimento de acordo",
            "inadimplemento do acordo",
            "execucao da clausula penal",
            "vencimento antecipado das parcelas",
        ),
        sinais_tipo_titulo=(r"\b(?:descumprimento\s+de\s+acordo|inadimplemento)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="acordo_quitacao",
        rotulo="Quitação de Acordo",
        regexes=(
            r"\b(?:quitacao\s+(?:integral\s+)?d[eo]\s+acordo|cumprimento\s+integral\s+d[eo]\s+acordo)\b",
            r"\b(?:comprova(?:r|cao)?\s+(?:a\s+)?quitacao\s+d[eo]\s+acordo|acordo\s+(?:integralmente\s+)?quitado)\b",
            r"\b(?:nada\s+mais\s+tendo\s+a\s+reclamar|extincao\s+d[ao]\s+(?:execucao|feito)\s+pelo\s+cumprimento\s+do\s+acordo)\b",
        ),
        frases_fuzzy=(
            "quitacao integral do acordo",
            "cumprimento integral do acordo",
            "comprovar a quitacao do acordo",
        ),
        sinais_tipo_titulo=(r"\b(?:quitacao\s+de\s+acordo|cumprimento\s+de\s+acordo)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="habilitacao_procuracao_substabelecimento",
        rotulo="Habilitação, Procuração e Substabelecimento",
        regexes=(
            r"\b(?:habilitacao\s+(?:de\s+advogado|nos\s+autos)|requer\s+(?:a\s+)?(?:sua\s+)?habilitacao\s+nos\s+autos)\b",
            r"\b(?:juntada\s+de\s+(?:procuracao|substabelecimento|instrumento\s+de\s+mandato)|junta\s+procuracao|substabelecimento\s+(?:com|sem)\s+reserva)\b",
            r"\b(?:cadastramento\s+de\s+advogado|intimacoes\s+exclusivas?\s+em\s+nome\s+d[eoa]|publicacoes\s+exclusivas?\s+em\s+nome)\b",
        ),
        frases_fuzzy=(
            "habilitacao nos autos",
            "juntada de procuracao e substabelecimento",
            "intimacoes exclusivas em nome de",
            "cadastramento de advogado",
        ),
        sinais_tipo_titulo=(
            r"\b(?:habilitacao|procuracao|substabelecimento|instrumento\s+de\s+mandato)\b",
        ),
    ),
    DefinicaoNucleo(
        nucleo_id="exclusao_advogado_cadastro",
        rotulo="Exclusão / Renúncia de Advogado",
        regexes=(
            r"\b(?:renuncia\s+(?:ao\s+mandato|de\s+mandato|aos\s+poderes)|renunciar\s+ao\s+mandato)\b",
            r"\b(?:exclusao\s+(?:do\s+nome|de\s+advogado|do\s+cadastro|da\s+capa)|descadastramento\s+(?:de\s+advogado|nos\s+autos))\b",
            r"\b(?:revogacao\s+(?:de|da)\s+procuracao|revogacao\s+de\s+mandato|retirada\s+do\s+nome\s+das\s+(?:intimacoes|publicacoes))\b",
            r"\b(?:nao\s+representa\s+mais|deixou\s+de\s+patrocinar|art\.?\s*112\s+do\s+cpc)\b",
        ),
        frases_fuzzy=(
            "renuncia ao mandato",
            "exclusao do cadastro de advogados",
            "revogacao de procuracao",
            "retirada do nome das publicacoes",
        ),
        sinais_tipo_titulo=(
            r"\b(?:renuncia\s+de\s+mandato|exclusao\s+de\s+advogado|revogacao\s+de\s+procuracao|descadastramento)\b",
        ),
    ),
    DefinicaoNucleo(
        nucleo_id="calculos_apresentacao",
        rotulo="Apresentação de Cálculos de Liquidação",
        regexes=(
            r"\b(?:apresenta(?:r|cao)?\s+(?:os\s+|seus\s+)?calculos\s+de\s+liquidacao|junta(?:da)?\s+d[eo]s?\s+calculos\s+de\s+liquidacao)\b",
            r"\b(?:planilha\s+de\s+calculos|calculos\s+elaborados\s+(?:no\s+)?pje[\s\-]?calc|resumo\s+d[eo]\s+calculo\s+de\s+liquidacao)\b",
            r"\b(?:liquidacao\s+de\s+sentenca|calculos\s+atualizados\s+do\s+credito|art\.?\s*879\s*,?\s*(?:§|par\.?)?\s*1[º°o]?[\s\-]?b)\b",
        ),
        frases_fuzzy=(
            "apresentacao de calculos de liquidacao",
            "junta calculos de liquidacao",
            "planilha de calculos atualizados",
            "calculos elaborados no pje calc",
        ),
        sinais_tipo_titulo=(
            r"\b(?:calculos?\s+de\s+liquidacao|apresentacao\s+de\s+calculos?|planilha\s+de\s+calculos?|pje[\s\-]?calc)\b",
        ),
    ),
    DefinicaoNucleo(
        nucleo_id="calculos_impugnacao",
        rotulo="Impugnação aos Cálculos",
        regexes=(
            r"\b(?:impugnacao\s+(?:aos|dos)\s+calculos|impugnar\s+os\s+calculos|impugnacao\s+a\s+conta\s+de\s+liquidacao)\b",
            r"\b(?:discorda(?:ncia)?\s+(?:dos|quanto\s+aos)\s+calculos|divergencia\s+nos\s+calculos|erros?\s+nos\s+calculos)\b",
            r"\b(?:art\.?\s*879\s*,?\s*(?:§|par\.?)?\s*2[º°o]?|impugnacao\s+a\s+sentenca\s+de\s+liquidacao)\b",
        ),
        frases_fuzzy=(
            "impugnacao aos calculos de liquidacao",
            "discorda dos calculos apresentados",
            "impugnacao a conta de liquidacao",
            "erros nos calculos apresentados",
        ),
        sinais_tipo_titulo=(
            r"\b(?:impugnacao\s+(?:aos|de)\s+calculos?|impugnacao\s+a\s+liquidacao)\b",
        ),
    ),
    DefinicaoNucleo(
        nucleo_id="calculos_concordancia",
        rotulo="Concordância com Cálculos",
        regexes=(
            r"\b(?:concorda(?:ncia)?\s+com\s+os\s+calculos|anui(?:r|ncia)?\s+com\s+os\s+calculos|nada\s+a\s+opor\s+aos\s+calculos)\b",
            r"\b(?:requer\s+a\s+homologacao\s+dos\s+calculos|homologacao\s+dos\s+calculos\s+(?:apresentados|periciais|do\s+juizo))\b",
            r"\b(?:calculos\s+estao\s+corretos|sem\s+impugnacao\s+aos\s+calculos)\b",
        ),
        frases_fuzzy=(
            "concorda com os calculos apresentados",
            "concordancia com os calculos",
            "requer a homologacao dos calculos",
            "nada a opor aos calculos",
        ),
        sinais_tipo_titulo=(r"\b(?:concordancia\s+com\s+calculos?|homologacao\s+de\s+calculos?)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="pericia_laudo",
        rotulo="Entrega de Laudo Pericial",
        regexes=(
            r"\b(?:junta(?:da)?\s+(?:o\s+|do\s+)?laudo\s+pericial|apresenta(?:r|cao)?\s+(?:o\s+|do\s+)?laudo\s+pericial|encaminha\s+o\s+laudo\s+pericial)\b",
            r"\b(?:laudo\s+pericial\s+(?:medico|tecnico|contabil|de\s+insalubridade|de\s+periculosidade|ergonomico))\b",
            r"\b(?:perito\s+(?:do\s+juizo|judicial)\s+.{0,60}laudo\s+pericial|conclusao\s+do\s+laudo\s+pericial)\b",
        ),
        frases_fuzzy=(
            "apresenta laudo pericial",
            "juntada do laudo pericial",
            "laudo pericial medico",
            "laudo pericial de insalubridade",
        ),
        sinais_tipo_titulo=(r"\b(?:laudo\s+pericial|laudo\s+medico|laudo\s+tecnico|laudo\s+contabil)\b",),
        afinidade_perito=1,
    ),
    DefinicaoNucleo(
        nucleo_id="pericia_esclarecimentos",
        rotulo="Esclarecimentos Periciais",
        regexes=(
            r"\b(?:esclarecimentos?\s+(?:periciais|ao\s+laudo|sobre\s+o\s+laudo|dos?\s+quesitos\s+complementares))\b",
            r"\b(?:presta(?:r)?\s+esclarecimentos\s+(?:ao\s+laudo|periciais|solicitados)|laudo\s+complementar)\b",
            r"\b(?:resposta\s+aos\s+quesitos\s+complementares|ratifica\s+o\s+laudo\s+pericial)\b",
        ),
        frases_fuzzy=(
            "esclarecimentos ao laudo pericial",
            "prestar esclarecimentos periciais",
            "quesitos complementares ao perito",
            "laudo pericial complementar",
        ),
        sinais_tipo_titulo=(r"\b(?:esclarecimentos?\s+pericia(?:l|is)|esclarecimentos?\s+do\s+perito|laudo\s+complementar)\b",),
        afinidade_perito=1,
    ),
    DefinicaoNucleo(
        nucleo_id="pericia_impugnacao_laudo",
        rotulo="Impugnação ao Laudo Pericial",
        regexes=(
            r"\b(?:impugnacao\s+(?:ao|do)\s+laudo\s+pericial|impugnar\s+o\s+laudo\s+pericial)\b",
            r"\b(?:manifestacao\s+sobre\s+o\s+laudo\s+pericial.{0,80}(?:impugna|discorda|nulidade|nova\s+pericia))\b",
            r"\b(?:discorda\s+do\s+laudo\s+pericial|nulidade\s+da\s+pericia|realizacao\s+de\s+nova\s+pericia|parecer\s+tecnico\s+divergente)\b",
        ),
        frases_fuzzy=(
            "impugnacao ao laudo pericial",
            "discorda do laudo pericial",
            "realizacao de nova pericia",
            "impugnar o laudo pericial",
        ),
        sinais_tipo_titulo=(r"\b(?:impugnacao\s+ao\s+laudo|manifestacao\s+sobre\s+laudo)\b",),
        afinidade_perito=-1,
    ),
    DefinicaoNucleo(
        nucleo_id="pericia_quesitos",
        rotulo="Apresentação de Quesitos",
        regexes=(
            r"\b(?:apresenta(?:r|cao)?\s+(?:os\s+|seus\s+)?quesitos|rol\s+de\s+quesitos|quesitos\s+(?:tecnicos|medicos|periciais|complementares))\b",
            r"\b(?:indica(?:r|cao)?\s+quesitos|juntada\s+de\s+quesitos|formulacao\s+de\s+quesitos)\b",
        ),
        frases_fuzzy=(
            "apresentacao de quesitos",
            "rol de quesitos periciais",
            "quesitos tecnicos para pericia",
        ),
        sinais_tipo_titulo=(r"\b(?:quesitos|apresentacao\s+de\s+quesitos)\b",),
        afinidade_perito=-1,
    ),
    DefinicaoNucleo(
        nucleo_id="pericia_assistente_tecnico",
        rotulo="Indicação de Assistente Técnico",
        regexes=(
            r"\b(?:indica(?:r|cao)?\s+(?:de\s+|do\s+|seu\s+)?assistente\s+tecnico|nomea(?:cao)?\s+de\s+assistente\s+tecnico)\b",
            r"\b(?:assistente\s+tecnico\s+(?:para\s+acompanhar|indicado)|parecer\s+do\s+assistente\s+tecnico)\b",
        ),
        frases_fuzzy=(
            "indicacao de assistente tecnico",
            "indica assistente tecnico",
            "parecer do assistente tecnico",
        ),
        sinais_tipo_titulo=(r"\b(?:assistente\s+tecnico)\b",),
        afinidade_perito=-1,
    ),
    DefinicaoNucleo(
        nucleo_id="pericia_agendamento_data",
        rotulo="Agendamento / Reagendamento de Perícia",
        regexes=(
            r"\b(?:agenda(?:mento|da|r)?\s+(?:de|da)\s+pericia|designa(?:cao|da)?\s+(?:de\s+)?data\s+(?:para|da)\s+pericia)\b",
            r"\b(?:informa\s+(?:a\s+)?data\s+(?:e\s+horario\s+)?(?:da|para)\s+(?:realizacao\s+da\s+)?pericia|vistoria\s+pericial\s+(?:agendada|designada))\b",
            r"\b(?:reagendamento\s+(?:de|da)\s+pericia|remarcacao\s+(?:de|da)\s+pericia|nao\s+comparecimento\s+a\s+pericia)\b",
        ),
        frases_fuzzy=(
            "agendamento de pericia",
            "informa data e horario da pericia",
            "reagendamento da pericia",
            "vistoria pericial agendada",
        ),
        sinais_tipo_titulo=(r"\b(?:agendamento\s+de\s+pericia|data\s+da\s+pericia|reagendamento\s+de\s+pericia)\b",),
        afinidade_perito=1,
    ),
    DefinicaoNucleo(
        nucleo_id="pericia_honorarios",
        rotulo="Honorários Periciais",
        regexes=(
            r"\b(?:honorarios\s+periciais|honorarios\s+previos\s+do\s+perito|arbitramento\s+de\s+honorarios\s+periciais)\b",
            r"\b(?:liberacao\s+(?:de|dos)\s+honorarios\s+periciais|requisicao\s+de\s+honorarios\s+periciais|aj[\s\-]?jt)\b",
            r"\b(?:deposito\s+(?:dos|de)\s+honorarios\s+periciais|pagamento\s+(?:dos|de)\s+honorarios\s+periciais)\b",
        ),
        frases_fuzzy=(
            "honorarios periciais",
            "liberacao de honorarios periciais",
            "requisicao de honorarios periciais",
            "deposito dos honorarios previos",
        ),
        sinais_tipo_titulo=(r"\b(?:honorarios\s+periciais|honorarios\s+do\s+perito)\b",),
        afinidade_perito=1,
    ),
    DefinicaoNucleo(
        nucleo_id="pagamento_deposito_comprovante",
        rotulo="Comprovante de Pagamento / Depósito Judicial",
        regexes=(
            r"\b(?:comprovante\s+de\s+(?:pagamento|deposito|transferencia|pix|recolhimento)|guia\s+de\s+deposito\s+judicial)\b",
            r"\b(?:comprova(?:r|cao)?\s+(?:o\s+)?(?:pagamento|deposito|recolhimento)\s+(?:judicial|da\s+parcela|das\s+custas|previdenciario|fiscal|do\s+fgts))\b",
            r"\b(?:guia\s+(?:darf|gps|gru|gfip|grf|fgts)|deposito\s+recursal|deposito\s+em\s+garantia\s+do\s+juizo)\b",
        ),
        frases_fuzzy=(
            "comprovante de pagamento",
            "comprovante de deposito judicial",
            "comprovar o recolhimento",
            "guia de deposito judicial",
        ),
        sinais_tipo_titulo=(
            r"\b(?:comprovante\s+de\s+(?:pagamento|deposito|recolhimento)|guia\s+de\s+deposito|deposito\s+judicial|darf|gps|gru)\b",
        ),
    ),
    DefinicaoNucleo(
        nucleo_id="alvara_liberacao_levantamento",
        rotulo="Expedição de Alvará / Liberação de Valores",
        regexes=(
            r"\b(?:expedicao\s+de\s+alvara|alvara\s+judicial|alvara\s+de\s+levantamento|guia\s+de\s+retirada)\b",
            r"\b(?:liberacao\s+(?:de|dos)\s+valores|levantamento\s+(?:do\s+deposito|de\s+valores|da\s+quantia|do\s+credito|do\s+fgts))\b",
            r"\b(?:transferencia\s+(?:bancaria|via\s+siscondj|para\s+conta)|dados\s+bancarios\s+para\s+(?:liberacao|transferencia|alvara))\b",
        ),
        frases_fuzzy=(
            "expedicao de alvara judicial",
            "liberacao de valores depositados",
            "levantamento do deposito judicial",
            "dados bancarios para transferencia",
        ),
        sinais_tipo_titulo=(r"\b(?:pedido\s+de\s+alvara|liberacao\s+de\s+valores|levantamento\s+de\s+valores|dados\s+bancarios)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="sisbajud_teimosinha",
        rotulo="SISBAJUD / Teimosinha",
        regexes=(
            r"\b(?:sisbajud|bacenjud|teimosinha)\b",
            r"\b(?:reiteracao\s+(?:do\s+|de\s+)?(?:sisbajud|bloqueio\s+on[\s\-]?line|bloqueio\s+de\s+ativos)|bloqueio\s+reiterado\s+(?:por\s+)?30\s+dias)\b",
            r"\b(?:penhora\s+on[\s\-]?line|bloqueio\s+de\s+ativos\s+financeiros|pesquisa\s+de\s+ativos\s+financeiros)\b",
        ),
        frases_fuzzy=(
            "pesquisa via sisbajud teimosinha",
            "bloqueio de ativos financeiros",
            "reiteracao do sisbajud",
            "penhora on line via sisbajud",
        ),
        sinais_tipo_titulo=(r"\b(?:sisbajud|bacenjud|teimosinha|penhora\s+on[\s\-]?line)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="pesquisa_patrimonial_convenios",
        rotulo="Pesquisa Patrimonial / Convênios Judiciais",
        regexes=(
            r"\b(?:ccs|censec|infojud|renajud|sniper|prevjud|serp|crcjud|coaf|simba|caged|cnib|arisp|srei|siel|infoseg|doi)\b",
            r"\b(?:pesquisa\s+patrimonial|convenios?\s+judiciais|sistema\s+de\s+investigacao\s+de\s+movimentacoes\s+bancarias)\b",
            r"\b(?:declaracao\s+de\s+imposto\s+de\s+renda|restricao\s+de\s+veiculos|indisponibilidade\s+de\s+bens|quebra\s+de\s+sigilo\s+(?:fiscal|bancario))\b",
        ),
        frases_fuzzy=(
            "pesquisa patrimonial por convenios",
            "pesquisa infojud renajud ccs",
            "indisponibilidade de bens cnib",
            "consulta sniper censec prevjud",
        ),
        sinais_tipo_titulo=(
            r"\b(?:pesquisa\s+patrimonial|infojud|renajud|ccs|censec|sniper|prevjud|cnib|simba)\b",
        ),
    ),
    DefinicaoNucleo(
        nucleo_id="pesquisa_plataformas_digitais",
        rotulo="Pesquisa em Plataformas Digitais / Meios de Pagamento",
        regexes=(
            r"\b(?:uber|ifood|99\s*pop|99\s*pay|99\s*tecnologia|mercado\s*pago|mercado\s*livre|rappi|picpay|pagseguro|stone|getnet|cielo|redecard|nubank|paypal|airbnb|booking)\b",
            r"\b(?:plataformas?\s+digitais|aplicativos?\s+de\s+(?:entrega|transporte|mobilidade)|credenciadoras?\s+de\s+cartao|maquininhas?\s+de\s+cartao)\b",
        ),
        frases_fuzzy=(
            "oficio as plataformas digitais",
            "pesquisa uber ifood mercado pago",
            "credenciadoras de cartao de credito",
            "aplicativos de entrega e transporte",
        ),
        sinais_tipo_titulo=(r"\b(?:plataformas?\s+digitais|uber|ifood|mercado\s*pago)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="penhora_bloqueio_desbloqueio",
        rotulo="Penhora, Bloqueio ou Desbloqueio de Bens",
        regexes=(
            r"\b(?:desbloqueio\s+(?:de\s+valores|de\s+conta|de\s+veiculo|imediato)|impenhorabilidade\s+(?:de\s+salario|de\s+conta\s+poupanca|do\s+bem\s+de\s+familia|art\.?\s*833))\b",
            r"\b(?:penhora\s+(?:de\s+imovel|de\s+veiculo|de\s+faturamento|de\s+salario|no\s+rosto\s+dos\s+autos|de\s+credito)|indica(?:cao)?\s+de\s+bens?\s+a\s+penhora)\b",
            r"\b(?:substituicao\s+da\s+penhora|levantamento\s+da\s+penhora|excesso\s+de\s+penhora|avaliacao\s+do\s+bem\s+penhorado|hasta\s+publica|leilao\s+judicial)\b",
        ),
        frases_fuzzy=(
            "desbloqueio de valores impenhoraveis",
            "penhora no rosto dos autos",
            "indicacao de bens a penhora",
            "impenhorabilidade de salario",
        ),
        sinais_tipo_titulo=(r"\b(?:penhora|desbloqueio|impenhorabilidade|bloqueio\s+de\s+bens)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="idpj_desconsideracao",
        rotulo="IDPJ / Desconsideração da Personalidade Jurídica",
        regexes=(
            r"\b(?:desconsideracao\s+(?:inversa\s+)?da\s+personalidade\s+juridica|incidente\s+de\s+desconsideracao|idpj)\b",
            r"\b(?:inclusao\s+d[eo]s?\s+socios?\s+no\s+polo\s+passivo|redirecionamento\s+da\s+execucao\s+(?:contra|aos)\s+socios?)\b",
            r"\b(?:grupo\s+economico|sucessao\s+empresarial|art\.?\s*855[\s\-]?a\s+da\s+clt|art\.?\s*133\s+do\s+cpc)\b",
        ),
        frases_fuzzy=(
            "desconsideracao da personalidade juridica",
            "incidente de desconsideracao da personalidade",
            "inclusao dos socios no polo passivo",
            "redirecionamento da execucao aos socios",
        ),
        sinais_tipo_titulo=(r"\b(?:idpj|desconsideracao\s+da\s+personalidade|inclusao\s+de\s+socios)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="agravo_peticao",
        rotulo="Agravo de Petição",
        regexes=(
            r"(?<!contrarrazoes\sao\s)(?<!contrarrazoes\sde\s)(?<!contraminuta\sao\s)\b(?:interpoe|interpor|interposicao\s+de|razoes\s+de)\s+agravo\s+de\s+peticao\b",
            r"(?<!contrarrazoes\sao\s)(?<!contrarrazoes\sde\s)\bagravo\s+de\s+peticao\b.{0,80}\b(?:art\.?\s*897|delimitacao\s+de\s+materias|reforma\s+da\s+decisao)\b",
        ),
        frases_fuzzy=(
            "interposicao de agravo de peticao",
            "razoes de agravo de peticao",
            "agravo de peticao art 897",
        ),
        sinais_tipo_titulo=(r"^(?!.*contra(?:rrazoes|minuta)).*\bagravo\s+de\s+peticao\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="agravo_instrumento",
        rotulo="Agravo de Instrumento",
        regexes=(
            r"(?<!contraminuta\sao\s)(?<!contrarrazoes\sao\s)\b(?:interpoe|interpor|interposicao\s+de|minuta\s+de)\s+agravo\s+de\s+instrumento\b",
            r"(?<!contraminuta\sao\s)\bagravo\s+de\s+instrumento\b.{0,80}\b(?:destrancamento|denegou\s+seguimento|art\.?\s*897\s*,?\s*b)\b",
        ),
        frases_fuzzy=(
            "interposicao de agravo de instrumento",
            "agravo de instrumento para destrancamento",
            "minuta de agravo de instrumento",
        ),
        sinais_tipo_titulo=(r"^(?!.*contra(?:rrazoes|minuta)).*\bagravo\s+de\s+instrumento\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="recurso_ordinario_adesivo",
        rotulo="Recurso Ordinário / Adesivo",
        regexes=(
            r"(?<!contrarrazoes\sao\s)(?<!contrarrazoes\sde\s)\b(?:interpoe|interpor|interposicao\s+de|razoes\s+de)\s+recurso\s+(?:ordinario|adesivo)\b",
            r"(?<!contrarrazoes\sao\s)\brecurso\s+(?:ordinario|adesivo)\b.{0,80}\b(?:art\.?\s*895|reforma\s+da\s+sentenca|egregio\s+tribunal)\b",
        ),
        frases_fuzzy=(
            "interposicao de recurso ordinario",
            "razoes de recurso ordinario",
            "interposicao de recurso adesivo",
        ),
        sinais_tipo_titulo=(r"^(?!.*contra(?:rrazoes|minuta)).*\brecurso\s+(?:ordinario|adesivo)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="embargos_declaracao",
        rotulo="Embargos de Declaração",
        regexes=(
            r"(?<!impugnacao\saos\s)(?<!contrarrazoes\saos\s)\b(?:opo(?:r|e|em|sicao\s+de))\s+embargos\s+de\s+declaracao\b",
            r"\bembargos\s+de\s+declaracao\b.{0,90}\b(?:omissao|contradicao|obscuridade|erro\s+material|art\.?\s*897[\s\-]?a|efeito\s+modificativo|prequestionamento)\b",
        ),
        frases_fuzzy=(
            "embargos de declaracao por omissao",
            "opor embargos de declaracao",
            "omissao contradicao obscuridade",
        ),
        sinais_tipo_titulo=(r"^(?!.*(?:impugnacao|contrarrazoes|manifestacao)).*\bembargos\s+de\s+declaracao\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="embargos_execucao_penhora",
        rotulo="Embargos à Execução / à Penhora",
        regexes=(
            r"(?<!impugnacao\saos\s)\b(?:opo(?:r|e|em|sicao\s+de))\s+embargos\s+a\s+(?:execucao|penhora)\b",
            r"\b(?:embargos\s+a\s+(?:execucao|penhora)|embargos\s+de\s+terceiro|excecao\s+de\s+pre[\s\-]?executividade)\b",
            r"\b(?:art\.?\s*884\s+da\s+clt|excesso\s+de\s+execucao|garantia\s+do\s+juizo.{0,60}embargos)\b",
        ),
        frases_fuzzy=(
            "embargos a execucao",
            "embargos a penhora",
            "excecao de pre executividade",
            "excesso de execucao",
        ),
        sinais_tipo_titulo=(
            r"^(?!.*impugnacao).*\b(?:embargos\s+a\s+(?:execucao|penhora)|excecao\s+de\s+pre[\s\-]?executividade)\b",
        ),
    ),
    DefinicaoNucleo(
        nucleo_id="contrarrazoes",
        rotulo="Contrarrazões / Contraminuta",
        regexes=(
            r"\b(?:contra[\s\-]?razoes\s+(?:ao|de|a)\s+(?:recurso\s+ordinario|recurso\s+adesivo|agravo\s+de\s+peticao|recurso\s+de\s+revista)|apresenta(?:r)?\s+contra[\s\-]?razoes)\b",
            r"\b(?:contra[\s\-]?minuta\s+(?:ao|de)\s+agravo|impugnacao\s+aos\s+embargos\s+(?:a\s+execucao|de\s+declaracao))\b",
            r"\b(?:manutencao\s+da\s+(?:r\.\s*)?(?:sentenca|decisao)\s+recorrida|desprovimento\s+do\s+(?:recurso|agravo))\b",
        ),
        frases_fuzzy=(
            "contrarrazoes ao recurso ordinario",
            "contrarrazoes ao agravo de peticao",
            "contraminuta ao agravo de instrumento",
            "impugnacao aos embargos a execucao",
        ),
        sinais_tipo_titulo=(
            r"\b(?:contra[\s\-]?razoes|contra[\s\-]?minuta|impugnacao\s+aos\s+embargos)\b",
        ),
    ),
    DefinicaoNucleo(
        nucleo_id="citacao_intimacao_novo_endereco",
        rotulo="Citação / Intimação / Novo Endereço",
        regexes=(
            r"\b(?:informa(?:r)?\s+novo\s+endereco|indica(?:r|cao)?\s+(?:de\s+)?novo\s+endereco|endereco\s+atualizado\s+d[ao]\s+(?:reclamad[oa]|executad[oa]|testemunha|parte))\b",
            r"\b(?:citacao\s+(?:por\s+edital|por\s+oficial\s+de\s+justica|no\s+novo\s+endereco|postal)|renovacao\s+da\s+(?:citacao|intimacao|notificacao))\b",
            r"\b(?:pesquisa\s+de\s+endereco|busca\s+de\s+endereco|devolucao\s+de\s+notificacao)\b",
        ),
        frases_fuzzy=(
            "informa novo endereco para citacao",
            "citacao por oficial de justica",
            "citacao por edital",
            "pesquisa de endereco atualizado",
        ),
        sinais_tipo_titulo=(r"\b(?:novo\s+endereco|citacao|indicacao\s+de\s+endereco)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="expedicao_oficio_mandado",
        rotulo="Expedição de Ofício ou Mandado",
        regexes=(
            r"\b(?:expedicao\s+de\s+oficio|oficiar\s+(?:ao|a|o)\s+(?:inss|caixa|banco|detran|cartorio|receita|junta\s+comercial|orgao|empresa))\b",
            r"\b(?:expedicao\s+de\s+mandado\s+(?:de\s+(?:constatacao|penhora|avaliacao|busca|imissao|cumprimento|intimacao|citacao)))\b",
            r"\b(?:reiteracao\s+de\s+oficio|resposta\s+(?:de|ao)\s+oficio|carta\s+precatoria)\b",
        ),
        frases_fuzzy=(
            "requer expedicao de oficio",
            "expedicao de mandado de constatacao",
            "reiteracao de oficio",
            "resposta ao oficio judicial",
        ),
        sinais_tipo_titulo=(r"\b(?:pedido\s+de\s+oficio|resposta\s+(?:de|a|ao)\s+oficio|expedicao\s+de\s+oficio|expedicao\s+de\s+mandado)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="dilacao_prorrogacao_prazo",
        rotulo="Dilação / Prorrogação de Prazo",
        regexes=(
            r"\b(?:dilacao\s+(?:de|do)\s+prazo|prorrogacao\s+(?:de|do)\s+prazo|devolucao\s+(?:de|do)\s+prazo|restituicao\s+(?:de|do)\s+prazo)\b",
            r"\b(?:prazo\s+suplementar|prazo\s+adicional|estender\s+o\s+prazo|concessao\s+de\s+mais\s+\d+\s+dias)\b",
        ),
        frases_fuzzy=(
            "requer dilacao de prazo",
            "prorrogacao do prazo",
            "devolucao de prazo",
            "concessao de prazo adicional",
        ),
        sinais_tipo_titulo=(r"\b(?:dilacao\s+de\s+prazo|prorrogacao\s+de\s+prazo|pedido\s+de\s+prazo)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="suspensao_sobrestamento",
        rotulo="Suspensão / Sobrestamento do Processo",
        regexes=(
            r"\b(?:suspensao\s+(?:do\s+processo|da\s+execucao|do\s+feito)|sobrestamento\s+(?:do\s+processo|do\s+feito|dos\s+autos))\b",
            r"\b(?:recuperacao\s+judicial|falencia|tema\s+\d+\s+d[eo]\s+(?:stf|tst|stj)|repercussao\s+geral|acordo\s+em\s+negociacao)\b",
            r"\b(?:suspender\s+o\s+feito|sobrestar\s+o\s+feito|aguardar\s+o\s+julgamento)\b",
        ),
        frases_fuzzy=(
            "suspensao do processo",
            "sobrestamento do feito",
            "suspensao da execucao recuperacao judicial",
        ),
        sinais_tipo_titulo=(r"\b(?:suspensao|sobrestamento)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="audiencia_adiamento_link_testemunha",
        rotulo="Audiência (Adiamento / Link / Testemunhas)",
        regexes=(
            r"\b(?:adiamento\s+(?:de|da)\s+audiencia|redesignacao\s+(?:de|da)\s+audiencia|remarcacao\s+(?:de|da)\s+audiencia|designacao\s+de\s+audiencia)\b",
            r"\b(?:link\s+(?:de\s+acesso\s+)?(?:da|para)\s+audiencia|audiencia\s+(?:telepresencial|virtual|hibrida|presencial)|conversao\s+da\s+audiencia)\b",
            r"\b(?:rol\s+de\s+testemunhas|intimacao\s+de\s+testemunha|convite\s+de\s+testemunha|carta\s+convite|oitiva\s+de\s+testemunha)\b",
        ),
        frases_fuzzy=(
            "adiamento de audiencia",
            "redesignacao da audiencia",
            "link para audiencia telepresencial",
            "rol de testemunhas e intimacao",
        ),
        sinais_tipo_titulo=(
            r"\b(?:audiencia|rol\s+de\s+testemunhas|intimacao\s+de\s+testemunha|adiamento\s+de\s+audiencia)\b",
        ),
    ),
    DefinicaoNucleo(
        nucleo_id="desistencia_renuncia_extincao",
        rotulo="Desistência / Renúncia / Extinção",
        regexes=(
            r"\b(?:desistencia\s+(?:da\s+acao|do\s+pedido|do\s+recurso|da\s+pericia|da\s+prova)|desistir\s+(?:da\s+acao|do\s+pedido))\b",
            r"\b(?:renuncia\s+(?:ao\s+direito|a\s+pretensao|ao\s+credito)|extincao\s+do\s+processo\s+(?:com|sem)\s+resolucao\s+(?:de|do)\s+merito)\b",
            r"\b(?:art\.?\s*485\s*,?\s*(?:viii|inciso\s+viii)|art\.?\s*487\s*,?\s*iii|requer\s+a\s+extincao\s+do\s+feito)\b",
        ),
        frases_fuzzy=(
            "desistencia da acao",
            "extincao do processo sem resolucao de merito",
            "renuncia ao direito",
            "desistencia do pedido",
        ),
        sinais_tipo_titulo=(r"\b(?:desistencia|pedido\s+de\s+extincao|renuncia\s+ao\s+direito)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="contestacao_defesa",
        rotulo="Contestação / Defesa",
        regexes=(
            r"\b(?:apresenta(?:r)?\s+(?:sua\s+)?(?:contestacao|defesa)|contestacao\s+a\s+reclamacao\s+trabalhista)\b",
            r"\b(?:preliminarmente.{0,80}merito.{0,80}improcedencia|total\s+improcedencia\s+dos\s+pedidos|impugna\s+todos\s+os\s+pedidos\s+da\s+inicial)\b",
            r"\b(?:reconvencao|defesa\s+escrita|art\.?\s*847\s+da\s+clt)\b",
        ),
        frases_fuzzy=(
            "apresenta contestacao a reclamacao",
            "total improcedencia dos pedidos",
            "defesa trabalhista contestacao",
        ),
        sinais_tipo_titulo=(r"\b(?:contestacao|defesa|reconvencao)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="replica_impugnacao_defesa",
        rotulo="Réplica / Impugnação à Defesa e Documentos",
        regexes=(
            r"\b(?:replica\s+a\s+(?:contestacao|defesa)|manifestacao\s+sobre\s+a\s+(?:contestacao|defesa\s+e\s+documentos))\b",
            r"\b(?:impugnacao\s+a\s+(?:contestacao|defesa)|impugna(?:r)?\s+os\s+documentos\s+juntados\s+com\s+a\s+defesa)\b",
            r"\b(?:reitera\s+os\s+termos\s+da\s+inicial|impugnacao\s+aos\s+cartoes\s+de\s+ponto)\b",
        ),
        frases_fuzzy=(
            "replica a contestacao",
            "manifestacao sobre a defesa e documentos",
            "impugnacao a contestacao",
        ),
        sinais_tipo_titulo=(r"\b(?:replica|impugnacao\s+a\s+(?:contestacao|defesa)|manifestacao\s+sobre\s+defesa)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="razoes_finais",
        rotulo="Razões Finais / Memoriais",
        regexes=(
            r"\b(?:razoes\s+finais(?:\s+escritas|\s+remissivas)?|alegacoes\s+finais|memoriais\s+finais)\b",
            r"\b(?:apresenta(?:r)?\s+(?:suas\s+)?razoes\s+finais|art\.?\s*850\s+da\s+clt)\b",
        ),
        frases_fuzzy=(
            "apresenta razoes finais",
            "alegacoes finais escritas",
            "memoriais finais",
        ),
        sinais_tipo_titulo=(r"\b(?:razoes\s+finais|alegacoes\s+finais|memoriais)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="retificacao_polo_ctps_obrigacao_fazer",
        rotulo="Retificação de Polo / CTPS / Obrigação de Fazer",
        regexes=(
            r"\b(?:retificacao\s+(?:do\s+polo|da\s+autuacao|do\s+nome|da\s+razao\s+social|da\s+ctps)|emenda\s+a\s+inicial)\b",
            r"\b(?:anotacao\s+(?:e\s+baixa\s+)?(?:na|da)\s+ctps|baixa\s+na\s+ctps|entrega\s+d[ae]\s+(?:guias\s+trct|cd\s*/?\s*sd|ppp|seguro[\s\-]?desemprego))\b",
            r"\b(?:cumprimento\s+de\s+obrigacao\s+de\s+fazer|astreintes|multa\s+diaria\s+por\s+descumprimento\s+da\s+obrigacao)\b",
        ),
        frases_fuzzy=(
            "retificacao do polo passivo",
            "anotacao e baixa na ctps",
            "cumprimento de obrigacao de fazer",
            "entrega de guias trct e seguro desemprego",
        ),
        sinais_tipo_titulo=(r"\b(?:retificacao|emenda\s+a\s+inicial|obrigacao\s+de\s+fazer|ctps)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="justica_gratuita_custas",
        rotulo="Justiça Gratuita / Custas Processuais",
        regexes=(
            r"\b(?:justica\s+gratuita|gratuidade\s+(?:de|da)\s+justica|assistencia\s+judiciaria\s+gratuita)\b",
            r"\b(?:declaracao\s+de\s+(?:hipossuficiencia|pobreza)|isencao\s+(?:de|do\s+pagamento\s+de)\s+custas|dispensa\s+de\s+preparo)\b",
            r"\b(?:parcelamento\s+(?:das|de)\s+custas|recolhimento\s+de\s+custas\s+processuais|art\.?\s*790\s*,?\s*(?:§|par\.?)?\s*[34])\b",
        ),
        frases_fuzzy=(
            "concessao de justica gratuita",
            "gratuidade de justica",
            "declaracao de hipossuficiencia",
            "isencao de custas processuais",
        ),
        sinais_tipo_titulo=(r"\b(?:justica\s+gratuita|gratuidade|custas\s+processuais|hipossuficiencia)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="arquivamento_provisorio_definitivo",
        rotulo="Arquivamento Provisório ou Definitivo",
        regexes=(
            r"\b(?:arquivamento\s+(?:provisorio|definitivo)\s+d[eo]s?\s+autos|baixa\s+e\s+arquivamento)\b",
            r"\b(?:prescricao\s+intercorrente|art\.?\s*11[\s\-]?a\s+da\s+clt)\b",
            r"\b(?:remessa\s+ao\s+arquivo\s+(?:provisorio|definitivo))\b",
        ),
        frases_fuzzy=(
            "arquivamento provisorio dos autos",
            "arquivamento definitivo dos autos",
            "prescricao intercorrente",
        ),
        sinais_tipo_titulo=(r"\b(?:arquivamento|prescricao\s+intercorrente)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="aditamento_inicial",
        rotulo="Aditamento / Emenda à Inicial",
        regexes=(
            r"\b(?:aditamento\s+(?:a|da)\s+(?:peticao\s+)?inicial|emenda\s+(?:a|da)\s+(?:peticao\s+)?inicial)\b",
            r"\b(?:peticao\s+inicial\s+substitutiva|emendar\s+a\s+inicial|aditar\s+a\s+inicial)\b",
            r"\b(?:retificacao\s+do\s+valor\s+da\s+causa|alteracao\s+do\s+valor\s+da\s+causa|inclusao\s+de\s+pedido)\b",
        ),
        frases_fuzzy=(
            "aditamento a peticao inicial",
            "emenda a peticao inicial",
            "peticao inicial substitutiva",
            "retificacao do valor da causa",
        ),
        sinais_tipo_titulo=(r"\b(?:aditamento|emenda\s+a\s+inicial|inicial\s+substitutiva)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="justificativa_ausencia",
        rotulo="Justificativa de Ausência / Atestado / Reconsideração de Arquivamento",
        regexes=(
            r"\b(?:justificativa\s+de\s+ausencia|justificar\s+(?:a\s+)?(?:sua\s+)?ausencia\s+(?:a|na)\s+audiencia)\b",
            r"\b(?:atestado\s+medico|comprovante\s+de\s+atendimento\s+medico|impossibilidade\s+de\s+comparecimento)\b",
            r"\b(?:reconsideracao\s+d[eo]\s+arquivamento|afastar\s+o\s+arquivamento|revelia\s+e\s+confissao|ausencia\s+justificada)\b",
        ),
        frases_fuzzy=(
            "justificativa de ausencia a audiencia",
            "reconsideracao do arquivamento",
            "atestado medico impossibilidade comparecimento",
        ),
        sinais_tipo_titulo=(r"\b(?:justificativa|atestado\s+medico|reconsideracao)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="pericia_exames_documentos",
        rotulo="Perícia — Solicitação/Juntada de Exames ou Documentos",
        regexes=(
            r"\b(?:solicita(?:r|cao)?\s+(?:de\s+)?(?:exames?|prontuario|ppra|pcmso|ppp|ltcat))\b",
            r"\b(?:apresenta(?:r|cao)?\s+(?:os\s+)?exames?\s+(?:medicos?|complementares)|possa\s+concluir\s+o\s+laudo)\b",
            r"\b(?:junta(?:da)?\s+de\s+(?:exames?|prontuario|ppp|ppra|pcmso|ltcat)\s+(?:para\s+pericia|solicitad[oa]s?\s+pel[oa]\s+perit[oa]))\b",
        ),
        frases_fuzzy=(
            "solicita apresentacao de exames medicos",
            "documentos solicitados pelo perito",
            "juntada de exames complementares",
        ),
        sinais_tipo_titulo=(r"\b(?:exames?\s+medicos?|prontuario|solicitacao\s+do\s+perito)\b",),
        afinidade_perito=1,
    ),
    DefinicaoNucleo(
        nucleo_id="cejusc_conciliacao",
        rotulo="Remessa ao CEJUSC / Audiência de Conciliação",
        regexes=(
            r"\b(?:remessa\s+(?:dos\s+autos\s+)?ao\s+cejusc|encaminhamento\s+ao\s+cejusc|designacao\s+de\s+audiencia\s+(?:de\s+)?conciliacao)\b",
            r"\b(?:interesse\s+na\s+(?:conciliacao|composicao|remessa\s+ao\s+cejusc)|tentativa\s+de\s+conciliacao|pauta\s+do\s+cejusc)\b",
        ),
        frases_fuzzy=(
            "remessa dos autos ao cejusc",
            "interesse na audiencia de conciliacao",
            "encaminhamento ao cejusc",
        ),
        sinais_tipo_titulo=(r"\b(?:cejusc|conciliacao)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="certidao_protesto_credito",
        rotulo="Certidão de Crédito / Protesto Extrajudicial (art. 517 CPC)",
        regexes=(
            r"\b(?:certidao\s+(?:para\s+fins\s+de\s+)?protesto(?:\s+extrajudicial)?|protesto\s+da\s+(?:sentenca|decisao)|art\.?\s*517\s+do\s+cpc)\b",
            r"\b(?:certidao\s+de\s+credito(?:\s+trabalhista|\s+para\s+habilitacao)?|habilitacao\s+de\s+credito\s+(?:na\s+falencia|na\s+recuperacao))\b",
            r"\b(?:inclusao\s+no\s+serasa|serasajud|negativacao\s+d[eo]\s+executad[oa])\b",
        ),
        frases_fuzzy=(
            "certidao para fins de protesto extrajudicial",
            "certidao de credito para habilitacao",
            "inclusao no serasajud",
        ),
        sinais_tipo_titulo=(r"\b(?:protesto|certidao\s+de\s+credito|serasajud)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="penhora_veiculo_imovel",
        rotulo="Penhora de Veículo / Imóvel / Livre Penhora / Avaliação",
        regexes=(
            r"\b(?:penhora\s+(?:e\s+avaliacao\s+)?d[eo]\s+(?:veiculo|automovel|imovel|bem\s+imovel)|mandado\s+de\s+(?:livre\s+)?penhora(?:\s+e\s+avaliacao)?)\b",
            r"\b(?:restricao\s+de\s+circulacao|transferencia\s+e\s+circulacao|remocao\s+d[eo]\s+veiculo|bloqueio\s+renajud)\b",
            r"\b(?:matricula\s+d[eo]\s+imovel|penhora\s+no\s+rosto\s+dos\s+autos|penhora\s+de\s+faturamento|penhora\s+de\s+alugueis)\b",
        ),
        frases_fuzzy=(
            "penhora e avaliacao do veiculo",
            "mandado de livre penhora",
            "penhora de imovel matricula",
            "restricao de circulacao renajud",
        ),
        sinais_tipo_titulo=(r"\b(?:penhora|livre\s+penhora|avaliacao\s+de\s+bem|renajud)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="bloqueio_salario_beneficio",
        rotulo="Penhora de Salário / Proventos / Benefício Previdenciário",
        regexes=(
            r"\b(?:penhora\s+de\s+(?:salario|salarios|proventos|vencimentos|remuneracao|beneficio\s+previdenciario|aposentadoria))\b",
            r"\b(?:oficio\s+(?:a|ao)\s+empregador(?:a)?|desconto\s+em\s+folha\s+de\s+pagamento|percentual\s+(?:dos\s+vencimentos|do\s+salario))\b",
            r"\b(?:consulta\s+prevjud|pesquisa\s+prevjud|vinculo\s+empregaticio\s+ativo|caged\s+e\s+prevjud)\b",
        ),
        frases_fuzzy=(
            "penhora de salario do executado",
            "penhora de percentual dos proventos",
            "oficio a empregadora para desconto",
            "pesquisa prevjud vinculo ativo",
        ),
        sinais_tipo_titulo=(r"\b(?:penhora\s+de\s+salario|prevjud|proventos)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="exclusao_parte_polo",
        rotulo="Exclusão / Retificação de Parte no Polo Passivo",
        regexes=(
            r"\b(?:exclusao\s+d[eao]\s+(?:polo\s+passivo|reclamad[oa]|responsavel\s+subsidiari[oa]|executad[oa]|lides?))\b",
            r"\b(?:retificacao\s+d[ae]\s+(?:autuacao|polo\s+passivo|razao\s+social|cnpj)|alteracao\s+do\s+polo\s+passivo)\b",
        ),
        frases_fuzzy=(
            "exclusao do polo passivo",
            "retificacao da autuacao",
            "exclusao da responsavel subsidiaria",
        ),
        sinais_tipo_titulo=(r"\b(?:exclusao\s+do\s+polo|retificacao\s+da\s+autuacao)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="contrarrazoes_recurso",
        rotulo="Contrarrazões / Contraminuta de Recurso",
        regexes=(
            r"\b(?:contrarrazoes\s+(?:ao\s+recurso\s+ordinario|ao\s+recurso\s+adesivo|ao\s+agravo|recursais)|apresenta(?:r)?\s+contrarrazoes)\b",
            r"\b(?:contraminuta\s+(?:ao\s+agravo\s+de\s+instrumento|ao\s+agravo\s+de\s+peticao)|apresenta(?:r)?\s+contraminuta)\b",
        ),
        frases_fuzzy=(
            "contrarrazoes ao recurso ordinario",
            "contraminuta ao agravo de instrumento",
            "contrarrazoes ao agravo de peticao",
        ),
        sinais_tipo_titulo=(r"\b(?:contrarrazoes|contraminuta)\b",),
    ),
    DefinicaoNucleo(
        nucleo_id="desarquivamento_reabertura",
        rotulo="Desarquivamento / Reabertura da Execução",
        regexes=(
            r"\b(?:desarquivamento\s+d[eo]s?\s+autos|requer\s+o\s+desarquivamento|reabertura\s+da\s+execucao|prosseguimento\s+do\s+feito\s+arquivado)\b",
        ),
        frases_fuzzy=(
            "requer o desarquivamento dos autos",
            "reabertura da execucao arquivada",
        ),
        sinais_tipo_titulo=(r"\b(?:desarquivamento)\b",),
    ),
)

_CATALOGO_POR_ID: Dict[str, DefinicaoNucleo] = {d.nucleo_id: d for d in _CATALOGO_NUCLEOS}


@dataclass(frozen=True)
class _NucleoCompilado:
    definicao: DefinicaoNucleo
    regexes: Tuple[Tuple[str, re.Pattern], ...]
    sinais_tt: Tuple[Tuple[str, re.Pattern], ...]
    frases_prep: Tuple[Tuple[str, Tuple[str, ...], Counter, int], ...]


def _compilar_catalogo() -> Tuple[_NucleoCompilado, ...]:
    compilados: List[_NucleoCompilado] = []
    for d in _CATALOGO_NUCLEOS:
        rxs = tuple((pat, re.compile(pat, re.IGNORECASE)) for pat in d.regexes)
        tts = tuple((pat, re.compile(pat, re.IGNORECASE)) for pat in d.sinais_tipo_titulo)
        frases_prep = []
        for fr in d.frases_fuzzy:
            fr_norm = re.sub(r"[^a-z0-9]+", " ", normalizar_ascii(fr)).strip()
            toks = tuple(fr_norm.split())
            bg = _bigramas_chars(fr_norm)
            frases_prep.append((fr_norm, toks, bg, sum(bg.values())))
        compilados.append(
            _NucleoCompilado(
                definicao=d,
                regexes=rxs,
                sinais_tt=tts,
                frases_prep=tuple(frases_prep),
            )
        )
    return tuple(compilados)


_CATALOGO_COMPILADO: Tuple[_NucleoCompilado, ...] = _compilar_catalogo()


# Stopwords portuguesas + stopwords forenses genéricas para descoberta livre e síntese de regex.
_STOPWORDS_FORENSES: FrozenSet[str] = frozenset(
    {
        # Stopwords comuns do português
        "a",
        "ao",
        "aos",
        "aquela",
        "aquele",
        "aqueles",
        "as",
        "assim",
        "ate",
        "bem",
        "cada",
        "caso",
        "com",
        "como",
        "conforme",
        "contra",
        "da",
        "daquela",
        "daquele",
        "das",
        "de",
        "dela",
        "dele",
        "demais",
        "depois",
        "desde",
        "dessa",
        "desse",
        "desta",
        "deste",
        "deve",
        "devem",
        "diante",
        "do",
        "dos",
        "e",
        "ela",
        "elas",
        "ele",
        "eles",
        "em",
        "entao",
        "entre",
        "era",
        "essa",
        "essas",
        "esse",
        "esses",
        "esta",
        "estao",
        "estas",
        "este",
        "estes",
        "eu",
        "faz",
        "fazer",
        "fim",
        "foi",
        "for",
        "forma",
        "ha",
        "haja",
        "havia",
        "isso",
        "isto",
        "ja",
        "lhe",
        "lhes",
        "logo",
        "mais",
        "mas",
        "me",
        "meio",
        "mesma",
        "mesmo",
        "muito",
        "na",
        "nada",
        "nao",
        "naquela",
        "naquele",
        "nas",
        "nem",
        "nessa",
        "nesse",
        "nesta",
        "neste",
        "no",
        "nos",
        "nossa",
        "nosso",
        "num",
        "numa",
        "o",
        "onde",
        "os",
        "ou",
        "outra",
        "outras",
        "outro",
        "outros",
        "para",
        "pela",
        "pelas",
        "pelo",
        "pelos",
        "pois",
        "por",
        "porque",
        "portanto",
        "possui",
        "pode",
        "podem",
        "qual",
        "quais",
        "quando",
        "quanto",
        "que",
        "quem",
        "se",
        "seja",
        "sejam",
        "sem",
        "sempre",
        "sendo",
        "ser",
        "sera",
        "serao",
        "seu",
        "seus",
        "sido",
        "so",
        "sob",
        "sobre",
        "somente",
        "sua",
        "suas",
        "tal",
        "tais",
        "tambem",
        "tanto",
        "tem",
        "tendo",
        "ter",
        "teve",
        "toda",
        "todas",
        "todo",
        "todos",
        "trata",
        "tudo",
        "um",
        "uma",
        "umas",
        "uns",
        "vez",
        "vezes",
        # Stopwords forenses genéricas
        "acao",
        "advogada",
        "advogado",
        "advogados",
        "ante",
        "art",
        "artigo",
        "assinado",
        "autor",
        "autora",
        "autos",
        "citado",
        "clt",
        "codigo",
        "comarca",
        "cpc",
        "data",
        "deferimento",
        "devidamente",
        "dias",
        "direito",
        "documento",
        "documentos",
        "douto",
        "doutor",
        "doutora",
        "eletronicamente",
        "em",
        "espera",
        "excelencia",
        "excelentissima",
        "excelentissimo",
        "executada",
        "executado",
        "exequente",
        "exma",
        "exmo",
        "exposto",
        "face",
        "feito",
        "fls",
        "folha",
        "folhas",
        "id",
        "ilustre",
        "informar",
        "juiz",
        "juiza",
        "juizo",
        "juntada",
        "justica",
        "lei",
        "manifestacao",
        "manifestar",
        "medida",
        "merito",
        "nesses",
        "nestes",
        "nome",
        "numero",
        "oab",
        "pagina",
        "parte",
        "partes",
        "paulo",
        "pede",
        "pedido",
        "pedidos",
        "peticao",
        "poder",
        "posto",
        "prazo",
        "presenca",
        "presente",
        "presentes",
        "proc",
        "processo",
        "procurador",
        "qualificada",
        "qualificado",
        "reclamacao",
        "reclamada",
        "reclamado",
        "reclamante",
        "regional",
        "requer",
        "requerente",
        "requerer",
        "requerido",
        "requerimento",
        "respeitosamente",
        "reu",
        "sao",
        "segue",
        "senhor",
        "senhora",
        "sr",
        "sra",
        "supra",
        "termo",
        "termos",
        "trabalhista",
        "trabalho",
        "tribunal",
        "trt",
        "valor",
        "vara",
        "vem",
        "vossa",
    }
)


def _extrair_evidencia(texto: str, start: int, end: int, janela: int = 110) -> str:
    ini = max(0, start - janela)
    fim = min(len(texto), end + janela)
    trecho = texto[ini:fim].strip()
    trecho = re.sub(r"\s+", " ", trecho)
    return trecho[:260]


def _preparar_texto_fuzzy(texto_norm: str, max_chars: int = 3500) -> Tuple[str, List[str]]:
    if len(texto_norm) > max_chars:
        metade = max_chars // 2
        amostra = texto_norm[:metade] + " " + texto_norm[-metade:]
    else:
        amostra = texto_norm
    limpo = re.sub(r"[^a-z0-9]+", " ", amostra).strip()
    return (limpo, limpo.split())


# Mapeamento enxuto de vocabulário jurídico para gerar regexes legíveis e tolerantes a acentos.
_MAPA_ACENTOS_JURIDICO: Dict[str, str] = {
    "acao": "a[cç][aã]o",
    "acordao": "ac[oó]rd[aã]o",
    "alvara": "alvar[aá]s?",
    "alvaras": "alvar[aá]s?",
    "anotacao": "anota[cç][aã]o",
    "audiencia": "audi[eê]ncias?",
    "audiencias": "audi[eê]ncias?",
    "avaliacao": "avalia[cç][aã]o",
    "calculo": "c[aá]lculos?",
    "calculos": "c[aá]lculos?",
    "certidao": "certid[aã]o",
    "citacao": "cita[cç][aã]o",
    "clausula": "cl[aá]usulas?",
    "concordancia": "concord[aâ]ncia",
    "conclusao": "conclus[aã]o",
    "contestacao": "contesta[cç][aã]o",
    "contrarrazoes": "contrarraz[oõ]es",
    "credito": "cr[eé]ditos?",
    "creditos": "cr[eé]ditos?",
    "debito": "d[eé]bitos?",
    "debitos": "d[eé]bitos?",
    "decisao": "decis[aã]o",
    "declaracao": "declara[cç][aã]o",
    "deposito": "dep[oó]sitos?",
    "depositos": "dep[oó]sitos?",
    "desconsideracao": "desconsidera[cç][aã]o",
    "designacao": "designa[cç][aã]o",
    "desistencia": "desist[eê]ncia",
    "dilacao": "dila[cç][aã]o",
    "divergencia": "diverg[eê]ncias?",
    "economico": "econ[oô]mico",
    "endereco": "endere[cç]os?",
    "enderecos": "endere[cç]os?",
    "excecao": "exce[cç][aã]o",
    "exclusao": "exclus[aã]o",
    "execucao": "execu[cç][aã]o",
    "expedicao": "expedi[cç][aã]o",
    "extincao": "extin[cç][aã]o",
    "falencia": "fal[eê]ncia",
    "habilitacao": "habilita[cç][aã]o",
    "hipossuficiencia": "hipossufici[eê]ncia",
    "homologacao": "homologa[cç][aã]o",
    "honorario": "honor[aá]rios?",
    "honorarios": "honor[aá]rios?",
    "impugnacao": "impugna[cç][aã]o",
    "inclusao": "inclus[aã]o",
    "indicacao": "indica[cç][aã]o",
    "interposicao": "interposi[cç][aã]o",
    "intimacao": "intima[cç][aã]o",
    "intimacoes": "intima[cç][oõ]es",
    "isencao": "isen[cç][aã]o",
    "juridica": "jur[ií]dica",
    "justica": "justi[cç]a",
    "liberacao": "libera[cç][aã]o",
    "liquidacao": "liquida[cç][aã]o",
    "medico": "m[eé]dic[oa]",
    "notificacao": "notifica[cç][aã]o",
    "obrigacao": "obriga[cç][aã]o",
    "oficio": "of[ií]cios?",
    "oficios": "of[ií]cios?",
    "omissao": "omiss[aã]o",
    "ordinario": "ordin[aá]rio",
    "pericia": "per[ií]cias?",
    "pericias": "per[ií]cias?",
    "peticao": "peti[cç][aã]o",
    "prescricao": "prescri[cç][aã]o",
    "previdenciario": "previdenci[aá]ri[oa]",
    "procuracao": "procura[cç][aã]o",
    "prorrogacao": "prorroga[cç][aã]o",
    "provisorio": "provis[oó]rio",
    "quitacao": "quita[cç][aã]o",
    "razoes": "raz[oõ]es",
    "recuperacao": "recupera[cç][aã]o",
    "redesignacao": "redesigna[cç][aã]o",
    "reiteracao": "reitera[cç][aã]o",
    "renuncia": "ren[uú]ncia",
    "replica": "r[eé]plica",
    "requisicao": "requisi[cç][aã]o",
    "retificacao": "retifica[cç][aã]o",
    "revogacao": "revoga[cç][aã]o",
    "salario": "sal[aá]rios?",
    "sentenca": "senten[cç]a",
    "socio": "s[oó]cios?",
    "socios": "s[oó]cios?",
    "substituicao": "substitui[cç][aã]o",
    "sucessao": "sucess[aã]o",
    "suspensao": "suspens[aã]o",
    "tecnico": "t[eé]cnic[oa]s?",
    "transferencia": "transfer[eê]ncias?",
    "veiculo": "ve[ií]culos?",
    "veiculos": "ve[ií]culos?",
}


def _palavra_para_regex_fuzzy(palavra: str) -> str:
    """Converte token ASCII em fragmento regex legível e tolerante a acentos/flexões."""
    p = palavra.strip().lower()
    if not p:
        return ""
    if p in _MAPA_ACENTOS_JURIDICO:
        return _MAPA_ACENTOS_JURIDICO[p]
    if p.endswith("coes") and len(p) > 5:
        return re.escape(p[:-4]) + r"[cç][oõ]es"
    if p.endswith("cao") and len(p) > 4:
        return re.escape(p[:-3]) + r"[cç][aã]o"
    if p.endswith("soes") and len(p) > 5:
        return re.escape(p[:-4]) + r"s[oõ]es"
    if p.endswith("sao") and len(p) > 4:
        return re.escape(p[:-3]) + r"s[aã]o"
    if p.endswith("arios") and len(p) > 6:
        return re.escape(p[:-5]) + r"[aá]rios?"
    if p.endswith("ario") and len(p) > 5:
        return re.escape(p[:-4]) + r"[aá]rios?"
    if p.endswith("orios") and len(p) > 6:
        return re.escape(p[:-5]) + r"[oó]rios?"
    if p.endswith("orio") and len(p) > 5:
        return re.escape(p[:-4]) + r"[oó]rios?"
    if p.endswith("encias") and len(p) > 7:
        return re.escape(p[:-6]) + r"[eê]ncias?"
    if p.endswith("encia") and len(p) > 6:
        return re.escape(p[:-5]) + r"[eê]ncias?"
    if p.endswith("ancias") and len(p) > 7:
        return re.escape(p[:-6]) + r"[aâ]ncias?"
    if p.endswith("ancia") and len(p) > 6:
        return re.escape(p[:-5]) + r"[aâ]ncias?"
    if p.endswith("s") and len(p) > 5 and not p.endswith(("ss", "is", "us")):
        return re.escape(p[:-1]) + "s?"
    return re.escape(p)


def _termo_para_regex_fuzzy(termo: str) -> str:
    """Converte unigrama ou bigrama em padrão regex fuzzy legível."""
    palavras = [w for w in termo.split() if w]
    if not palavras:
        return ""
    partes = [_palavra_para_regex_fuzzy(w) for w in palavras]
    if len(partes) == 1:
        return partes[0]
    return r"\s+(?:(?:d[eao]s?|a[os]?|em|por|para|com)\s+)?".join(partes)


def _extrair_termos_informativos(texto: str) -> Tuple[List[str], List[str]]:
    """Extrai unigramas (>= 4 chars) e bigramas intra-frase filtrando stopwords forenses."""
    if not texto:
        return ([], [])
    unigramas: List[str] = []
    bigramas: List[str] = []
    # Evita formar bigramas artificiais cruzando quebras de linha ou pontuação forte.
    segmentos = re.split(r"[\n\r.!?;:]+", str(texto))
    for seg in segmentos:
        norm = re.sub(r"[^a-z0-9]+", " ", normalizar_ascii(seg)).strip()
        if not norm:
            continue
        tokens = [
            t
            for t in norm.split()
            if len(t) >= 4 and not t.isdigit() and t not in _STOPWORDS_FORENSES
        ]
        unigramas.extend(tokens)
        for i in range(len(tokens) - 1):
            if tokens[i] != tokens[i + 1]:
                bigramas.append(f"{tokens[i]} {tokens[i + 1]}")
    return (unigramas, bigramas)


def descobrir_nucleo_livre(
    texto_limpo: str,
    secao_req: str = "",
    tipo_peticao: str = "",
    titulo_peticao: str = "",
) -> NucleoTematico:
    """Fallback não-supervisionado: descobre núcleo temático pelos termos mais informativos."""
    contador_bi: Counter = Counter()
    contador_uni: Counter = Counter()

    # Pesos maiores para título/tipo e seção de requerimentos.
    for fonte, peso in (
        (f"{tipo_peticao} {titulo_peticao}", 3),
        (secao_req, 2),
        (texto_limpo[:4000], 1),
    ):
        if not fonte or not fonte.strip():
            continue
        unis, bis = _extrair_termos_informativos(fonte)
        for b in bis:
            contador_bi[b] += peso
        for u in unis:
            contador_uni[u] += peso

    top_bi = [t for t, _ in contador_bi.most_common(4)]
    top_uni = [t for t, _ in contador_uni.most_common(5)]

    termos_escolhidos: List[str] = []
    for t in top_bi:
        if t not in termos_escolhidos:
            termos_escolhidos.append(t)
    for u in top_uni:
        if len(termos_escolhidos) >= 5:
            break
        if not any(u in b.split() for b in termos_escolhidos):
            termos_escolhidos.append(u)

    if not termos_escolhidos:
        slug_base = re.sub(r"[^a-z0-9]+", "_", normalizar_ascii(tipo_peticao or titulo_peticao)).strip("_")
        slug = (slug_base[:36] or "generico")
        return NucleoTematico(
            nucleo_id=f"descoberto_{slug}",
            rotulo=f"Descoberto: {(tipo_peticao or titulo_peticao or 'Petição genérica').strip()[:60]}",
            score=0.25,
            metodo="descoberto",
            origem_match="tipo_titulo" if (tipo_peticao or titulo_peticao) else "corpo",
            termos_casados=[],
            regex_utilizada="",
            trecho_evidencia=(secao_req or texto_limpo)[:240].strip(),
            nucleos_secundarios=[],
        )

    principal = termos_escolhidos[0]
    slug = re.sub(r"[^a-z0-9]+", "_", principal).strip("_")[:40] or "generico"
    rotulo_termos = " / ".join(termos_escolhidos[:2])
    padroes = [_termo_para_regex_fuzzy(t) for t in termos_escolhidos[:4] if t]
    regex_sugerida = r"\b(?:" + "|".join(padroes) + r")\b" if padroes else ""

    fonte_evid = secao_req or texto_limpo or f"{tipo_peticao} {titulo_peticao}"
    evid = fonte_evid[:240].strip()
    if regex_sugerida:
        try:
            m_ev = re.search(regex_sugerida, fonte_evid, re.IGNORECASE)
            if m_ev:
                evid = _extrair_evidencia(fonte_evid, m_ev.start(), m_ev.end())
        except re.error:
            pass

    score_est = min(0.44, 0.30 + 0.03 * len(termos_escolhidos))
    origem = "requerimentos" if secao_req else ("tipo_titulo" if (tipo_peticao or titulo_peticao) else "corpo")

    return NucleoTematico(
        nucleo_id=f"descoberto_{slug}",
        rotulo=f"Descoberto: {rotulo_termos}",
        score=round(score_est, 4),
        metodo="descoberto",
        origem_match=origem,
        termos_casados=termos_escolhidos[:6],
        regex_utilizada=regex_sugerida,
        trecho_evidencia=evid,
        nucleos_secundarios=[],
    )


def _indexar_posicoes_tokens(tokens: Sequence[str]) -> Dict[str, List[int]]:
    idx: Dict[str, List[int]] = {}
    for pos, tok in enumerate(tokens):
        idx.setdefault(tok, []).append(pos)
        if len(tok) >= 5:
            idx.setdefault(f"__p4_{tok[:4]}", []).append(pos)
    return idx


def extrair_nucleo_tematico(
    texto_peticao: str,
    tipo_peticao: str = "",
    titulo_peticao: str = "",
    eh_perito: bool = False,
) -> NucleoTematico:
    """Classifica a peticao no catalogo (Passo 1: regex C-speed; Passo 2: fuzzy ancorado sob demanda)."""
    texto_limpo = limpar_boilerplate_peticao(texto_peticao)
    secao_req = extrair_secao_requerimentos(texto_limpo)

    visao_tt = normalizar_ascii(f"{tipo_peticao} {titulo_peticao}")
    visao_req = normalizar_ascii(secao_req)

    if len(texto_limpo) > 12000:
        corpo_amostra = texto_limpo[:6000] + "\n" + texto_limpo[-6000:]
    else:
        corpo_amostra = texto_limpo
    visao_corpo = normalizar_ascii(corpo_amostra)

    # Passo 1: avaliacao 100% regex sobre todos os nucleos (sub-milissegundo)
    parciais: List[Dict[str, Any]] = []
    melhor_score_regex = 0.0

    for item in _CATALOGO_COMPILADO:
        defn = item.definicao
        origens: List[str] = []
        termos_casados: List[str] = []
        melhor_regex = ""
        evidencia = ""

        hits_tt = 0
        for pat_str, pat in item.sinais_tt:
            m = pat.search(visao_tt)
            if m:
                hits_tt += 1
                if m.group(0) not in termos_casados:
                    termos_casados.append(m.group(0))
                if not melhor_regex:
                    melhor_regex = pat_str
                if not evidencia:
                    evidencia = f"{tipo_peticao} - {titulo_peticao}".strip(" -")
        if hits_tt:
            origens.append("tipo_titulo")

        hits_req = 0
        for pat_str, pat in item.regexes:
            casou_pat = False
            for m in pat.finditer(visao_req):
                if not casou_pat:
                    hits_req += 1
                    casou_pat = True
                termo = m.group(0).strip()
                if termo and termo not in termos_casados:
                    termos_casados.append(termo)
                if not melhor_regex or "tipo_titulo" in origens:
                    melhor_regex = pat_str
                if not evidencia or evidencia == f"{tipo_peticao} - {titulo_peticao}".strip(" -"):
                    evidencia = _extrair_evidencia(visao_req, m.start(), m.end())
                if len(termos_casados) >= 10:
                    break
        if hits_req:
            origens.append("requerimentos")

        hits_corpo = 0
        for pat_str, pat in item.regexes:
            casou_pat = False
            for m in pat.finditer(visao_corpo):
                if not casou_pat:
                    hits_corpo += 1
                    casou_pat = True
                termo = m.group(0).strip()
                if termo and termo not in termos_casados:
                    termos_casados.append(termo)
                if not melhor_regex:
                    melhor_regex = pat_str
                if not evidencia:
                    evidencia = _extrair_evidencia(visao_corpo, m.start(), m.end())
                if len(termos_casados) >= 10:
                    break
        if hits_corpo:
            origens.append("corpo")

        usou_regex = bool(hits_tt or hits_req or hits_corpo)
        score_rx = 0.0
        if hits_req:
            score_rx = max(score_rx, 0.64 + 0.11 * min(3, hits_req - 1))
        if hits_corpo:
            score_rx = max(score_rx, 0.50 + 0.09 * min(3, hits_corpo - 1))
        if hits_tt:
            score_rx = (score_rx + 0.22) if score_rx > 0 else (0.58 + 0.08 * min(2, hits_tt - 1))
        if eh_perito and usou_regex:
            if defn.afinidade_perito > 0 and score_rx >= 0.25:
                score_rx += 0.14
            elif defn.afinidade_perito < 0:
                score_rx -= 0.10
        score_rx = max(0.0, min(1.0, score_rx))
        if score_rx > melhor_score_regex:
            melhor_score_regex = score_rx

        parciais.append(
            {
                "item": item,
                "origens": origens,
                "termos_casados": termos_casados,
                "melhor_regex": melhor_regex,
                "evidencia": evidencia,
                "hits_tt": hits_tt,
                "hits_req": hits_req,
                "hits_corpo": hits_corpo,
                "usou_regex": usou_regex,
                "score_rx": score_rx,
            }
        )

    # Passo 2: fuzzy ancorado somente quando regex nao atingiu confianca alta (< 0.72)
    precisa_fuzzy = melhor_score_regex < 0.72
    req_fuzzy_str = ""
    req_fuzzy_toks: List[str] = []
    req_pos_idx: Dict[str, List[int]] = {}
    corpo_fuzzy_str = ""
    corpo_fuzzy_toks: List[str] = []
    corpo_pos_idx: Dict[str, List[int]] = {}

    if precisa_fuzzy:
        req_fuzzy_str, req_fuzzy_toks = _preparar_texto_fuzzy(visao_req, max_chars=2500)
        req_pos_idx = _indexar_posicoes_tokens(req_fuzzy_toks)
        corpo_fuzzy_str, corpo_fuzzy_toks = _preparar_texto_fuzzy(visao_corpo, max_chars=3000)
        if corpo_fuzzy_str != req_fuzzy_str:
            corpo_pos_idx = _indexar_posicoes_tokens(corpo_fuzzy_toks)

    resultados: List[Tuple[float, NucleoTematico]] = []
    for p in parciais:
        item = p["item"]
        defn = item.definicao
        usou_regex = p["usou_regex"]
        origens = p["origens"]
        termos_casados = p["termos_casados"]
        melhor_regex = p["melhor_regex"]
        evidencia = p["evidencia"]
        hits_tt = p["hits_tt"]
        hits_req = p["hits_req"]
        hits_corpo = p["hits_corpo"]

        melhor_fuzzy = 0.0
        trecho_fuzzy = ""
        origem_fuzzy = ""

        if precisa_fuzzy and hits_req < 2 and item.frases_prep:
            for fr_norm, fr_toks, fr_bg, fr_total in item.frases_prep:
                if req_fuzzy_str:
                    sc_f, tr_f = _fuzzy_match_frase_pretokenizado(
                        fr_norm, fr_toks, fr_bg, fr_total, req_fuzzy_str, req_fuzzy_toks,
                        limiar=0.80, texto_token_pos=req_pos_idx,
                    )
                    if sc_f > melhor_fuzzy:
                        melhor_fuzzy = sc_f
                        trecho_fuzzy = tr_f
                        origem_fuzzy = "requerimentos"
                        if melhor_fuzzy >= 0.96:
                            break
            if melhor_fuzzy < 0.85 and corpo_fuzzy_str and corpo_fuzzy_str != req_fuzzy_str:
                for fr_norm, fr_toks, fr_bg, fr_total in item.frases_prep:
                    sc_f, tr_f = _fuzzy_match_frase_pretokenizado(
                        fr_norm, fr_toks, fr_bg, fr_total, corpo_fuzzy_str, corpo_fuzzy_toks,
                        limiar=0.82, texto_token_pos=corpo_pos_idx,
                    )
                    if sc_f > melhor_fuzzy:
                        melhor_fuzzy = sc_f
                        trecho_fuzzy = tr_f
                        origem_fuzzy = "corpo"
                        if melhor_fuzzy >= 0.96:
                            break

        usou_fuzzy = melhor_fuzzy >= 0.80
        if usou_fuzzy:
            if trecho_fuzzy and trecho_fuzzy not in termos_casados:
                termos_casados.append(trecho_fuzzy)
            if origem_fuzzy and origem_fuzzy not in origens:
                origens.append(origem_fuzzy)
            if not evidencia:
                evidencia = trecho_fuzzy

        if not usou_regex and not usou_fuzzy:
            continue

        score = 0.0
        if hits_req:
            score = max(score, 0.64 + 0.11 * min(3, hits_req - 1))
        if hits_corpo:
            score = max(score, 0.50 + 0.09 * min(3, hits_corpo - 1))
        if hits_tt:
            if score > 0:
                score += 0.22
            else:
                score = 0.58 + 0.08 * min(2, hits_tt - 1)
        if usou_fuzzy:
            peso_fuzzy = 0.60 if origem_fuzzy == "requerimentos" else 0.48
            if usou_regex:
                score += 0.08 * melhor_fuzzy
            else:
                score = max(score, peso_fuzzy * melhor_fuzzy)

        if eh_perito:
            if defn.afinidade_perito > 0 and score >= 0.25:
                score += 0.14
            elif defn.afinidade_perito < 0:
                score -= 0.10

        score = max(0.0, min(1.0, score))

        if usou_regex and usou_fuzzy:
            metodo = "hibrido"
        elif usou_regex:
            metodo = "regex"
        else:
            metodo = "fuzzy"

        if len(origens) > 1:
            origem_match = "combinado"
        elif origens:
            origem_match = origens[0]
        else:
            origem_match = "corpo"

        nucleo = NucleoTematico(
            nucleo_id=defn.nucleo_id,
            rotulo=defn.rotulo,
            score=round(score, 4),
            metodo=metodo,
            origem_match=origem_match,
            termos_casados=termos_casados[:10],
            regex_utilizada=melhor_regex or (defn.regexes[0] if defn.regexes else ""),
            trecho_evidencia=evidencia[:260],
            nucleos_secundarios=[],
        )
        resultados.append((score, nucleo))

    resultados.sort(key=lambda x: x[0], reverse=True)

    secundarios = [
        {
            "nucleo_id": nuc.nucleo_id,
            "rotulo": nuc.rotulo,
            "score": nuc.score,
        }
        for sc, nuc in resultados[1:3]
        if sc >= 0.35
    ]

    if not resultados or resultados[0][0] < 0.45:
        descoberto = descobrir_nucleo_livre(
            texto_limpo=texto_limpo,
            secao_req=secao_req,
            tipo_peticao=tipo_peticao,
            titulo_peticao=titulo_peticao,
        )
        descoberto.nucleos_secundarios = [
            {
                "nucleo_id": nuc.nucleo_id,
                "rotulo": nuc.rotulo,
                "score": nuc.score,
            }
            for sc, nuc in resultados[:2]
            if sc >= 0.35
        ]
        return descoberto

    melhor = resultados[0][1]
    melhor.nucleos_secundarios = secundarios
    return melhor


# ---------------------------------------------------------------------------
# 5. Síntese de regex fuzzy para clusters (Modelo X, Núcleo Y)
# ---------------------------------------------------------------------------

def _texto_completo_peticao_para_cluster(pet: PeticaoAnterior) -> str:
    partes: List[str] = []
    if pet.tipo:
        partes.append(pet.tipo)
    if pet.titulo:
        partes.append(pet.titulo)
    if pet.secao_requerimentos:
        partes.append(pet.secao_requerimentos)
    corpo = pet.texto_limpo or limpar_boilerplate_peticao(pet.texto_bruto)
    if corpo:
        partes.append(corpo)
    return "\n".join(partes).strip()


def _calcular_recall_regex(
    regex_str: str,
    textos_originais: Sequence[str],
    textos_ascii: Sequence[str],
) -> float:
    if not regex_str or not textos_originais:
        return 0.0
    try:
        comp = re.compile(regex_str, re.IGNORECASE)
    except re.error:
        return 0.0

    acertos = 0
    for orig, asc in zip(textos_originais, textos_ascii):
        if comp.search(orig) or comp.search(asc):
            acertos += 1
    return acertos / float(len(textos_originais))


def sintetizar_regex_cluster(
    peticoes: List[PeticaoAnterior],
    nucleo_id: str = "",
    regex_base: str = "",
) -> Tuple[str, List[str], float]:
    """Sintetiza regex fuzzy prática para um cluster de petições e mede seu recall."""
    if not peticoes:
        return (regex_base or "", [], 0.0)

    textos_orig = [_texto_completo_peticao_para_cluster(p) for p in peticoes]
    textos_ascii = [normalizar_ascii(t) for t in textos_orig]
    total_docs = len(peticoes)

    df_bi: Counter = Counter()
    df_uni: Counter = Counter()
    tf_total: Counter = Counter()

    for texto in textos_orig:
        unis, bis = _extrair_termos_informativos(texto)
        for b in set(bis):
            df_bi[b] += 1
        for u in set(unis):
            df_uni[u] += 1
        tf_total.update(bis)
        tf_total.update(unis)

    # Prioriza bigramas e unigramas presentes em >= 50% das petições do cluster.
    limiar_df = max(1, (total_docs + 1) // 2)

    bigramas_fortes = [
        (t, freq)
        for t, freq in sorted(df_bi.items(), key=lambda x: (x[1], tf_total[x[0]]), reverse=True)
        if freq >= limiar_df
    ]
    unigramas_fortes = [
        (t, freq)
        for t, freq in sorted(df_uni.items(), key=lambda x: (x[1], tf_total[x[0]]), reverse=True)
        if freq >= limiar_df
    ]

    # Combina bigramas e unigramas priorizando maior cobertura documental (df);
    # em empate de df, prefere bigramas mais específicos e evita unigrama redundante
    # já coberto por bigrama de mesma ou maior cobertura.
    combinados = [
        (t, freq, 1, tf_total[t]) for t, freq in bigramas_fortes[:12]
    ] + [
        (t, freq, 0, tf_total[t]) for t, freq in unigramas_fortes[:12]
    ]
    combinados.sort(key=lambda x: (x[1], x[2], x[3]), reverse=True)

    top_termos: List[str] = []
    df_por_termo: Dict[str, int] = {}
    for termo, freq, eh_bi, _tf in combinados:
        if len(top_termos) >= 10:
            break
        if termo in df_por_termo:
            continue
        if not eh_bi:
            # Só omite unigrama se já houver bigrama escolhido com df >= df do unigrama contendo-o.
            if any(
                termo in b.split() and df_por_termo.get(b, 0) >= freq
                for b in top_termos
                if " " in b
            ):
                continue
        top_termos.append(termo)
        df_por_termo[termo] = freq

    # Se nenhum termo atingiu 50% (cluster heterogêneo), usa os mais frequentes disponíveis.
    if not top_termos:
        for b, _ in df_bi.most_common(4):
            top_termos.append(b)
        for u, _ in df_uni.most_common(6):
            if u not in top_termos:
                top_termos.append(u)
        top_termos = top_termos[:10]

    # Resolve regex_base a partir do catálogo se não foi fornecida explicitamente.
    base_efetiva = regex_base.strip()
    if not base_efetiva and nucleo_id in _CATALOGO_POR_ID:
        defn = _CATALOGO_POR_ID[nucleo_id]
        if defn.regexes:
            # Escolhe a regex do catálogo com melhor recall sobre o cluster (ou une as que casam).
            melhores_rxs = [
                (rx, _calcular_recall_regex(rx, textos_orig, textos_ascii))
                for rx in defn.regexes
            ]
            melhores_rxs.sort(key=lambda x: x[1], reverse=True)
            ativas = [rx for rx, rec in melhores_rxs if rec > 0]
            if len(ativas) == 1:
                base_efetiva = ativas[0]
            elif len(ativas) > 1:
                base_efetiva = "(?:" + "|".join(ativas[:2]) + ")"
            else:
                base_efetiva = defn.regexes[0]

    # Constrói regex dos termos discriminativos do cluster.
    candidatos_termos = [t for t in top_termos[:5] if t]
    padroes_termos = [_termo_para_regex_fuzzy(t) for t in candidatos_termos]
    padroes_termos = [p for p in padroes_termos if p]
    regex_termos = r"\b(?:" + "|".join(padroes_termos) + r")\b" if padroes_termos else ""

    if base_efetiva:
        recall_base = _calcular_recall_regex(base_efetiva, textos_orig, textos_ascii)
        if recall_base >= 0.90 or not regex_termos:
            regex_final = base_efetiva
            recall_final = recall_base
        else:
            combinada = f"(?:{base_efetiva})|(?:{regex_termos})"
            recall_comb = _calcular_recall_regex(combinada, textos_orig, textos_ascii)
            if recall_comb > recall_base:
                regex_final = combinada
                recall_final = recall_comb
            else:
                regex_final = base_efetiva
                recall_final = recall_base
    else:
        regex_final = regex_termos
        recall_final = _calcular_recall_regex(regex_final, textos_orig, textos_ascii)

    # Garante compilabilidade da regex retornada.
    if regex_final:
        try:
            re.compile(regex_final, re.IGNORECASE)
        except re.error:
            regex_final = regex_termos
            recall_final = _calcular_recall_regex(regex_final, textos_orig, textos_ascii)

    return (regex_final, top_termos, round(recall_final, 4))
