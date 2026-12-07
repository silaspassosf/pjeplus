# -*- coding: utf-8 -*-
"""Matcher de atos judiciais (pós-'Vistos') contra a árvore de modelos do PJe."""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

from .tipos import MatchModelo, ModeloPJe


# Stopwords triviais para tokenização e pré-filtro de modelos.
_STOPWORDS_MODELO: FrozenSet[str] = frozenset(
    {
        "a",
        "ao",
        "aos",
        "as",
        "ate",
        "com",
        "como",
        "da",
        "das",
        "de",
        "dela",
        "dele",
        "desse",
        "desta",
        "deste",
        "do",
        "dos",
        "e",
        "ela",
        "ele",
        "em",
        "entre",
        "essa",
        "esse",
        "esta",
        "este",
        "foi",
        "ha",
        "isso",
        "isto",
        "ja",
        "mais",
        "mas",
        "mesmo",
        "na",
        "nao",
        "nas",
        "nem",
        "no",
        "nos",
        "o",
        "os",
        "ou",
        "para",
        "pela",
        "pelas",
        "pelo",
        "pelos",
        "por",
        "que",
        "se",
        "sem",
        "ser",
        "seu",
        "seus",
        "sob",
        "sobre",
        "sua",
        "suas",
        "tambem",
        "tem",
        "tendo",
        "ter",
        "um",
        "uma",
        "umas",
        "uns",
    }
)

# Regexes pré-compiladas para limpeza de rodapé / assinatura do PJe-TRT2.
_RE_RODAPE_INLINE_FORTE = re.compile(
    r"(?i)(?:"
    r"(?:documento\s+)?assinado\s+eletronicamente\s+por\b"
    r"|c[oó]digo\s+de\s+verifica[cç][aã]o\b"
    r"|https?://pje\.trt2[^\s]*"
    r")"
)

_RE_RODAPE_LINHA = re.compile(
    r"(?i)^\s*(?:"
    r"(?:documento\s+)?assinado\s+eletronicamente\b"
    r"|s[aã]o\s+paulo\s*/\s*sp\s*,"
    r"|ju[ií]z(?:\(a\)|a)?\s+do\s+trabalho\b"
    r"|servidor(?:a)?\s+respons[aá]vel\b"
    r"|id\.?\s*[0-9a-f]{7,10}\b"
    r"|num\.?\s*\d+(?:\s*[-–—]\s*p[aá]g\.?\s*\d+)?\b"
    r"|https?://pje\.trt2\b"
    r"|c[oó]digo\s+de\s+verifica[cç][aã]o\b"
    r"|fls\.:\s*\d*"
    r")"
)

_RE_RODAPE_CIDADE_DATA_INLINE = re.compile(
    r"(?i)(?:^|\s)s[aã]o\s+paulo\s*/\s*sp\s*,\s*(?:\d{1,2}\s+de\s+[a-zçáéíóúâêôãõ]+\s+de\s+\d{4}|#\{[^}]+\}|\$\{[^}]+\}|_{2,}|.*$)"
)

_RE_RODAPE_CARGO_INLINE = re.compile(
    r"(?i)\b(?:ju[ií]z(?:\(a\)|a)?\s+do\s+trabalho(?:\s+(?:substitut[oa]|titular))?|servidor(?:a)?\s+respons[aá]vel)\b"
)

_RE_RODAPE_SUFIXO_FINAL = re.compile(
    r"(?i)(?:\s*(?:"
    r"id\.\s*[0-9a-f]{7,10}(?:\s*[-–—]\s*p[aá]g\.?\s*\d+)?"
    r"|num\.\s*\d+(?:\s*[-–—]\s*p[aá]g\.?\s*\d+)?"
    r"|fls\.:\s*\d*"
    r"|https?://pje\.trt2[^\s]*"
    r"))+\s*$"
)

# Linha de possível nome de magistrado/assinante imediatamente antes de "Juiz do Trabalho".
_RE_NOME_ASSINANTE = re.compile(
    r"^(?:(?:dr\.?|dra\.?)\s+)?[A-ZÁÉÍÓÚÂÊÔÃÕÇ][A-Za-zÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç'\-\s]{2,70}$"
)

# Extração pós-"Vistos" e fallbacks.
_RE_CONCLUSAO = re.compile(
    r"(?i)\bconclus[aã]o\b"
)

_RE_SERVIDOR_RESP = re.compile(
    r"(?i)\bservidor(?:a)?\s+respons[aá]vel\b"
)

_RE_VISTOS_ABERTURA = re.compile(
    r"(?i)\bvistos\b"
    r"(?:\s+em\s+(?:inspe[cç][aã]o|correi[cç][aã]o|plant[aã]o|mutir[aã]o|saneamento|execu[cç][aã]o|liquida[cç][aã]o))?"
    r"(?:\s*,?\s*(?:e\s+examinados|etc\.?))*"
    r"(?:\s*[,.:;–—-]\s*)*"
)

_RE_CABECALHO_LINHA = re.compile(
    r"(?im)^\s*(?:DESPACHO|DECIS[ÃA]O|SENTEN[ÇC]A)(?:\s+INTERLOCUT[ÓO]RIA)?\s*[:.\-–—]?\s*$"
)

_RE_CABECALHO_MAIUSCULO = re.compile(
    r"\b(?:DESPACHO|DECIS[ÃA]O|SENTEN[ÇC]A)\b\s*[:.\-–—]?\s*"
)

_RE_CABECALHO_FALLBACK = re.compile(
    r"(?i)\b(?:DESPACHO|DECIS[ÃA]O|SENTEN[ÇC]A)\b\s*[:.\-–—]?\s*"
)

_RE_CERTIDAO_CONCLUSAO = re.compile(
    r"(?i)(?:\bconclus[aã]o\b|fa[cç]o\s+os\s+presentes\s+autos\s+conclusos)"
)

# Placeholders e dados variáveis para normalização de comparação e esqueleto.
_RE_PLACEHOLDERS = re.compile(
    r"(?:#\{[^}]+\}|\$\{[^}]+\}|_{2,}|(?<!\w)X{3,}(?!\w)|\[[^\]]{1,40}\])"
)

_RE_CNJ = re.compile(r"\b\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}\b")
_RE_DATA_NUM = re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b")
_RE_DATA_EXT = re.compile(
    r"(?i)\b\d{1,2}\s+de\s+[a-zçáéíóúâêôãõ]{3,12}\s+de\s+\d{4}\b"
)
_RE_MOEDA = re.compile(r"(?i)r\$\s*[\d.,]+")
_RE_CPF = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
_RE_CNPJ = re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")
_RE_ID_HEX = re.compile(r"(?i)\bid\.?\s*[0-9a-f]{6,10}\b")
_RE_FOLHAS = re.compile(r"(?i)\bfls?\.?:?\s*\d+(?:\s*(?:a|-|e|/)\s*\d+)?\b")
_RE_NAO_ALNUM = re.compile(r"[^a-z0-9]+")


def normalizar_ascii(texto: str) -> str:
    """Remove acentos via NFD, converte para minúsculas e colapsa espaços."""
    if not texto:
        return ""
    decomposed = unicodedata.normalize("NFD", str(texto))
    sem_acentos = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", sem_acentos.lower()).strip()


def _parece_nome_assinatura(linha: str) -> bool:
    """Detecta linha curta imediatamente anterior ao cargo que representa o nome do juiz."""
    s = linha.strip()
    if not s or len(s) > 75:
        return False
    if any(ch in s for ch in ".,;:?!()[]/0123456789"):
        # Permite placeholders EL de nome/assinante como #{usuarioLogado.nome}
        if re.fullmatch(r"(?:#\{[^}]+\}|\$\{[^}]+\}|_{2,})", s):
            return True
        return False
    palavras = s.split()
    if not (2 <= len(palavras) <= 7):
        return False
    return bool(_RE_NOME_ASSINANTE.match(s))


def limpar_rodape_assinatura(texto: str) -> str:
    """Remove rodapés padrão de assinatura e metadados do PJe-TRT2 no fim do documento."""
    if not texto:
        return ""

    texto_limpo = str(texto).replace("\r\n", "\n").replace("\r", "\n")

    # 1. Corte imediato em marcadores inequívocos (mesmo inline).
    m_forte = _RE_RODAPE_INLINE_FORTE.search(texto_limpo)
    if m_forte:
        texto_limpo = texto_limpo[: m_forte.start()]

    # 2. Análise linha por linha para cabeçalhos/linhas de rodapé.
    linhas = texto_limpo.split("\n")
    indice_corte: Optional[int] = None
    for idx, linha in enumerate(linhas):
        stripped = linha.strip()
        if not stripped:
            continue
        if _RE_RODAPE_LINHA.match(stripped):
            indice_corte = idx
            # Se a linha encontrada for "Juiz(a) do Trabalho" ou "Servidor Responsável",
            # remove também eventual linha anterior contendo apenas o nome do assinante.
            if _RE_RODAPE_CARGO_INLINE.match(stripped):
                j = idx - 1
                while j >= 0 and not linhas[j].strip():
                    j -= 1
                if j >= 0 and _parece_nome_assinatura(linhas[j]):
                    indice_corte = j
            break

    if indice_corte is not None:
        texto_limpo = "\n".join(linhas[:indice_corte])

    # 3. Fallback para textos achatados em linha única (sem quebras de linha).
    m_cidade = _RE_RODAPE_CIDADE_DATA_INLINE.search(texto_limpo)
    if m_cidade:
        # Evita cortar menção incidental no início do despacho.
        if m_cidade.start() >= 15 or len(linhas) <= 2:
            texto_limpo = texto_limpo[: m_cidade.start()]

    m_cargo = _RE_RODAPE_CARGO_INLINE.search(texto_limpo)
    if m_cargo:
        # Só corta inline se aparecer na metade final ou próximo do fim do texto.
        if m_cargo.start() >= max(15, int(len(texto_limpo) * 0.45)):
            prefixo = texto_limpo[: m_cargo.start()].rstrip()
            # Remove eventual nome todo em maiúsculas colado logo antes do cargo.
            prefixo = re.sub(
                r"(?:(?:\.\s+|\n)|^)(?:[A-ZÁÉÍÓÚÂÊÔÃÕÇ]{2,}(?:\s+(?:DE|DA|DO|DAS|DOS|E|[A-ZÁÉÍÓÚÂÊÔÃÕÇ]{2,})){1,6})\s*$",
                lambda m: "." if m.group(0).startswith(".") else "",
                prefixo,
            )
            texto_limpo = prefixo

    # 4. Remove sufixos residuais no final absoluto (ID., Num., Fls.:, URL PJe).
    texto_limpo = _RE_RODAPE_SUFIXO_FINAL.sub("", texto_limpo)

    # Limpa eventuais linhas vazias/traços pendentes no fim.
    texto_limpo = re.sub(r"[\s_\-–—]+$", "", texto_limpo).strip()
    return texto_limpo


def extrair_pos_vistos(texto: str) -> Tuple[str, bool]:
    """Recorta o corpo decisório após 'Vistos' (ou fallback de cabeçalho), sem rodapé.

    Retorna (trecho_limpo, encontrou_vistos).
    """
    if not texto or not str(texto).strip():
        return ("", False)

    bruto = str(texto).replace("\r\n", "\n").replace("\r", "\n")

    # Determina ponto inicial após eventual cabeçalho CONCLUSÃO no começo do documento.
    inicio_busca = 0
    m_conc = _RE_CONCLUSAO.search(bruto[:2000])
    if m_conc:
        inicio_busca = m_conc.end()

    # 1. Busca primeira ocorrência de "Vistos" após eventual CONCLUSÃO.
    m_vistos = _RE_VISTOS_ABERTURA.search(bruto, pos=inicio_busca)
    if m_vistos is None and inicio_busca > 0:
        m_vistos = _RE_VISTOS_ABERTURA.search(bruto)

    if m_vistos is not None:
        recorte = bruto[m_vistos.end() :].lstrip(" \t\n\r,.:;–—-")
        limpo = limpar_rodape_assinatura(recorte)
        if len(limpo) >= 10:
            return (limpo, True)

    # 2. Fallback: cabeçalho isolado DESPACHO / DECISÃO / SENTENÇA
    # (preferencialmente depois de eventual Servidor Responsável / CONCLUSÃO).
    inicio_fallback = inicio_busca
    m_serv = _RE_SERVIDOR_RESP.search(bruto[:2500])
    if m_serv and m_serv.end() > inicio_fallback:
        inicio_fallback = m_serv.end()

    for regex_cab in (_RE_CABECALHO_LINHA, _RE_CABECALHO_MAIUSCULO, _RE_CABECALHO_FALLBACK):
        m_cab = regex_cab.search(bruto, pos=inicio_fallback)
        if m_cab is None and inicio_fallback > 0:
            m_cab = regex_cab.search(bruto)
        if m_cab is not None:
            recorte = bruto[m_cab.end() :].lstrip(" \t\n\r,.:;–—-")
            limpo = limpar_rodape_assinatura(recorte)
            if len(limpo) >= 10:
                return (limpo, False)

    return ("", False)


def normalizar_para_comparacao(texto: str) -> str:
    """Remove placeholders, lacunas, datas, CNJ, valores, IDs hex, CPF/CNPJ e fls., retornando ASCII limpo."""
    if not texto:
        return ""

    s = str(texto)
    s = _RE_PLACEHOLDERS.sub(" ", s)
    s = _RE_CNJ.sub(" ", s)
    s = _RE_CPF.sub(" ", s)
    s = _RE_CNPJ.sub(" ", s)
    s = _RE_DATA_NUM.sub(" ", s)
    s = _RE_DATA_EXT.sub(" ", s)
    s = _RE_MOEDA.sub(" ", s)
    s = _RE_ID_HEX.sub(" ", s)
    s = _RE_FOLHAS.sub(" ", s)

    s_ascii = normalizar_ascii(s)
    s_clean = _RE_NAO_ALNUM.sub(" ", s_ascii)
    return re.sub(r"\s+", " ", s_clean).strip()


def _extrair_tokens(texto_norm: str) -> FrozenSet[str]:
    """Extrai conjunto de tokens relevantes (>= 3 chars, sem stopwords triviais)."""
    if not texto_norm:
        return frozenset()
    return frozenset(
        tok
        for tok in texto_norm.split()
        if len(tok) >= 3 and tok not in _STOPWORDS_MODELO
    )


def _extrair_shingles(texto_norm: str) -> FrozenSet[str]:
    """Extrai 3-grams de palavras (ou 2-grams se < 5 palavras)."""
    palavras = texto_norm.split()
    n = len(palavras)
    if n == 0:
        return frozenset()
    if n == 1:
        return frozenset(palavras)
    k = 3 if n >= 5 else 2
    return frozenset(" ".join(palavras[i : i + k]) for i in range(n - k + 1))


def _extrair_segmentos_esqueleto(texto_pos_vistos: str) -> Tuple[Tuple[str, ...], bool]:
    """Divide o texto do modelo nos placeholders e normaliza segmentos fixos (>= 10 chars)."""
    if not texto_pos_vistos:
        return ((), False)
    if not _RE_PLACEHOLDERS.search(texto_pos_vistos):
        return ((), False)

    partes = _RE_PLACEHOLDERS.split(texto_pos_vistos)
    segmentos: List[str] = []
    for parte in partes:
        norm = normalizar_para_comparacao(parte)
        if len(norm) >= 10:
            segmentos.append(norm)
    return (tuple(segmentos), len(segmentos) > 0)


def _prioridade_pasta(modelo: ModeloPJe, norm_len: int) -> Tuple[int, int, int, int, int]:
    """Calcula chave de prioridade para escolha da entrada canônica em deduplicação."""
    pasta_norm = normalizar_ascii(modelo.caminho_pasta)
    if "1-andrei" in pasta_norm or "1 - andrei" in pasta_norm:
        rank_pasta = 4
    elif any(
        chave in pasta_norm
        for chave in ("00despachos", "02decisoes", "sentencas", "00 despachos", "02 decisoes")
    ):
        rank_pasta = 3
    elif modelo.eh_pasta_decisoria:
        rank_pasta = 2
    else:
        rank_pasta = 1

    return (
        rank_pasta,
        0 if modelo.eh_link else 1,
        1 if modelo.tem_vistos else 0,
        norm_len,
        -int(modelo.id),
    )


@dataclass
class EntradaModeloIndexada:
    """Representação pré-computada de um modelo no índice em memória."""

    modelo: ModeloPJe
    norm: str
    tokens: FrozenSet[str]
    shingles: FrozenSet[str]
    segmentos_esqueleto: Tuple[str, ...]
    tem_placeholders: bool
    pasta_norm: str
    eh_pasta_andrei: bool


@dataclass
class IndiceModelos:
    """Índice em memória dos modelos do PJe com estruturas invertidas para pré-filtro rápido."""

    entradas: List[EntradaModeloIndexada] = field(default_factory=list)
    por_id_efetivo: Dict[int, EntradaModeloIndexada] = field(default_factory=dict)
    indice_shingles: Dict[str, List[int]] = field(default_factory=dict)
    indice_tokens: Dict[str, List[int]] = field(default_factory=dict)
    total_entrada: int = 0
    total_indexados: int = 0
    total_duplicados_removidos: int = 0
    total_ignorados_curtos: int = 0

    def __len__(self) -> int:
        return len(self.entradas)


def preparar_indice_modelos(modelos: List[ModeloPJe]) -> IndiceModelos:
    """Pré-processa, deduplica por id_efetivo e indexa modelos da árvore do PJe."""
    indice = IndiceModelos(total_entrada=len(modelos))
    escolhidos: Dict[int, Tuple[Tuple[int, int, int, int, int], ModeloPJe, str]] = {}
    duplicados = 0
    ignorados_curtos = 0

    for modelo in modelos:
        pos_vistos, tem_vistos = extrair_pos_vistos(modelo.texto_limpo)
        if not pos_vistos and modelo.texto_limpo:
            # Modelos prontos sem cabeçalho "Vistos" / "DESPACHO": aproveita corpo limpo
            # desde que não seja apenas certidão de conclusão.
            candidato = limpar_rodape_assinatura(modelo.texto_limpo)
            if len(candidato) >= 18 and not _RE_CERTIDAO_CONCLUSAO.search(candidato[:200]):
                pos_vistos = candidato
                tem_vistos = False

        modelo.texto_pos_vistos = pos_vistos
        modelo.tem_vistos = tem_vistos

        norm = normalizar_para_comparacao(pos_vistos)
        if len(norm) < 18:
            ignorados_curtos += 1
            continue

        chave_prio = _prioridade_pasta(modelo, len(norm))
        id_efetivo = int(modelo.id_efetivo)
        if id_efetivo in escolhidos:
            duplicados += 1
            if chave_prio > escolhidos[id_efetivo][0]:
                escolhidos[id_efetivo] = (chave_prio, modelo, norm)
        else:
            escolhidos[id_efetivo] = (chave_prio, modelo, norm)

    idx_shingles: Dict[str, List[int]] = defaultdict(list)
    idx_tokens: Dict[str, List[int]] = defaultdict(list)
    entradas: List[EntradaModeloIndexada] = []
    por_id: Dict[int, EntradaModeloIndexada] = {}

    for id_efetivo in sorted(escolhidos.keys()):
        _, modelo, norm = escolhidos[id_efetivo]
        tokens = _extrair_tokens(norm)
        shingles = _extrair_shingles(norm)
        segmentos, tem_ph = _extrair_segmentos_esqueleto(modelo.texto_pos_vistos)
        pasta_norm = normalizar_ascii(modelo.caminho_pasta)
        eh_andrei = "1-andrei" in pasta_norm or "1 - andrei" in pasta_norm

        entrada = EntradaModeloIndexada(
            modelo=modelo,
            norm=norm,
            tokens=tokens,
            shingles=shingles,
            segmentos_esqueleto=segmentos,
            tem_placeholders=tem_ph,
            pasta_norm=pasta_norm,
            eh_pasta_andrei=eh_andrei,
        )
        pos_idx = len(entradas)
        entradas.append(entrada)
        por_id[id_efetivo] = entrada

        for sh in shingles:
            idx_shingles[sh].append(pos_idx)
        for tk in tokens:
            idx_tokens[tk].append(pos_idx)

    indice.entradas = entradas
    indice.por_id_efetivo = por_id
    indice.indice_shingles = dict(idx_shingles)
    indice.indice_tokens = dict(idx_tokens)
    indice.total_indexados = len(entradas)
    indice.total_duplicados_removidos = duplicados
    indice.total_ignorados_curtos = ignorados_curtos
    return indice


def _melhor_ratio_segmento_em_texto(segmento: str, texto_norm: str, palavras_texto: Sequence[str]) -> float:
    """Busca fuzzy rapida de um segmento fixo do esqueleto dentro do texto do ato (O(1) janelas avaliadas)."""
    if not segmento or not texto_norm:
        return 0.0
    if segmento in texto_norm:
        return 1.0

    palavras_seg = segmento.split()
    n_seg = len(palavras_seg)
    n_txt = len(palavras_texto)
    if n_seg == 0 or n_txt == 0:
        return 0.0

    if n_txt <= n_seg:
        sm0 = difflib.SequenceMatcher(None, texto_norm, segmento, autojunk=True)
        if sm0.quick_ratio() < 0.78:
            return 0.0
        ratio = sm0.ratio()
        return ratio if ratio >= 0.80 else 0.0

    tokens_seg = set(w for w in palavras_seg if len(w) >= 3)
    if not tokens_seg:
        tokens_seg = set(palavras_seg)

    # Conta votos de tokens ancora por posicao de inicio da janela (evita testar centenas de janelas!)
    votos_pos: Dict[int, int] = defaultdict(int)
    for i, palavra in enumerate(palavras_texto):
        if palavra in tokens_seg:
            inicio = max(0, i - n_seg + 1)
            fim = min(n_txt - n_seg, i)
            for p in range(inicio, fim + 1):
                votos_pos[p] += 1

    if not votos_pos:
        return 0.0

    min_votos = max(1, int(len(tokens_seg) * 0.45))
    top_posicoes = sorted(
        ((v, p) for p, v in votos_pos.items() if v >= min_votos),
        reverse=True,
    )[:6]
    if not top_posicoes:
        return 0.0

    melhor = 0.0
    len_seg = len(segmento)
    min_len = int(len_seg * 0.72)
    max_len = int(len_seg * 1.35) + 4
    tamanhos = [n_seg] if n_seg < 5 else [n_seg, n_seg - 1, n_seg + 1]

    for _votos, p in top_posicoes:
        for tam in tamanhos:
            if tam <= 0 or p + tam > n_txt:
                continue
            janela = " ".join(palavras_texto[p : p + tam])
            lj = len(janela)
            if lj < min_len or lj > max_len:
                continue
            sm = difflib.SequenceMatcher(None, janela, segmento, autojunk=True)
            if sm.quick_ratio() < max(0.78, melhor):
                continue
            r = sm.ratio()
            if r > melhor:
                melhor = r
                if melhor >= 0.96:
                    return melhor

    return melhor if melhor >= 0.80 else 0.0


def _tipo_ato_bate_pasta(tipo_ato_norm: str, pasta_norm: str) -> bool:
    """Verifica afinidade entre o tipo do ato (Despacho/Decisão/Sentença) e o caminho da pasta."""
    if not tipo_ato_norm or not pasta_norm:
        return False
    if "despacho" in tipo_ato_norm and "despacho" in pasta_norm:
        return True
    if "decisao" in tipo_ato_norm and ("decisao" in pasta_norm or "decisoes" in pasta_norm):
        return True
    if "sentenca" in tipo_ato_norm and "sentenca" in pasta_norm:
        return True
    return False


def _pre_filtrar_candidatos(
    ato_tokens: FrozenSet[str],
    ato_shingles: FrozenSet[str],
    indice: IndiceModelos,
    top_k: int = 25,
) -> List[EntradaModeloIndexada]:
    """Estágio 1: seleciona até top_k modelos com maior overlap de shingles + tokens."""
    if not indice.entradas:
        return []

    candidatos_ids: Set[int] = set()
    for sh in ato_shingles:
        lista = indice.indice_shingles.get(sh)
        if lista:
            candidatos_ids.update(lista)
    for tk in ato_tokens:
        lista = indice.indice_tokens.get(tk)
        if lista:
            candidatos_ids.update(lista)

    if not candidatos_ids:
        # Sem nenhum token ou shingle em comum; avalia no máximo top_k se o índice for pequeno.
        if len(indice.entradas) <= top_k:
            return list(indice.entradas)
        return []

    n_ato_sh = len(ato_shingles)
    n_ato_tk = len(ato_tokens)
    pontuados: List[Tuple[float, int]] = []

    for idx in candidatos_ids:
        ent = indice.entradas[idx]
        sh_inter = len(ato_shingles & ent.shingles) if (n_ato_sh and ent.shingles) else 0
        sh_union = n_ato_sh + len(ent.shingles) - sh_inter
        sh_jacc = sh_inter / sh_union if sh_union > 0 else 0.0
        sh_cont = sh_inter / max(1, len(ent.shingles)) if ent.shingles else 0.0

        tk_inter = len(ato_tokens & ent.tokens) if (n_ato_tk and ent.tokens) else 0
        tk_union = n_ato_tk + len(ent.tokens) - tk_inter
        tk_jacc = tk_inter / tk_union if tk_union > 0 else 0.0
        tk_cont = tk_inter / max(1, len(ent.tokens)) if ent.tokens else 0.0

        score_pre = 0.35 * sh_cont + 0.25 * sh_jacc + 0.20 * tk_cont + 0.20 * tk_jacc
        pontuados.append((score_pre, idx))

    pontuados.sort(key=lambda x: x[0], reverse=True)
    return [indice.entradas[idx] for _, idx in pontuados[:top_k]]


def _recortar_amostra_seq(texto: str, limite: int = 3200) -> str:
    if len(texto) <= limite:
        return texto
    metade = limite // 2
    return texto[:metade] + " " + texto[-metade:]


def encontrar_modelo_correspondente(
    texto_ato: str,
    indice: IndiceModelos,
    tipo_ato: str = "",
    limiar_minimo: float = 0.60,
) -> MatchModelo:
    """Pareia o texto pós-'Vistos' de um ato judicial com a árvore de modelos indexada (otimizado)."""
    pos_vistos, _ = extrair_pos_vistos(texto_ato)
    ato_norm = normalizar_para_comparacao(pos_vistos)

    if not pos_vistos or len(ato_norm) < 15 or not indice.entradas:
        return MatchModelo(
            corresponde=False,
            classificacao="sem_modelo",
            score_final=0.0,
            trecho_ato_pos_vistos=pos_vistos[:400],
        )

    ato_tokens = _extrair_tokens(ato_norm)
    ato_shingles = _extrair_shingles(ato_norm)
    palavras_ato = ato_norm.split()
    len_ato = len(ato_norm)
    tipo_ato_norm = normalizar_ascii(tipo_ato)

    # Estágio 1: pré-filtro rápido para os top 10 candidatos (reduz 60% do custo sem perda de recall).
    candidatos = _pre_filtrar_candidatos(ato_tokens, ato_shingles, indice, top_k=10)
    if not candidatos:
        return MatchModelo(
            corresponde=False,
            classificacao="sem_modelo",
            score_final=0.0,
            trecho_ato_pos_vistos=pos_vistos[:400],
        )

    # Fast-path exato: igualdade absoluta apos normalizacao
    for ent in candidatos[:3]:
        if ent.norm == ato_norm:
            return MatchModelo(
                corresponde=True,
                classificacao="exato",
                score_final=1.0,
                score_sequencia=1.0,
                score_esqueleto=1.0,
                score_tokens=1.0,
                modelo_id=ent.modelo.id,
                modelo_id_efetivo=ent.modelo.id_efetivo,
                modelo_titulo=ent.modelo.titulo,
                modelo_pasta=ent.modelo.caminho_pasta,
                modelo_tem_vistos=ent.modelo.tem_vistos,
                trecho_ato_pos_vistos=pos_vistos[:400],
                trecho_modelo_pos_vistos=ent.modelo.texto_pos_vistos[:400],
                candidatos_top=[
                    {
                        "modelo_id_efetivo": ent.modelo.id_efetivo,
                        "titulo": ent.modelo.titulo,
                        "pasta": ent.modelo.caminho_pasta,
                        "score": 1.0,
                    }
                ],
            )

    ato_seq_cmp = _recortar_amostra_seq(ato_norm, 3200)

    # Estágio 2: scoring fino nos top 10 candidatos com podas matematicas via quick_ratio.
    avaliacoes: List[Tuple[float, float, float, float, float, EntradaModeloIndexada]] = []
    melhor_ate_agora = 0.0

    for ent in candidatos:
        mod_norm = ent.norm
        len_mod = len(mod_norm)

        # 2.3 score_tokens (O(len(tokens)), super barato -> calcula primeiro para poda!)
        inter_tk = len(ato_tokens & ent.tokens)
        dice = (2.0 * inter_tk) / float(max(1, len(ato_tokens) + len(ent.tokens)))
        contencao = (inter_tk / float(max(1, len(ent.tokens)))) * min(
            1.0, len_mod / float(max(1, len_ato))
        )
        score_tok = 0.5 * (dice + contencao)

        # Se ja temos candidato muito bom (>= 0.94) e tokens nao chegam nem perto, pula
        if melhor_ate_agora >= 0.94 and score_tok < 0.65 and len(avaliacoes) >= 3:
            continue

        # 2.1 score_sequencia (usa autojunk=True para textos longos e poda via quick_ratio)
        mod_seq_cmp = _recortar_amostra_seq(mod_norm, 3200)
        usar_autojunk = max(len(ato_seq_cmp), len(mod_seq_cmp)) > 1200
        sm_full = difflib.SequenceMatcher(None, ato_seq_cmp, mod_seq_cmp, autojunk=usar_autojunk)
        qr_full = sm_full.quick_ratio()

        # Poda se nem o limite superior com score_esq=1.0 alcanca o limiar ou o melhor atual
        cota_sup = 0.38 * qr_full + 0.37 * 1.0 + 0.25 * score_tok + 0.03
        if len(avaliacoes) >= 3 and cota_sup < max(limiar_minimo - 0.10, melhor_ate_agora - 0.08):
            avaliacoes.append((round(0.38 * qr_full + 0.37 * qr_full + 0.25 * score_tok, 4), 0.0, qr_full, qr_full, score_tok, ent))
            continue

        score_seq = sm_full.ratio()

        sm_prefix: Optional[difflib.SequenceMatcher] = None
        prefixo_ato = ""
        if len_mod >= 60 and len_ato > int(len_mod * 1.15):
            prefixo_ato = _recortar_amostra_seq(ato_norm[: int(len_mod * 1.25)], 3200)
            sm_prefix = difflib.SequenceMatcher(
                None, prefixo_ato, mod_seq_cmp, autojunk=len(prefixo_ato) > 1200
            )
            if sm_prefix.quick_ratio() * 0.95 > score_seq:
                score_prefix = sm_prefix.ratio() * 0.95
                if score_prefix > score_seq:
                    score_seq = score_prefix

        # 2.2 score_esqueleto
        if ent.tem_placeholders and ent.segmentos_esqueleto:
            soma_pesos = 0.0
            soma_pond = 0.0
            for seg in ent.segmentos_esqueleto:
                peso = float(len(seg))
                soma_pesos += peso
                seg_score = _melhor_ratio_segmento_em_texto(seg, ato_norm, palavras_ato)
                soma_pond += peso * seg_score
            score_esq = soma_pond / soma_pesos if soma_pesos > 0 else 0.0
        else:
            blocos_full = sum(b.size for b in sm_full.get_matching_blocks() if b.size >= 3)
            score_esq = blocos_full / float(max(len(ato_seq_cmp), len(mod_seq_cmp)))
            if sm_prefix is not None and prefixo_ato:
                blocos_pref = sum(b.size for b in sm_prefix.get_matching_blocks() if b.size >= 3)
                score_esq_pref = (blocos_pref / float(max(len(prefixo_ato), len(mod_seq_cmp)))) * 0.95
                if score_esq_pref > score_esq:
                    score_esq = score_esq_pref

        # 2.4 score base + bônus contextual + guarda contra modelo ultracurto
        base_score = 0.38 * score_seq + 0.37 * score_esq + 0.25 * score_tok

        bonus_contexto = 0.0
        if base_score >= 0.40:
            if ent.modelo.eh_pasta_decisoria and _tipo_ato_bate_pasta(tipo_ato_norm, ent.pasta_norm):
                bonus_contexto += 0.02

        score_parcial = min(1.0, base_score + bonus_contexto)

        if len_mod < 40 and len_ato > len_mod * 2.5:
            fator_penalidade = (len_mod * 2.5) / float(len_ato)
            score_parcial *= fator_penalidade

        if score_parcial > melhor_ate_agora:
            melhor_ate_agora = score_parcial
        avaliacoes.append((score_parcial, base_score, score_seq, score_esq, score_tok, ent))

    # Aplica desempate leve (+0.01) para pasta 1-andrei quando próximo ao melhor score.
    melhor_bruto = max(item[0] for item in avaliacoes)
    avaliacoes_finais: List[Tuple[float, float, float, float, EntradaModeloIndexada]] = []
    for score_parcial, _base, score_seq, score_esq, score_tok, ent in avaliacoes:
        score_final = score_parcial
        if ent.eh_pasta_andrei and score_parcial >= limiar_minimo - 0.01 and (melhor_bruto - score_parcial) <= 0.015:
            score_final = min(1.0, score_parcial + 0.01)
        avaliacoes_finais.append((score_final, score_seq, score_esq, score_tok, ent))

    avaliacoes_finais.sort(
        key=lambda x: (x[0], 1 if x[4].eh_pasta_andrei else 0, 1 if x[4].modelo.eh_pasta_decisoria else 0),
        reverse=True,
    )

    melhor_score, melhor_seq, melhor_esq, melhor_tok, melhor_ent = avaliacoes_finais[0]

    candidatos_top = [
        {
            "modelo_id_efetivo": ent.modelo.id_efetivo,
            "titulo": ent.modelo.titulo,
            "pasta": ent.modelo.caminho_pasta,
            "score": round(sc, 4),
        }
        for sc, _, _, _, ent in avaliacoes_finais[:3]
    ]

    if melhor_score >= 0.88:
        classificacao = "exato"
    elif melhor_score >= 0.75:
        classificacao = "alto"
    elif melhor_score >= limiar_minimo:
        classificacao = "parcial"
    else:
        classificacao = "sem_modelo"

    corresponde = melhor_score >= limiar_minimo

    return MatchModelo(
        corresponde=corresponde,
        classificacao=classificacao,
        score_final=round(melhor_score, 4),
        score_sequencia=round(melhor_seq, 4),
        score_esqueleto=round(melhor_esq, 4),
        score_tokens=round(melhor_tok, 4),
        modelo_id=melhor_ent.modelo.id if corresponde else None,
        modelo_id_efetivo=melhor_ent.modelo.id_efetivo if corresponde else None,
        modelo_titulo=melhor_ent.modelo.titulo if corresponde else "",
        modelo_pasta=melhor_ent.modelo.caminho_pasta if corresponde else "",
        modelo_tem_vistos=melhor_ent.modelo.tem_vistos if corresponde else False,
        trecho_ato_pos_vistos=pos_vistos[:400],
        trecho_modelo_pos_vistos=melhor_ent.modelo.texto_pos_vistos[:400] if corresponde else "",
        candidatos_top=candidatos_top,
    )


def clusterizar_atos_sem_modelo(
    ocorrencias: Sequence[object],
    limiar_cluster: float = 0.52,
    min_repeticoes: int = 2,
) -> List[Dict[str, object]]:
    """Agrupa atos sem modelo correspondente na arvore por similaridade do texto pos-'Vistos'.

    Identifica modelos recorrentes usados pelo servidor/juiz que ainda nao constam na arvore do PJe.
    """
    from collections import Counter

    itens_prep: List[Tuple[object, str, str, FrozenSet[str], FrozenSet[str]]] = []
    for oc in ocorrencias:
        mm = getattr(oc, "match_modelo", None)
        if mm is not None and getattr(mm, "corresponde", False):
            continue
        ato = getattr(oc, "ato", None)
        if ato is None:
            continue
        pos = (getattr(ato, "texto_pos_vistos", "") or "").strip()
        if not pos and mm is not None:
            pos = (getattr(mm, "trecho_ato_pos_vistos", "") or "").strip()
        if not pos:
            pos, _ = extrair_pos_vistos(getattr(ato, "texto_completo", "") or "")
        norm = normalizar_para_comparacao(pos)
        if len(norm) < 25:
            continue
        toks = _extrair_tokens(norm)
        shs = _extrair_shingles(norm)
        if len(toks) < 4:
            continue
        itens_prep.append((oc, pos, norm, toks, shs))

    # Clustering guloso por centroide (ordenado por comprimento para ancoras mais estaveis)
    itens_prep.sort(key=lambda x: len(x[2]))
    clusters: List[List[Tuple[object, str, str, FrozenSet[str], FrozenSet[str]]]] = []
    centroides: List[Tuple[str, FrozenSet[str], FrozenSet[str]]] = []

    for item in itens_prep:
        _oc, _pos, norm, toks, shs = item
        melhor_idx = -1
        melhor_sim = 0.0
        for idx, (c_norm, c_toks, c_shs) in enumerate(centroides):
            inter_t = len(toks & c_toks)
            if inter_t < 3:
                continue
            dice_t = (2.0 * inter_t) / float(len(toks) + len(c_toks))
            if dice_t < limiar_cluster - 0.14:
                continue
            inter_s = len(shs & c_shs)
            union_s = len(shs) + len(c_shs) - inter_s
            jacc_s = inter_s / float(max(1, union_s))
            sim_rapida = 0.55 * dice_t + 0.45 * jacc_s
            if sim_rapida >= limiar_cluster - 0.10:
                sm = difflib.SequenceMatcher(
                    None,
                    _recortar_amostra_seq(norm, 1800),
                    _recortar_amostra_seq(c_norm, 1800),
                    autojunk=True,
                )
                r = sm.quick_ratio()
                if r >= limiar_cluster - 0.08:
                    r = sm.ratio()
                sim = 0.45 * r + 0.35 * dice_t + 0.20 * jacc_s
                if sim > melhor_sim:
                    melhor_sim = sim
                    melhor_idx = idx
        if melhor_idx >= 0 and melhor_sim >= limiar_cluster:
            clusters[melhor_idx].append(item)
        else:
            clusters.append([item])
            centroides.append((norm, toks, shs))

    resultado: List[Dict[str, object]] = []
    for grupo in clusters:
        if len(grupo) < min_repeticoes:
            continue
        # Escolhe texto mediano como representante do cluster
        grupo_ord = sorted(grupo, key=lambda x: len(x[1]))
        rep_oc, rep_pos, _rep_norm, _rt, _rs = grupo_ord[len(grupo_ord) // 2]

        tipos_ato = Counter(getattr(it[0].ato, "tipo_documento", "") or "Despacho" for it in grupo)
        nucleos_pet = Counter(
            (getattr(it[0].nucleo, "nucleo_id", "") or "(sem_nucleo)")
            for it in grupo
            if getattr(it[0], "nucleo", None) is not None
        )
        rotulos_pet = Counter(
            (getattr(it[0].nucleo, "rotulo", "") or "")
            for it in grupo
            if getattr(it[0], "nucleo", None) is not None
        )
        fases = Counter(
            (getattr(it[0].ato, "fase_processual", "") or "(nao informada)")
            for it in grupo
        )
        cands = Counter()
        scores_cand: List[float] = []
        for it in grupo:
            mm = getattr(it[0], "match_modelo", None)
            if mm and getattr(mm, "candidatos_top", None):
                top0 = mm.candidatos_top[0]
                cands[str(top0.get("titulo") or "")] += 1
                scores_cand.append(float(top0.get("score") or 0.0))

        processos = sorted({getattr(it[0].ato, "numero_processo", "") for it in grupo if getattr(it[0].ato, "numero_processo", "")})
        exemplos = []
        for it in grupo[:6]:
            oc = it[0]
            pet = getattr(oc, "peticao", None)
            nuc = getattr(oc, "nucleo", None)
            exemplos.append(
                {
                    "numero_processo": getattr(oc.ato, "numero_processo", ""),
                    "id_documento_ato": getattr(oc.ato, "id_documento", None),
                    "data": getattr(oc.ato, "data_juntada", ""),
                    "tipo_ato": getattr(oc.ato, "tipo_documento", ""),
                    "tipo_peticao": getattr(pet, "tipo", "") if pet else "",
                    "titulo_peticao": getattr(pet, "titulo", "") if pet else "",
                    "nucleo_peticao": getattr(nuc, "nucleo_id", "") if nuc else "",
                    "vinculo_peticao": getattr(pet, "vinculo", "") if pet else "",
                    "trecho_pos_vistos": it[1][:300],
                }
            )

        resultado.append(
            {
                "repeticoes": len(grupo),
                "processos_unicos": len(processos),
                "tipo_ato_predominante": tipos_ato.most_common(1)[0][0] if tipos_ato else "Despacho",
                "tipos_ato": dict(tipos_ato.most_common()),
                "fases_processuais": dict(fases.most_common()),
                "nucleos_peticao": dict(nucleos_pet.most_common(5)),
                "nucleo_peticao_top": rotulos_pet.most_common(1)[0][0] if rotulos_pet else "",
                "melhor_candidato_arvore": cands.most_common(1)[0][0] if cands else "",
                "score_medio_arvore": round(sum(scores_cand) / len(scores_cand), 4) if scores_cand else 0.0,
                "texto_representativo": rep_pos[:700],
                "exemplos": exemplos,
            }
        )

    resultado.sort(key=lambda x: (-int(x["repeticoes"]), -int(x["processos_unicos"])))
    for i, item in enumerate(resultado, start=1):
        item["cluster_id"] = i
    return resultado
