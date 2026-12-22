"""fluxos/peticao/contexto_processual.py — Motor unificado e parametrizável de contexto processual (Ponto 3).

Centraliza consultas de timeline, movimentos, dias desde documento, quórum de partes após marco
(advogado / procuradoria / PJDP + petição conjunta) e avaliação declarativa de condições compatível
com o esquema `BlocoAnalise` / `CondicaoSimples` do RoboPJE.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from Fix.log import getmodulelogger

logger = getmodulelogger(__name__)

# Padrão unificado de despacho/decisão determinando indicação de meios (ou reiteração) na Execução (Ponto 2)
RE_DESPACHO_INDICACAO_MEIOS = re.compile(
    r"\b(?:"
    r"indique(?:m)?\s+(?:o\s+exequente\s+|a\s+exequente\s+|a\s+parte\s+exequente\s+|o\s+reclamante\s+|a\s+reclamante\s+)?meios"
    r"|indicacao\s+de\s+meios"
    r"|indicar\s+meios\s+(?:eficazes|uteis|para\s+(?:o\s+)?prosseguimento|de\s+prosseguimento)"
    r"|meios\s+eficazes\s+(?:para|de|ao)\s+(?:o\s+)?prosseguimento"
    r"|reitere\s+a\s+indicacao\s+de\s+meios"
    r"|reiteracao\s+d[ae]\s+indicacao\s+de\s+meios"
    r"|indique\s+(?:o\s+exequente\s+|a\s+exequente\s+)?(?:em\s+\d+\s+dias\s+)?(?:meios|como\s+pretende\s+prosseguir)"
    r"|manifeste-?se\s+(?:o\s+exequente|a\s+exequente|o\s+autor|a\s+autora)\s+em\s+termos\s+de\s+prosseguimento"
    r"|termos\s+de\s+prosseguimento\s+(?:da\s+execucao|do\s+feito)"
    r"|sob\s+pena\s+de\s+arquivamento\s+provisorio"
    r"|sob\s+pena\s+de\s+sobrestamento\s+(?:do\s+feito|da\s+execucao)"
    r")\b"
)

_TERMOS_PJDP = (
    "direito publico",
    "ente publico",
    "procuradoria",
    "fazenda publica",
    "fazenda nacional",
    "fazenda do estado",
    "municipio",
    "prefeitura",
    "estado de ",
    "estado do ",
    "uniao",
    "inss",
    "autarquia",
    "fundacao publica",
    "universidade publica",
    "hospital das clinicas",
)

_TIPOS_INTERNOS_QUORUM = (
    "despacho",
    "decisao",
    "sentenca",
    "certidao",
    "intimacao",
    "notificacao",
    "ata",
    "alvara",
    "mandado",
    "oficio",
    "edital",
    "ato ordinatorio",
    "conclusao",
    "planilha de atualizacao",
)


def normalizar_ctx(texto: Any) -> str:
    s = unicodedata.normalize("NFKD", str(texto or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    return re.sub(r"\s+", " ", s).strip()


def texto_eh_despacho_indicacao_meios(texto: str) -> bool:
    """Retorna True se o texto de despacho/decisão determina indicação (ou reiteração) de meios na execução."""
    norm = normalizar_ctx(texto)
    if not norm:
        return False
    return bool(RE_DESPACHO_INDICACAO_MEIOS.search(norm))


def _parse_data_doc(valor: Any) -> Optional[date]:
    s = str(valor or "").strip()
    if not s:
        return None
    m_iso = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m_iso:
        try:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        except ValueError:
            return None
    m_br = re.match(r"^(\d{2})/(\d{2})/(\d{4})", s)
    if m_br:
        try:
            return date(int(m_br.group(3)), int(m_br.group(2)), int(m_br.group(1)))
        except ValueError:
            return None
    return None


def _split_termos(valor: Any) -> List[str]:
    if isinstance(valor, (list, tuple, set)):
        return [normalizar_ctx(v) for v in valor if normalizar_ctx(v)]
    return [normalizar_ctx(p) for p in str(valor or "").split(";") if normalizar_ctx(p)]


def _termo_proximo(texto_norm: str, termo1: str, termo2: str, distancia: int = 120) -> bool:
    t1_list = _split_termos(termo1)
    t2_list = _split_termos(termo2)
    if not texto_norm or not t1_list or not t2_list:
        return False
    pos1: List[int] = []
    for t1 in t1_list:
        start = 0
        while True:
            idx = texto_norm.find(t1, start)
            if idx == -1:
                break
            pos1.append(idx)
            start = idx + max(1, len(t1))
    if not pos1:
        return False
    pos2: List[int] = []
    for t2 in t2_list:
        start = 0
        while True:
            idx = texto_norm.find(t2, start)
            if idx == -1:
                break
            pos2.append(idx)
            start = idx + max(1, len(t2))
    if not pos2:
        return False
    dist = max(1, int(distancia or 120))
    return any(abs(p1 - p2) <= dist for p1 in pos1 for p2 in pos2)


def aplicar_operador_texto(
    alvo: Any,
    op: str,
    valor: Any = "",
    valor2: Any = "",
    distancia: int = 120,
) -> bool:
    alvo_norm = normalizar_ctx(alvo)
    op_n = (op or "contem").lower()
    if op_n == "contem":
        v = normalizar_ctx(valor)
        return bool(v) and v in alvo_norm
    if op_n == "nao_contem":
        v = normalizar_ctx(valor)
        return (not v) or (v not in alvo_norm)
    if op_n == "contem_qualquer":
        termos = _split_termos(valor)
        return any(t in alvo_norm for t in termos)
    if op_n == "nao_contem_qualquer":
        termos = _split_termos(valor)
        return not any(t in alvo_norm for t in termos)
    if op_n == "contem_todos":
        termos = _split_termos(valor)
        return bool(termos) and all(t in alvo_norm for t in termos)
    if op_n == "contem_proximo":
        return _termo_proximo(alvo_norm, str(valor or ""), str(valor2 or ""), distancia)
    if op_n == "nao_contem_proximo":
        return not _termo_proximo(alvo_norm, str(valor or ""), str(valor2 or ""), distancia)
    if op_n == "regex":
        padrao = str(valor or "").strip()
        if not padrao:
            return False
        try:
            return bool(re.search(padrao, alvo_norm, flags=re.IGNORECASE))
        except re.error:
            return False
    return False


def comparar_numero(valor: float, op: str, alvo: float) -> bool:
    op_n = (op or "eq").lower()
    if op_n == "eq":
        return valor == alvo
    if op_n == "neq":
        return valor != alvo
    if op_n == "gte":
        return valor >= alvo
    if op_n == "lte":
        return valor <= alvo
    return valor == alvo


def _quer_sim(valor: Any) -> bool:
    v = normalizar_ctx(valor)
    return v in ("sim", "true", "1", "yes", "s")


@dataclass
class ResultadoQuorumPartes:
    """Resultado unificado de quórum de manifestações das partes habilitadas após um marco na timeline."""

    contexto_ok: bool = False
    completo: bool = False
    marco_id: Optional[int] = None
    total_obrigadas: int = 0
    total_manifestaram: int = 0
    faltantes: Tuple[str, ...] = ()
    motivo: str = ""


def _parte_eh_pjdp(parte: Dict[str, Any]) -> bool:
    if parte.get("procuradoria") is True or parte.get("entePublico") is True or parte.get("pjdp") is True:
        return True
    blob = normalizar_ctx(
        " ".join(
            str(parte.get(k) or "")
            for k in ("nome", "nomeParte", "tipoPessoa", "tipoParte", "descricaoTipoParte", "procuradoriaNome")
        )
    )
    return any(t in blob for t in _TERMOS_PJDP)


def _advogados_da_parte(parte: Dict[str, Any]) -> List[str]:
    nomes: List[str] = []
    adv_u = parte.get("advogado")
    if isinstance(adv_u, dict):
        n = str(adv_u.get("nome") or "").strip()
        if n:
            nomes.append(n)
    for k in ("representantes", "representante", "advogados", "procuradores"):
        reps = parte.get(k)
        if isinstance(reps, list):
            for r in reps:
                if isinstance(r, dict):
                    n = str(r.get("nome") or r.get("nomeRepresentante") or "").strip()
                    if n:
                        nomes.append(n)
                elif isinstance(r, str) and r.strip():
                    nomes.append(r.strip())
    return nomes


def _polo_normalizado_parte(parte: Dict[str, Any]) -> str:
    raw = normalizar_ctx(parte.get("polo") or parte.get("tipoPolo") or parte.get("poloParticipacao") or "")
    if raw in ("a", "ativo", "autor", "reclamante", "exequente") or "ativo" in raw:
        return "ativo"
    if raw in ("p", "passivo", "reu", "reclamada", "reclamado", "executado", "executada") or "passivo" in raw:
        return "passivo"
    return "terceiro"


def _doc_id_int(doc: Dict[str, Any]) -> Optional[int]:
    for k in ("id", "idDocumento", "idUnicoDocumento"):
        v = str(doc.get(k) or "").strip()
        if v.isdigit():
            return int(v)
    return None


def _eh_doc_interno_quorum(doc: Dict[str, Any]) -> bool:
    tipo = normalizar_ctx(doc.get("tipo") or doc.get("tipoDocumento") or doc.get("nomeTipoDocumento") or "")
    if any(tipo.startswith(t) for t in _TIPOS_INTERNOS_QUORUM):
        return True
    papel = normalizar_ctx(
        doc.get("papelUsuarioDocumento")
        or doc.get("papelUsuario")
        or doc.get("perfilUsuario")
        or doc.get("tipoUsuario")
        or ""
    )
    return any(p in papel for p in ("servidor", "magistrado", "juiz", "perito", "assessor"))


def avaliar_quorum_partes_puro(
    partes: Sequence[Dict[str, Any]],
    timeline_docs: Sequence[Dict[str, Any]],
    *,
    marco_id: Optional[int],
    quem_manifesta: str = "todas_habilitadas",
    polo_referencia: str = "",
    filtro_termos: Sequence[str] = (),
    filtro_exclusoes: Sequence[str] = (),
    obter_texto_doc: Optional[Callable[[Dict[str, Any]], str]] = None,
) -> ResultadoQuorumPartes:
    """Motor puro e parametrizável de quórum de partes habilitadas após um ato-marco.

    Unifica a checagem de RO, Contrarrazões, Manifestação sobre Laudo e Impugnação de Cálculos:
    - Considera parte habilitada quem possui advogado cadastrado OU procuradoria/PJDP.
    - Reconhece petição individual (polo/assinante/PJDP/nome) e petição conjunta (preâmbulo).
    """
    if marco_id is None:
        return ResultadoQuorumPartes(contexto_ok=False, completo=False, motivo="sem_marco")

    alvo_norm = normalizar_ctx(quem_manifesta or "todas_habilitadas")
    polo_ref = normalizar_ctx(polo_referencia)

    def _polo_elegivel(polo_p: str) -> bool:
        if alvo_norm in ("todas_habilitadas", "todas", "ambos"):
            return polo_p in ("ativo", "passivo")
        if alvo_norm in ("polo_ativo", "ativo"):
            return polo_p == "ativo"
        if alvo_norm in ("polo_passivo_todas", "polo_passivo", "passivo"):
            return polo_p == "passivo"
        if alvo_norm == "polo_oposto":
            if polo_ref == "ativo":
                return polo_p == "passivo"
            if polo_ref == "passivo":
                return polo_p == "ativo"
            return polo_p in ("ativo", "passivo")
        return polo_p in ("ativo", "passivo")

    obrigadas: List[Dict[str, Any]] = []
    for p in partes or []:
        if not isinstance(p, dict):
            continue
        polo_p = _polo_normalizado_parte(p)
        if not _polo_elegivel(polo_p):
            continue
        advs = _advogados_da_parte(p)
        pjdp = _parte_eh_pjdp(p)
        if not advs and not pjdp:
            continue
        nome = str(p.get("nome") or p.get("nomeParte") or "").strip()
        obrigadas.append(
            {
                "nome": nome or f"{polo_p}#{len(obrigadas) + 1}",
                "nome_norm": normalizar_ctx(nome),
                "polo": polo_p,
                "advs_norm": [normalizar_ctx(a) for a in advs if normalizar_ctx(a)],
                "pjdp": pjdp,
                "manifestou": False,
            }
        )

    if not obrigadas:
        return ResultadoQuorumPartes(
            contexto_ok=True,
            completo=False,
            marco_id=marco_id,
            total_obrigadas=0,
            motivo="sem_partes_habilitadas",
        )

    termos_ok = [normalizar_ctx(t) for t in filtro_termos if normalizar_ctx(t)]
    termos_exc = [normalizar_ctx(t) for t in filtro_exclusoes if normalizar_ctx(t)]

    docs_pos: List[Dict[str, Any]] = []
    for d in timeline_docs or []:
        if not isinstance(d, dict):
            continue
        did = _doc_id_int(d)
        if did is None or did <= marco_id:
            continue
        if _eh_doc_interno_quorum(d):
            continue
        rotulo = normalizar_ctx(
            f"{d.get('tipo') or d.get('tipoDocumento') or ''} {d.get('titulo') or d.get('descricao') or ''}"
        )
        if termos_exc and any(ex in rotulo for ex in termos_exc):
            continue
        texto_doc = ""
        if termos_ok:
            if not any(t in rotulo for t in termos_ok):
                if obter_texto_doc:
                    texto_doc = normalizar_ctx(obter_texto_doc(d) or "")
                if not any(t in texto_doc for t in termos_ok):
                    continue
        if termos_exc and texto_doc and any(ex in texto_doc[:1500] for ex in termos_exc):
            continue
        docs_pos.append({"doc": d, "texto": texto_doc})

    for entry in docs_pos:
        d = entry["doc"]
        polo_doc = _polo_normalizado_parte(d)
        autor_norm = normalizar_ctx(
            " ".join(
                str(d.get(k) or "")
                for k in ("nomeSignatario", "nomeUsuario", "nomeResponsavel", "criador", "signatario", "nomePessoaJuntada")
            )
        )
        # 1) Match direto por advogado / assinante / nome / PJDP
        casou_especifico = False
        for ob in obrigadas:
            if ob["polo"] != polo_doc and polo_doc in ("ativo", "passivo"):
                continue
            if autor_norm and any(a and (a in autor_norm or autor_norm in a) for a in ob["advs_norm"]):
                ob["manifestou"] = True
                casou_especifico = True
            elif ob["nome_norm"] and autor_norm and ob["nome_norm"] in autor_norm:
                ob["manifestou"] = True
                casou_especifico = True
            elif ob["pjdp"] and any(t in autor_norm for t in _TERMOS_PJDP):
                ob["manifestou"] = True
                casou_especifico = True

        # 2) Se só existe 1 parte obrigada no polo do documento, atribui diretamente
        mesmo_polo = [ob for ob in obrigadas if ob["polo"] == polo_doc]
        if not casou_especifico and len(mesmo_polo) == 1:
            mesmo_polo[0]["manifestou"] = True

        # 3) Petição conjunta (múltiplas partes no mesmo polo): checa preâmbulo (1800 chars)
        pendentes_polo = [ob for ob in mesmo_polo if not ob["manifestou"]]
        if len(mesmo_polo) > 1 and pendentes_polo:
            txt = entry["texto"]
            if not txt and obter_texto_doc:
                txt = normalizar_ctx(obter_texto_doc(d) or "")
                entry["texto"] = txt
            preambulo = txt[:1800]
            if preambulo:
                for ob in pendentes_polo:
                    nome_base = ob["nome_norm"]
                    if len(nome_base) >= 5 and nome_base in preambulo:
                        ob["manifestou"] = True
                        continue
                    tokens = [tok for tok in nome_base.split() if len(tok) >= 4]
                    if len(tokens) >= 2 and all(tok in preambulo for tok in tokens[:2]):
                        ob["manifestou"] = True

    manifestaram = sum(1 for ob in obrigadas if ob["manifestou"])
    faltantes = tuple(ob["nome"] for ob in obrigadas if not ob["manifestou"])
    completo = manifestaram == len(obrigadas)
    return ResultadoQuorumPartes(
        contexto_ok=True,
        completo=completo,
        marco_id=marco_id,
        total_obrigadas=len(obrigadas),
        total_manifestaram=manifestaram,
        faltantes=faltantes,
        motivo="completo" if completo else f"faltam_{len(faltantes)}",
    )


def calcular_dias_desde_documento(
    timeline_docs: Sequence[Dict[str, Any]],
    termos: Any,
    *,
    referencia: Optional[date] = None,
) -> Optional[int]:
    """Retorna dias corridos desde o documento mais recente na timeline contendo qualquer termo informado."""
    lista_termos = _split_termos(termos)
    if not lista_termos or not timeline_docs:
        return None
    hoje = referencia or date.today()
    menor_dias: Optional[int] = None
    for d in timeline_docs:
        if not isinstance(d, dict):
            continue
        rotulo = normalizar_ctx(
            f"{d.get('tipo') or d.get('tipoDocumento') or ''} "
            f"{d.get('titulo') or d.get('descricao') or ''} "
            f"{d.get('texto') or ''}"
        )
        if not any(t in rotulo for t in lista_termos):
            continue
        dt = _parse_data_doc(d.get("data") or d.get("dataJuntada") or d.get("dataInclusao"))
        if dt is None:
            continue
        diff = max(0, (hoje - dt).days)
        if menor_dias is None or diff < menor_dias:
            menor_dias = diff
    return menor_dias


@dataclass
class ContextoProcessual:
    """Facade centralizada e com cache de contexto processual para Python (`fluxos/peticao`)."""

    client: Any = None
    id_proc: str = ""
    item: Any = None
    texto: str = ""
    fase: str = ""
    tarefa: str = ""
    classe_judicial: str = ""
    antes_de_id: Optional[int] = None
    _timeline_cache: Optional[List[Dict[str, Any]]] = field(default=None, repr=False)
    _movimentos_cache: Optional[List[Dict[str, Any]]] = field(default=None, repr=False)
    _partes_cache: Optional[List[Dict[str, Any]]] = field(default=None, repr=False)
    _textos_doc_cache: Dict[str, str] = field(default_factory=dict, repr=False)

    @classmethod
    def criar(cls, driver: Any, item: Any, texto: str = "") -> "ContextoProcessual":
        from fluxos.peticao.api.contexto_api import resolver_cliente_e_processo

        client, id_proc = resolver_cliente_e_processo(driver, item)
        id_doc_str = str(getattr(item, "id_item", "") or "").strip() if item is not None else ""
        antes_de = int(id_doc_str) if id_doc_str.isdigit() else None
        return cls(
            client=client,
            id_proc=str(id_proc or ""),
            item=item,
            texto=texto or "",
            fase=str(getattr(item, "fase", "") or ""),
            tarefa=str(getattr(item, "tarefa", "") or ""),
            antes_de_id=antes_de,
        )

    def timeline(self) -> List[Dict[str, Any]]:
        if self._timeline_cache is None:
            if self.client and self.id_proc:
                from fluxos.peticao.api.contexto_api import obter_timeline_documentos

                self._timeline_cache = list(obter_timeline_documentos(self.client, self.id_proc) or [])
            else:
                self._timeline_cache = []
        return self._timeline_cache

    def movimentos(self) -> List[Dict[str, Any]]:
        if self._movimentos_cache is None:
            if self.client and self.id_proc:
                try:
                    raw = self.client.timeline(self.id_proc, buscarDocumentos=False, buscarMovimentos=True) or []
                    self._movimentos_cache = [m for m in raw if isinstance(m, dict)]
                except Exception:
                    self._movimentos_cache = []
            else:
                self._movimentos_cache = []
        return self._movimentos_cache

    def partes(self) -> List[Dict[str, Any]]:
        if self._partes_cache is None:
            if self.client and self.id_proc:
                try:
                    raw = self.client.partes(self.id_proc) or []
                    self._partes_cache = [p for p in raw if isinstance(p, dict)]
                except Exception:
                    self._partes_cache = []
            else:
                self._partes_cache = []
        return self._partes_cache

    def texto_doc(self, doc_ou_id: Any) -> str:
        did = str(doc_ou_id)
        if isinstance(doc_ou_id, dict):
            from fluxos.peticao.api.contexto_api import doc_id_timeline

            did = doc_id_timeline(doc_ou_id)
        if not did:
            return ""
        if did not in self._textos_doc_cache:
            if self.client and self.id_proc:
                from fluxos.peticao.api.contexto_api import extrair_texto_documento_api

                self._textos_doc_cache[did] = (
                    extrair_texto_documento_api(self.client, self.id_proc, did, timeout=15, usar_ocr=False) or ""
                )
            else:
                self._textos_doc_cache[did] = ""
        return self._textos_doc_cache[did]

    def consultar_timeline(
        self,
        *,
        tipo_ato: str = "qualquer",
        qtd: int = 1,
        trecho_chars: Optional[int] = None,
        termos: Any = "",
        op: str = "contem_qualquer",
        valor2: str = "",
        distancia: int = 120,
    ) -> bool:
        """Consulta genérica parametrizável dos últimos `qtd` atos judiciais assinados na timeline."""
        from fluxos.peticao.api.contexto_api import listar_atos_judiciais_timeline

        tipo_n = normalizar_ctx(tipo_ato or "qualquer")
        tipos_map = {
            "despacho": ("despacho",),
            "decisao": ("decisao",),
            "sentenca": ("sentenca",),
            "ata": ("ata",),
            "qualquer": ("despacho", "decisao", "sentenca", "ata"),
        }
        tipos = tipos_map.get(tipo_n, (tipo_n,))
        eh_neg = op in ("nao_contem", "nao_contem_qualquer", "nao_contem_proximo")
        janela = max(qtd, 15) if (not eh_neg and qtd >= 2) else max(1, qtd)
        atos = listar_atos_judiciais_timeline(
            self.timeline(),
            tipos=tipos,
            antes_de_id=self.antes_de_id,
            limite=janela,
        )
        if not atos:
            return eh_neg
        textos: List[str] = []
        for _, doc in atos[:janela]:
            t = self.texto_doc(doc)
            if trecho_chars and trecho_chars > 0:
                t = t[:trecho_chars]
            textos.append(t)
        if eh_neg:
            return all(aplicar_operador_texto(t, op, termos, valor2, distancia) for t in textos)
        return any(aplicar_operador_texto(t, op, termos, valor2, distancia) for t in textos)

    def despacho_anterior_eh_indicacao_meios(self, qtd: int = 2) -> bool:
        """Retorna True se algum dos últimos `qtd` despachos/decisões assinados determinou indicação de meios."""
        from fluxos.peticao.api.contexto_api import listar_atos_judiciais_timeline

        atos = listar_atos_judiciais_timeline(
            self.timeline(),
            tipos=("despacho", "decisao"),
            antes_de_id=self.antes_de_id,
            limite=max(1, qtd),
        )
        for _, doc in atos:
            if texto_eh_despacho_indicacao_meios(self.texto_doc(doc)):
                return True
        return False

    def dias_desde_documento(self, termos: Any, *, referencia: Optional[date] = None) -> Optional[int]:
        return calcular_dias_desde_documento(self.timeline(), termos, referencia=referencia)

    def movimentos_contem(self, termos: Any, *, op: str = "contem_qualquer") -> bool:
        textos = [
            " ".join(
                str(m.get(k) or "")
                for k in ("titulo", "descricao", "nomeMovimento", "texto", "complemento")
            )
            for m in self.movimentos()
        ]
        blob = " | ".join(t for t in textos if t.strip())
        return aplicar_operador_texto(blob, op, termos)

    def avaliar_quorum_partes(
        self,
        *,
        marco_tipo: str = "despacho",
        marco_termos: Any = "",
        marco_janela: int = 15,
        quem_manifesta: str = "todas_habilitadas",
        polo_referencia: str = "",
        filtro_termos: Sequence[str] = (),
        filtro_exclusoes: Sequence[str] = (),
    ) -> ResultadoQuorumPartes:
        """Localiza o ato-marco mais recente e verifica se todas as partes obrigadas já se manifestaram."""
        from fluxos.peticao.api.contexto_api import listar_atos_judiciais_timeline

        tipo_n = normalizar_ctx(marco_tipo or "despacho")
        tipos = (
            ("despacho", "decisao", "sentenca", "ata")
            if tipo_n == "qualquer"
            else (tipo_n,)
        )
        atos = listar_atos_judiciais_timeline(
            self.timeline(),
            tipos=tipos,
            antes_de_id=self.antes_de_id,
            limite=max(1, marco_janela),
        )
        marco_id: Optional[int] = None
        termos_marco = _split_termos(marco_termos)
        for _, doc in atos:
            if not termos_marco or aplicar_operador_texto(self.texto_doc(doc), "contem_qualquer", termos_marco):
                marco_id = _doc_id_int(doc)
                break
        return avaliar_quorum_partes_puro(
            self.partes(),
            self.timeline(),
            marco_id=marco_id,
            quem_manifesta=quem_manifesta,
            polo_referencia=polo_referencia,
            filtro_termos=filtro_termos,
            filtro_exclusoes=filtro_exclusoes,
            obter_texto_doc=self.texto_doc,
        )


def avaliar_condicao_declarativa(ctx: Dict[str, Any], cond: Optional[Dict[str, Any]]) -> bool:
    """Avaliador declarativo compatível com `BlocoAnalise` / `CondicaoSimples` do RoboPJE."""
    if not cond:
        return True
    if "condicoes" in cond and isinstance(cond["condicoes"], list):
        return avaliar_bloco_declarativo(ctx, cond)

    campo = str(cond.get("campo") or "texto")
    op = str(cond.get("op") or "contem")
    valor = cond.get("valor", "")
    valor2 = cond.get("valor2", "")
    distancia = int(cond.get("distancia") or 120)

    if campo in ("eh_perito", "pet_tem_anexo", "tl_despacho_indicacao_meios", "acordo_pendente"):
        mapa_bool = {
            "eh_perito": bool(ctx.get("ehPerito") or ctx.get("eh_perito")),
            "pet_tem_anexo": bool(ctx.get("temAnexo") or ctx.get("pet_tem_anexo")),
            "tl_despacho_indicacao_meios": bool(ctx.get("despachoIndicacaoMeios") or ctx.get("tl_despacho_indicacao_meios")),
            "acordo_pendente": bool(ctx.get("acordoPendente") or ctx.get("acordo_pendente")),
        }
        atual = mapa_bool[campo]
        quer = _quer_sim(valor)
        return (atual != quer) if op == "nao_contem" else (atual == quer)

    if campo == "tl_doc_dias":
        dias = calcular_dias_desde_documento(ctx.get("timelineDocs") or [], valor)
        op_num = op if op in ("eq", "gte", "lte", "neq") else "lte"
        if dias is None:
            return op_num == "gte"
        return comparar_numero(float(dias), op_num, float(valor2 or 0))

    if campo == "tl_movimento":
        movs = ctx.get("movimentos") or []
        blob = " | ".join(str(m) for m in movs)
        return aplicar_operador_texto(blob, op, valor, valor2, distancia)

    if campo == "tl_quorum_partes":
        quorum_map = ctx.get("quorumResultados") or {}
        chave = f"{cond.get('marcoTipo', 'despacho')}|{cond.get('marcoTermos', '')}|{cond.get('quorumPublico', 'todas_habilitadas')}"
        res = quorum_map.get(chave)
        if not isinstance(res, ResultadoQuorumPartes) or not res.contexto_ok:
            return False
        quer_completo = normalizar_ctx(valor) in ("completo", "sim", "true", "1")
        return (res.completo != quer_completo) if op == "nao_contem" else (res.completo == quer_completo)

    if campo == "tl_ultimo_ato_texto":
        ato_tipo = normalizar_ctx(cond.get("atoTipo") or "qualquer")
        ato_qtd = max(1, min(20, int(cond.get("atoQtd") or 1)))
        trecho = int(cond.get("atoTrechoChars") or 0)
        mapa = ctx.get("textosAtosJudiciais") or {}
        lista = list(mapa.get(ato_tipo) or [])
        eh_neg = op in ("nao_contem", "nao_contem_proximo", "nao_contem_qualquer")
        janela = max(ato_qtd, 15) if (not eh_neg and ato_qtd >= 2) else ato_qtd
        selecionados = [t[:trecho] if trecho > 0 else t for t in lista[:janela]]
        if not selecionados:
            return eh_neg
        if eh_neg:
            return all(aplicar_operador_texto(t, op, valor, valor2, distancia) for t in selecionados)
        return any(aplicar_operador_texto(t, op, valor, valor2, distancia) for t in selecionados)

    if campo == "gigs_aberto":
        gigs = ctx.get("gigsAbertos") or []
        blob = " | ".join(str(g) for g in gigs)
        return aplicar_operador_texto(blob, op, valor, valor2, distancia)

    mapa_txt = {
        "tipo": ctx.get("tipo", ""),
        "descricao": ctx.get("descricao", ""),
        "polo": ctx.get("polo", ""),
        "fase": ctx.get("fase", ""),
        "classe_judicial": ctx.get("classeJudicial", ""),
        "tarefa": ctx.get("tarefa", ""),
        "pericia_situacao": ctx.get("periciaSituacao", ""),
        "texto_pedidos": ctx.get("textoPedidos", ctx.get("texto", "")),
        "texto": ctx.get("texto", ""),
    }
    return aplicar_operador_texto(mapa_txt.get(campo, ""), op, valor, valor2, distancia)


def avaliar_bloco_declarativo(ctx: Dict[str, Any], bloco: Optional[Dict[str, Any]]) -> bool:
    if not bloco:
        return True
    condicoes = bloco.get("condicoes") or []
    if not condicoes:
        return True
    comb = str(bloco.get("combinador") or "E").upper()
    if comb in ("OU", "OR", "ANY"):
        return any(avaliar_condicao_declarativa(ctx, c) for c in condicoes)
    return all(avaliar_condicao_declarativa(ctx, c) for c in condicoes)
