"""
atos/api_fluxos.py — Protótipo de camada API-pura (sem DOM/CKEditor) para:
  1. anex_  (juntada de minuta via /documentos/minuta/A/*)
  2. ato_   (CLS-API + /documentos/minuta/M/* + /intimacoes/ + /lancadormovimentos/)
  3. pec_   (comunicação processual via POST /comunicacoesprocessuais)

Os fluxos gravam minutas sem assinatura digital; ato_ pode enviá-las à tarefa
"Assinar". Os modelos usam substituição server-side de variáveis.
"""

from __future__ import annotations

import json
import logging
import os
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


def api_fluxos_habilitada(via_api: Optional[bool] = None) -> bool:
    """Controla ativação global da camada API-first (desligável via PJE_API_FLUXOS=0)."""
    if via_api is False:
        return False
    env = os.environ.get("PJE_API_FLUXOS", "1").strip().lower()
    return env not in ("0", "false", "nao", "no", "off")

# Cache por host da árvore de modelos (memória + persistência em temp/cache_modelos_pje.json)
_CACHE_MODELOS: Dict[str, List[Dict[str, Any]]] = {}
_CACHE_MODELOS_ORIGEM_DISCO: Dict[str, bool] = {}
_CACHE_MODELOS_TTL_S = 24 * 60 * 60
_CACHE_MODELOS_ARQ = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "temp",
    "cache_modelos_pje.json",
)


def _norm(texto: Any) -> str:
    s = unicodedata.normalize("NFD", str(texto or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", s).strip().lower()


def _extrair_id_processo(driver: Any, id_processo: Optional[str] = None) -> Optional[str]:
    if id_processo:
        return str(id_processo)
    url = getattr(driver, "current_url", "") or ""
    m = re.search(r"/processo/(\d+)", url)
    return m.group(1) if m else None


def _criar_client(driver_ou_client: Any):
    from Fix.variaveis import PjeApiClient, session_from_driver

    if isinstance(driver_ou_client, PjeApiClient):
        return driver_ou_client, driver_ou_client.trt_host
    if driver_ou_client is not None and isinstance(getattr(driver_ou_client, "api", None), PjeApiClient):
        cli = driver_ou_client.api
        return cli, cli.trt_host

    sess, trt_host = session_from_driver(driver_ou_client)
    if not sess or not trt_host:
        raise RuntimeError("Sessão HTTP do PJe indisponível no driver")
    return PjeApiClient(sess, trt_host), trt_host


def _driver_tem_estado(driver: Any) -> bool:
    from Fix.variaveis import PjeApiClient

    return driver is not None and not isinstance(driver, PjeApiClient)


def _achatar_modelos(nodo: Any, saida: List[Dict[str, Any]]) -> None:
    if isinstance(nodo, list):
        for item in nodo:
            _achatar_modelos(item, saida)
        return
    if not isinstance(nodo, dict):
        return
    if not nodo.get("nodoPasta", False) and nodo.get("id") and nodo.get("titulo"):
        saida.append({
            "id": nodo["id"],
            "titulo": str(nodo["titulo"]),
            "titulo_norm": _norm(nodo["titulo"]),
        })
    for filho in (nodo.get("nodosFilhos") or []):
        _achatar_modelos(filho, saida)


def _encontrar_modelo_em_lista(modelos: List[Dict[str, Any]], alvo: str) -> Optional[Dict[str, Any]]:
    # 1) Match exato
    for m in modelos:
        if m["titulo_norm"] == alvo:
            return m
    # 2) Começa com
    for m in modelos:
        if m["titulo_norm"].startswith(alvo):
            return m
    # 3) Contém
    for m in modelos:
        if alvo in m["titulo_norm"]:
            return m
    return None


def _ler_cache_modelos_disco(trt_host: str) -> Optional[List[Dict[str, Any]]]:
    try:
        if not os.path.exists(_CACHE_MODELOS_ARQ):
            return None
        with open(_CACHE_MODELOS_ARQ, "r", encoding="utf-8") as f:
            bruto = json.load(f)
        if not isinstance(bruto, dict):
            return None
        entrada = bruto.get(trt_host)
        if not isinstance(entrada, dict):
            return None
        atualizado_em = float(entrada.get("atualizado_em") or 0)
        if (datetime.now(timezone.utc).timestamp() - atualizado_em) > _CACHE_MODELOS_TTL_S:
            return None
        modelos = entrada.get("modelos")
        if not isinstance(modelos, list) or not modelos:
            return None
        return modelos
    except Exception:
        return None


def _gravar_cache_modelos_disco(trt_host: str, modelos: List[Dict[str, Any]]) -> None:
    try:
        os.makedirs(os.path.dirname(_CACHE_MODELOS_ARQ), exist_ok=True)
        bruto: Dict[str, Any] = {}
        if os.path.exists(_CACHE_MODELOS_ARQ):
            try:
                with open(_CACHE_MODELOS_ARQ, "r", encoding="utf-8") as f:
                    lido = json.load(f)
                if isinstance(lido, dict):
                    bruto = lido
            except Exception:
                bruto = {}
        bruto[trt_host] = {
            "atualizado_em": datetime.now(timezone.utc).timestamp(),
            "modelos": modelos,
        }
        tmp_arq = f"{_CACHE_MODELOS_ARQ}.tmp"
        with open(tmp_arq, "w", encoding="utf-8") as f:
            json.dump(bruto, f, ensure_ascii=False)
        os.replace(tmp_arq, _CACHE_MODELOS_ARQ)
    except Exception as e:
        logger.debug("[API_FLUXOS] Falha ao gravar cache local de modelos: %s", e)


def _recarregar_arvore_modelos(client: Any, trt_host: str) -> List[Dict[str, Any]]:
    res = client.request_gateway("GET", "/pje-comum-api/api/modelosdocumentos/pastas/raiz", timeout=25)
    if not res.get("ok") or not res.get("data"):
        raise RuntimeError(f"Falha ao obter árvore de modelos: {res.get('error')}")
    lista: List[Dict[str, Any]] = []
    _achatar_modelos(res["data"], lista)
    _CACHE_MODELOS[trt_host] = lista
    _CACHE_MODELOS_ORIGEM_DISCO[trt_host] = False
    _gravar_cache_modelos_disco(trt_host, lista)
    logger.info("[API_FLUXOS] Árvore de modelos carregada via API: %d modelos (cache local atualizado)", len(lista))
    return lista


def buscar_modelo_por_nome(
    client: Any,
    trt_host: str,
    nome_modelo: str,
    forcar_recarga: bool = False,
) -> Dict[str, Any]:
    """Localiza o modelo por nome usando cache local (temp/cache_modelos_pje.json) e recarga sob demanda."""
    if forcar_recarga or trt_host not in _CACHE_MODELOS:
        if not forcar_recarga:
            do_disco = _ler_cache_modelos_disco(trt_host)
            if do_disco:
                _CACHE_MODELOS[trt_host] = do_disco
                _CACHE_MODELOS_ORIGEM_DISCO[trt_host] = True
                logger.info("[API_FLUXOS] Índice de modelos carregado do cache local: %d modelos", len(do_disco))
        if trt_host not in _CACHE_MODELOS or forcar_recarga:
            _recarregar_arvore_modelos(client, trt_host)

    alvo = _norm(nome_modelo)
    modelos = _CACHE_MODELOS[trt_host]
    hit = _encontrar_modelo_em_lista(modelos, alvo)
    if hit:
        return hit

    # Se veio do cache em disco e não encontrou (ex.: modelo recém-criado), recarrega da API 1 vez.
    if _CACHE_MODELOS_ORIGEM_DISCO.get(trt_host):
        modelos = _recarregar_arvore_modelos(client, trt_host)
        hit = _encontrar_modelo_em_lista(modelos, alvo)
        if hit:
            return hit

    raise LookupError(f"Modelo '{nome_modelo}' não encontrado na árvore ({len(modelos)} modelos)")


def resolver_modelo_e_corpo(
    client: Any,
    trt_host: str,
    nome_modelo: str,
    id_processo: str,
    substituir_variaveis: bool = True,
) -> Tuple[Dict[str, Any], str]:
    """Resolve modelo (direto via cache local de IDs) e busca seu corpo HTML, recarregando se o ID ficar obsoleto."""
    modelo = buscar_modelo_por_nome(client, trt_host, nome_modelo)
    try:
        html = obter_corpo_modelo(client, modelo["id"], id_processo, substituir_variaveis=substituir_variaveis)
        return modelo, html
    except Exception:
        if _CACHE_MODELOS_ORIGEM_DISCO.get(trt_host):
            logger.warning(
                "[API_FLUXOS] Corpo do modelo id=%s (%s) falhou usando cache local — recarregando índice da API...",
                modelo.get("id"),
                nome_modelo,
            )
            modelo = buscar_modelo_por_nome(client, trt_host, nome_modelo, forcar_recarga=True)
            html = obter_corpo_modelo(client, modelo["id"], id_processo, substituir_variaveis=substituir_variaveis)
            return modelo, html
        raise


def obter_corpo_modelo(
    client: Any,
    id_modelo: Any,
    id_processo: str,
    substituir_variaveis: bool = True,
) -> str:
    """Obtém o HTML do modelo já com variáveis do PJe substituídas no servidor."""
    params = {"substituirVariaveis": "true", "idProcesso": str(id_processo)} if substituir_variaveis else None
    res = client.request_gateway(
        "POST",
        f"/pje-comum-api/api/modelosdocumentos/modelos/{id_modelo}/corpo",
        params=params,
        json_data=[],
        headers={"Content-Type": "application/json"},
        timeout=20,
    )
    if not res.get("ok") or not isinstance(res.get("data"), dict):
        raise RuntimeError(f"Falha ao obter corpo do modelo {id_modelo}: {res.get('error')}")
    return str(res["data"].get("conteudo") or "")


def substituir_termos_html(
    conteudo_html: str,
    substituicoes: Optional[Dict[str, str]] = None,
) -> Tuple[str, int]:
    """Substitui termos (case-insensitive) no HTML do modelo antes de gravar."""
    if not substituicoes:
        return conteudo_html, 0
    novo = conteudo_html
    total = 0
    for origem, destino in substituicoes.items():
        if not origem:
            continue
        padrao = re.compile(re.escape(str(origem)), re.IGNORECASE)
        novo, n = padrao.subn(lambda _m, d=str(destino): d, novo)
        total += n
    return novo, total


_MARCADOR_TRAVESSAO_PARAGRAFO = re.compile(
    r"<p\b[^>]*>(?:\s|&nbsp;|<(?!\/?p\b)[^>]+>)*(?:--(?!-)|\u2013|\u2014|&ndash;|&mdash;)"
    r"(?:\s|&nbsp;|<(?!\/?p\b)[^>]+>)*</p>",
    re.IGNORECASE,
)

_MARCADOR_TEXTO = re.compile(r"(?<!-)--(?!-)|\u2013|\u2014")


def _inserir_no_marcador_travessao(html: str, conteudo: str) -> Optional[str]:
    """Troca o marcador ``--`` do modelo PJe pelo conteúdo, fora de comentários/atributos.

    Retorna ``None`` quando o HTML não tem o marcador, para o chamador usar o fallback.
    """
    partes = re.split(r"(<!--.*?-->)", html, flags=re.DOTALL)
    for i, parte in enumerate(partes):
        if parte.startswith("<!--"):
            continue
        m = _MARCADOR_TRAVESSAO_PARAGRAFO.search(parte)
        if m:
            partes[i] = parte[:m.start()] + conteudo + parte[m.end():]
            return "".join(partes)

    for i, parte in enumerate(partes):
        if parte.startswith("<!--"):
            continue
        pedacos = re.split(r"(<[^>]+>)", parte)
        for j, pedaco in enumerate(pedacos):
            if pedaco.startswith("<"):
                continue
            m = _MARCADOR_TEXTO.search(pedaco)
            if m:
                pedacos[j] = pedaco[:m.start()] + conteudo + pedaco[m.end():]
                partes[i] = "".join(pedacos)
                return "".join(partes)
    return None


def _obter_usuario_logado(client: Any) -> Optional[Dict[str, Any]]:
    """Extrai {id, nome, login} do JWT `access_token` local (sem chamada HTTP que gera 404)."""
    try:
        import base64
        import json as _json
        token_val = None
        sess = getattr(client, "sess", None)
        bctx = getattr(sess, "_browser_context", None)
        if bctx is not None:
            for c in (bctx.cookies() or []):
                if str(c.get("name", "")).lower() == "access_token" and c.get("value"):
                    token_val = str(c["value"])
                    break
        elif sess is not None and hasattr(sess, "cookies"):
            cookies_obj = sess.cookies
            if isinstance(cookies_obj, dict):
                token_val = cookies_obj.get("access_token")
            elif hasattr(cookies_obj, "get"):
                token_val = cookies_obj.get("access_token")
        if token_val and "." in token_val:
            partes = token_val.split(".")
            if len(partes) >= 2:
                pad = "=" * (-len(partes[1]) % 4)
                d = _json.loads(base64.urlsafe_b64decode(partes[1] + pad).decode("utf-8"))
                uid = d.get("id") or d.get("idUsuario") or d.get("sub")
                if uid and str(uid).isdigit():
                    return {
                        "id": int(uid),
                        "nome": d.get("nome") or d.get("nomeUsuario") or d.get("name") or "",
                        "login": d.get("login") or d.get("cpf") or d.get("preferred_username") or "",
                    }
    except Exception:
        pass
    return None


def _obter_template_completo(
    client: Any,
    id_processo: str,
    cod_tipo_minuta: str,
    id_estrutura: int,
) -> Dict[str, Any]:
    """Busca o template completo da minuta (conteudoCabecalho + topicos)."""
    res = client.request_gateway(
        "POST",
        f"/pje-comum-api/api/processos/id/{id_processo}/documentos/minuta/{cod_tipo_minuta}/template",
        params={"idEstruturaDocumento": int(id_estrutura)},
        json_data=None,
        headers={"Content-Type": "application/json"},
        timeout=20,
    )
    if res.get("ok") and isinstance(res.get("data"), dict):
        return res["data"]
    return {}


def _topicos_reais_da_minuta(
    client: Any,
    id_processo: str,
    cod_tipo_minuta: str,
    id_doc: Any,
    meta: Dict[str, Any],
    estrutura: Optional[Dict[str, Any]],
    topicos_template: List[Dict[str, Any]],
):
    """Espelha `_obterTemplateMinuta` do pjeactions (api_engine.js).

    Usa a estrutura EFETIVA devolvida pelo POST de metadados (não a padrão), mescla template
    + tópicos já persistidos na minuta por `id` (evita PJE-006 "Tópico com id=N não foi informado")
    e devolve (topicos, version, md5) frescos da minuta.
    """
    ex_data: Dict[str, Any] = {}
    try:
        res = client.request_gateway(
            "GET", f"/pje-comum-api/api/processos/id/{id_processo}/documentos/minuta/{id_doc}", timeout=20
        )
        if res.get("ok") and isinstance(res.get("data"), dict):
            ex_data = res["data"]
    except Exception as e:
        logger.warning("[ATO-API] Falha ao reler minuta %s: %s", id_doc, e)

    id_est = ((meta.get("estruturaDocumento") or {}).get("id")) or ((estrutura or {}).get("id"))
    tmpl_tops: List[Dict[str, Any]] = []
    if id_est:
        for _ in range(2):
            tmpl = _obter_template_completo(client, id_processo, cod_tipo_minuta, int(id_est))
            tops = [dict(t) for t in (tmpl.get("topicos") or []) if isinstance(t, dict)]
            if tops:
                tmpl_tops = tops
                break
    ex_tops = [dict(t) for t in (ex_data.get("topicos") or []) if isinstance(t, dict)]

    def _chave(t: Dict[str, Any]) -> str:
        k = t.get("idEstruturaDocumentoTopico")
        return str(k) if k is not None else f"t:{t.get('titulo')}"

    if tmpl_tops and ex_tops:
        # Une por idEstruturaDocumentoTopico (o template não traz `id`); tópicos da minuta têm prioridade.
        por_chave = {_chave(t): t for t in ex_tops}
        topicos = [{**t, **por_chave[_chave(t)]} if _chave(t) in por_chave else dict(t) for t in tmpl_tops]
        chaves = {_chave(t) for t in topicos}
        topicos += [et for et in ex_tops if _chave(et) not in chaves]
    elif tmpl_tops:
        topicos = tmpl_tops
    elif ex_tops:
        topicos = ex_tops
    else:
        topicos = topicos_template
    # PJE-006 "Tópico com id=N não foi informado": todo tópico editável precisa de `conteudo`.
    for t in topicos:
        if not t.get("somenteLeitura") and t.get("conteudo") is None:
            t["conteudo"] = ""
    version = ex_data.get("version") if ex_data.get("version") is not None else meta.get("version")
    md5 = ex_data.get("md5") or meta.get("md5")
    return topicos, version, md5

def _obter_topicos_template(
    client: Any,
    id_processo: str,
    cod_tipo_minuta: str,
    id_estrutura: int,
    id_doc_existente: Optional[Any] = None,
) -> List[Dict[str, Any]]:
    """Busca o template da minuta para obter todos os tópicos (idEstruturaDocumentoTopico)."""
    if id_doc_existente:
        res_ex = client.request_gateway(
            "GET",
            f"/pje-comum-api/api/processos/id/{id_processo}/documentos/minuta/{id_doc_existente}",
            timeout=20,
        )
        if res_ex.get("ok") and isinstance(res_ex.get("data"), dict):
            tops = res_ex["data"].get("topicos") or []
            if tops and isinstance(tops[0], dict):
                return [dict(t) for t in tops if isinstance(t, dict)]

    res = client.request_gateway(
        "POST",
        f"/pje-comum-api/api/processos/id/{id_processo}/documentos/minuta/{cod_tipo_minuta}/template",
        params={"idEstruturaDocumento": int(id_estrutura)},
        json_data=None,
        headers={"Content-Type": "application/json"},
        timeout=20,
    )
    if res.get("ok") and isinstance(res.get("data"), dict):
        topicos = res["data"].get("topicos") or []
        if topicos and isinstance(topicos[0], dict):
            return [dict(t) for t in topicos if isinstance(t, dict)]
    return [{
        "tipo": "TEXTO",
        "titulo": "Conteúdo principal" if cod_tipo_minuta == "A" else "Fundamentação",
        "exibirTitulo": False,
        "somenteLeitura": False,
        "numerado": False,
    }]


def _resolver_tipo_documento(parametros: Dict[str, Any], tipo_desejado: Optional[str]) -> Dict[str, Any]:
    tipos_rec = parametros.get("tiposDocumentoProcessoRecurso") or []
    if not tipos_rec:
        raise RuntimeError("tiposDocumentoProcessoRecurso vazio em parametros da minuta")
    if tipo_desejado:
        alvo = _norm(tipo_desejado)
        for item in tipos_rec:
            t = item.get("tipo") or {}
            if _norm(t.get("nomeTipoProcessoDocumento")) == alvo:
                return t
        for item in tipos_rec:
            t = item.get("tipo") or {}
            if alvo in _norm(t.get("nomeTipoProcessoDocumento")):
                return t
    return (tipos_rec[0] or {}).get("tipo") or {}


def _iso_utc_agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


# ============================================================================
# 1. ANEX_ (JUNTADA DE MINUTA VIA API)
# ============================================================================

def anexar_documento_api(
    driver: Any = None,
    *,
    client: Optional[Any] = None,
    id_processo: Optional[str] = None,
    tipo_doc: str = "Certidão",
    titulo: str = "Certidão",
    modelo_nome: str,
    substituir_termos: Optional[Dict[str, str]] = None,
    sigilo: bool = False,
) -> Dict[str, Any]:
    """Cria e salva uma minuta de juntada (codTipoMinuta='A') 100% via API (sem assinar)."""
    alvo_ctx = client if client is not None else driver
    pid = _extrair_id_processo(alvo_ctx, id_processo)
    if not pid:
        raise ValueError("id_processo não identificado")
    client, trt_host = _criar_client(alvo_ctx)

    # 1) Parâmetros da minuta A
    res_param = client.request_gateway("GET", f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/A/parametros")
    if not res_param.get("ok") or not isinstance(res_param.get("data"), dict):
        raise RuntimeError(f"Erro em minuta/A/parametros: {res_param.get('error')}")
    params = res_param["data"]
    estruturas = params.get("estruturasDocumento") or []
    estrutura = next((e for e in estruturas if e.get("padraoFuncionalidade")), estruturas[0])
    tipo_obj = _resolver_tipo_documento(params, tipo_doc)

    # 2) Template (todos os tópicos) + corpo do modelo + substituição de termos
    topicos = _obter_topicos_template(client, pid, "A", int(estrutura["id"]))
    if modelo_nome and str(modelo_nome).strip():
        modelo, html_modelo = resolver_modelo_e_corpo(client, trt_host, modelo_nome, pid, substituir_variaveis=True)
    else:
        modelo, html_modelo = {"titulo": "(sem modelo)"}, "<p></p>"
    subs_efetivas = substituir_termos
    if not subs_efetivas and _driver_tem_estado(driver):
        subs_driver = getattr(driver, "_pje_substituir_termos_ato", None)
        if isinstance(subs_driver, dict) and subs_driver:
            subs_efetivas = subs_driver
    html_final, n_subs = substituir_termos_html(html_modelo, subs_efetivas)
    corpo_subst_pos_vistos = (
        getattr(driver, "_pje_substituir_corpo_apos_vistos_html", None)
        if _driver_tem_estado(driver)
        else None
    )
    bloco_pos_vistos = (
        getattr(driver, "_pje_injetar_apos_vistos_html", None)
        if _driver_tem_estado(driver)
        else None
    )
    if isinstance(corpo_subst_pos_vistos, str) and corpo_subst_pos_vistos.strip():
        html_final = substituir_corpo_html_apos_vistos(html_final, corpo_subst_pos_vistos)
    elif isinstance(bloco_pos_vistos, str) and bloco_pos_vistos.strip():
        html_final = injetar_html_apos_vistos(html_final, bloco_pos_vistos)

    # 3) Cria/atualiza metadados da minuta A (reaproveita se já houver minuta em elaboração)
    res_existing = client.request_gateway("GET", f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/A/metadados")
    existing = res_existing.get("data") if (res_existing.get("ok") and isinstance(res_existing.get("data"), dict)) else None

    meta_payload: Dict[str, Any] = {
        "responder": True,
        "estruturaDocumento": estrutura,
        "numComentariosNaoLidos": 0,
        "tipoArquivo": "HTML",
        "tipo": tipo_obj.get("nomeTipoProcessoDocumento", tipo_doc),
        "anexos": [],
        "titulo": titulo,
        "idTipo": int(tipo_obj["id"]),
        "sigiloso": bool(sigilo),
    }
    if existing and existing.get("id"):
        for k in ("id", "version", "idBin", "md5", "idProcesso"):
            if k in existing and existing[k] is not None:
                meta_payload[k] = existing[k]
    res_meta = client.request_gateway(
        "POST",
        f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/A/metadados",
        json_data=meta_payload,
        headers={"Content-Type": "application/json"},
    )
    if not res_meta.get("ok") or not isinstance(res_meta.get("data"), dict):
        raise RuntimeError(f"Erro em minuta/A/metadados: {res_meta.get('error')}")
    id_doc = res_meta["data"]["id"]

    # 4) Grava conteúdo HTML nos tópicos (inclui version/md5 retornados pelo metadados para evitar PJE-134)
    topicos, _ver, _md5 = _topicos_reais_da_minuta(client, pid, "A", id_doc, res_meta["data"], estrutura, topicos)
    alvo_topico = next((t for t in topicos if not t.get("somenteLeitura")), topicos[0])
    alvo_topico["conteudo"] = html_final
    alvo_topico["dataModificacao"] = _iso_utc_agora()
    put_payload: Dict[str, Any] = {"topicos": topicos}
    if _ver is not None:
        put_payload["version"] = _ver
    if _md5:
        put_payload["md5"] = _md5
    res_put = client.request_gateway(
        "PUT",
        f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/{id_doc}",
        json_data=put_payload,
        headers={"Content-Type": "application/json"},
    )
    if not res_put.get("ok"):
        raise RuntimeError(f"Erro em PUT minuta/{id_doc}: {res_put.get('error')}")

    return {
        "ok": True,
        "id_processo": pid,
        "id_documento": id_doc,
        "modelo": modelo["titulo"],
        "id_modelo": modelo["id"],
        "substituicoes": n_subs,
        "tamanho_html": len(html_final),
    }


def anex_carta_api(
    driver: Any,
    *,
    id_processo: Optional[str] = None,
    substituir_termos: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Wrapper de teste para anex_carta (Certidão / modelo 'xs carta' com substituição de termos)."""
    subs = substituir_termos or {
        "CERTIFICO que": "CERTIFICO (teste API pura) que",
    }
    return anexar_documento_api(
        driver,
        id_processo=id_processo,
        tipo_doc="Certidão",
        titulo="Rastreamentos e-Carta",
        modelo_nome="xs carta",
        substituir_termos=subs,
        sigilo=False,
    )


# ============================================================================
# 2. ATO_ (CLS-API + MINUTA M + INTIMAÇÕES + MOVIMENTOS VIA API)
# ============================================================================

def _familia_tarefa_minutar(conclusao_tipo: str, conclusao_api: Optional[str] = None) -> Optional[int]:
    """Infere o idTarefa esperado (503 Despacho, 504 Decisão, 505 Sentença) a partir do tipo de conclusão."""
    alvo = _norm(conclusao_api or conclusao_tipo or "")
    if not alvo:
        return 503
    if "sentenc" in alvo:
        return 505
    if "despacho" in alvo:
        return 503
    if any(k in alvo for k in (
        "decis", "sobrest", "suspens", "bacen", "idpj", "homolog", "admiss",
        "extin", "embarg", "impugn", "agrav", "liminar", "tutela", "alvara", "libera",
    )):
        return 504
    return None


def _texto_plano_html(fragmento: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", fragmento or "")
    txt = re.sub(r"&nbsp;|\u00a0", " ", txt, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", txt).strip()


_RE_BLOCO_HTML = re.compile(r"<(p|div|h[1-6])\b[^>]*>([\s\S]*?)</\1>", re.IGNORECASE)
_RE_VISTOS = re.compile(r"^\s*vistos\b", re.IGNORECASE)
_RE_BR = re.compile(r"<br\s*/?>", re.IGNORECASE)
_RE_NUM_ATO = re.compile(r"^\s*(\d+)\.\s+")


def separar_cabecalho_e_corpo_minuta(html: str) -> tuple:
    """Separa (cabecalho_ate_vistos, corpo_pos_conclusao) espelhando cortarAposVistos do RoboPJE."""
    if not html:
        return "", ""
    for m in _RE_BLOCO_HTML.finditer(html):
        tag = m.group(1)
        conteudo_interno = m.group(2) or ""
        texto_plano = _texto_plano_html(conteudo_interno)
        if not texto_plano:
            continue
        if _RE_VISTOS.search(texto_plano):
            fim_match = m.end()
            resto_html = html[fim_match:].strip()
            if _RE_BR.search(conteudo_interno):
                partes = _RE_BR.split(conteudo_interno)
                idx_br = next((i for i, p in enumerate(partes) if _RE_VISTOS.search(_texto_plano_html(p))), -1)
                if 0 <= idx_br < len(partes) - 1:
                    antes_dentro = "<br>".join(partes[: idx_br + 1]).strip()
                    resto_dentro = "<br>".join(partes[idx_br + 1 :]).strip()
                    if resto_dentro:
                        cab = f"{html[:m.start()]}<{tag}>{antes_dentro}</{tag}>".strip()
                        corpo = f"<{tag}>{resto_dentro}</{tag}>{resto_html}".strip()
                        return cab, corpo
            cab = html[:fim_match].strip()
            return cab, resto_html
    return "", html.strip()


def cortar_apos_vistos(html: str) -> str:
    """Remove o cabecalho/conclusao ate 'Vistos...' (logica equivalente a cortarAposVistos do RoboPJE)."""
    if not html:
        return ""
    cab, corpo = separar_cabecalho_e_corpo_minuta(html)
    if cab and corpo:
        return corpo
    # Fallback se o modelo nao tiver 'Vistos', mas tiver bloco inicial de CONCLUSAO
    blocos = list(_RE_BLOCO_HTML.finditer(html))
    corte_idx = 0
    for m in blocos[:3]:
        t = _norm(_texto_plano_html(m.group(2) or ""))
        if not t:
            continue
        if t == "conclusao" or "faco os presentes autos conclusos" in t or "autos conclusos" in t:
            corte_idx = m.end()
        else:
            break
    if corte_idx > 0:
        resto = html[corte_idx:].strip()
        if resto:
            return resto
    return html.strip()


def _prefixar_primeiro_bloco_html(html: str, prefixo: str) -> str:
    """Insere numeracao (ex.: '1. ') no inicio do texto visivel do primeiro bloco nao vazio."""
    if not html or not prefixo:
        return html or ""
    for m in _RE_BLOCO_HTML.finditer(html):
        interno = m.group(2) or ""
        texto = _texto_plano_html(interno)
        if not texto:
            continue
        if _RE_NUM_ATO.match(texto):
            return html
        # Insere apos eventuais tags inline de abertura (<strong>, <span>, <em>, etc.)
        m_inline = re.match(r"^(\s*(?:<(?:strong|b|span|em|i|u|font)\b[^>]*>\s*)*)", interno, re.IGNORECASE)
        pos_in = m_inline.end() if m_inline else 0
        novo_interno = interno[:pos_in] + prefixo + interno[pos_in:]
        tag_abertura = html[m.start() : m.start(2)]
        tag_fechamento = html[m.end(2) : m.end()]
        return html[: m.start()] + tag_abertura + novo_interno + tag_fechamento + html[m.end() :]
    return f"<p>{prefixo}{html}</p>"


def _proximo_numero_ato(corpo_existente: str) -> tuple:
    """Detecta se o corpo pos-conclusao ja esta numerado e devolve (proximo_numero, ja_numerado)."""
    max_num = 0
    for m in _RE_BLOCO_HTML.finditer(corpo_existente or ""):
        texto = _texto_plano_html(m.group(2) or "")
        m_num = _RE_NUM_ATO.match(texto)
        if m_num:
            n = int(m_num.group(1))
            if n > max_num:
                max_num = n
    if max_num >= 1:
        return max_num + 1, True
    return 2, False


def injetar_html_apos_vistos(html: str, bloco_html: str) -> str:
    """Insere um bloco HTML (ex.: relatório de pesquisas) logo após o cabeçalho/conclusão/Vistos do ato."""
    if not bloco_html or not _texto_plano_html(bloco_html):
        return html or ""
    if not _texto_plano_html(html):
        return bloco_html
    cab, corpo = separar_cabecalho_e_corpo_minuta(html)
    partes = [p for p in (cab, bloco_html.strip(), corpo) if p]
    return "\n".join(partes)


def substituir_corpo_html_apos_vistos(html: str, novo_corpo_html: str) -> str:
    """Preserva o cabeçalho oficial (CONCLUSÃO + DESPACHO + Vistos, etc.) e substitui apenas o corpo posterior."""
    if not novo_corpo_html or not _texto_plano_html(novo_corpo_html):
        return html or ""
    if not _texto_plano_html(html):
        return novo_corpo_html.strip()
    cab, _corpo = separar_cabecalho_e_corpo_minuta(html)
    partes = [p for p in (cab, novo_corpo_html.strip()) if p]
    return "\n".join(partes)


def mesclar_html_atos_minuta(html_existente: str, html_novo: str) -> str:
    """Anexa um 2o+ ato no corpo pos-conclusao sem o trecho de conclusao, numerando sequencialmente."""
    if not _texto_plano_html(html_existente):
        return html_novo or ""
    if not _texto_plano_html(html_novo):
        return html_existente or ""

    cab, corpo_existente = separar_cabecalho_e_corpo_minuta(html_existente)
    if not _texto_plano_html(corpo_existente):
        return html_novo or ""

    corpo_novo = cortar_apos_vistos(html_novo)
    if not _texto_plano_html(corpo_novo):
        return html_existente or ""

    prox_num, ja_numerado = _proximo_numero_ato(corpo_existente)
    if not ja_numerado:
        corpo_existente = _prefixar_primeiro_bloco_html(corpo_existente, "1. ")
    corpo_novo = _prefixar_primeiro_bloco_html(corpo_novo, f"{prox_num}. ")

    partes = [p for p in (cab, corpo_existente, corpo_novo) if p]
    return "\n".join(partes)


def _cls_api_puro(
    driver: Any,
    client: Any,
    id_processo: str,
    conclusao_tipo: str,
    conclusao_api: Optional[str] = None,
    preservar_minuta: bool = False,
) -> int:
    """Leva o processo até a tarefa de minutar (Despacho/Decisão/Sentença) usando só HTTP.

    Suporta transição direta de Prazos Vencidos (511), Análise (500), Sobrestamento (333),
    Arquivo (499 → Desarquivar sem reativação → 500) e qualquer outra tarefa com rota até
    Conclusão ao magistrado (502).
    """
    from atos.judicial_api import (
        _ApiTarefas,
        TAREFA_ANALISE,
        TAREFA_CONCLUSAO,
        TAREFAS_ASSINAR,
        TAREFAS_MINUTAR,
        TRANSICAO_ANALISE,
        TRANSICAO_CONCLUSAO,
        TRANSICAO_DESARQUIVAR_SEM_REATIVACAO,
        resolver_tipo_conclusao,
        _achar_transicao,
    )

    if _driver_tem_estado(driver):
        try:
            driver._pje_api_moveu_para_elaborar = None
            driver._pje_api_gravou_minuta = None
        except Exception:
            pass
    api = _ApiTarefas(driver if driver is not None else client, int(id_processo))
    tarefa = api.tarefa_atual()
    if not tarefa or not isinstance(tarefa.get("idTarefa"), int):
        raise RuntimeError(f"Não foi possível obter tarefa atual do processo {id_processo}")

    id_tarefa = int(tarefa["idTarefa"])
    nome_tarefa = tarefa.get("nomeTarefa", "")

    if id_tarefa in TAREFAS_ASSINAR:
        logger.info("[ATO-API] Processo já está em tarefa de assinatura: %s (%s)", id_tarefa, nome_tarefa)
        return id_tarefa

    if id_tarefa in TAREFAS_MINUTAR:
        fam_esperada = _familia_tarefa_minutar(conclusao_tipo, conclusao_api)
        if not preservar_minuta and fam_esperada and id_tarefa in (503, 504, 505) and id_tarefa != fam_esperada:
            logger.info(
                "[ATO-API] Em %s (%s) mas tipo '%s' exige %s — cancelando conclusão para trocar família",
                id_tarefa, nome_tarefa, conclusao_tipo, fam_esperada,
            )
            trans_canc = api.transicoes(id_tarefa)
            dest_canc = (
                _achar_transicao(trans_canc, "Cancelar")
                or _achar_transicao(trans_canc, TRANSICAO_ANALISE)
            )
            if dest_canc:
                nova_canc = api.transitar_direto(id_tarefa, dest_canc)
                if nova_canc and nova_canc.get("idTarefa"):
                    id_tarefa = int(nova_canc["idTarefa"])
                    nome_tarefa = nova_canc.get("nomeTarefa", "")
                    logger.info("[ATO-API] Conclusão cancelada → %s (%s)", id_tarefa, nome_tarefa)
        if id_tarefa in TAREFAS_MINUTAR:
            logger.info("[ATO-API] Já está em tarefa de minutar: %s (%s)", id_tarefa, nome_tarefa)
    if id_tarefa not in TAREFAS_MINUTAR:
        if not api.verificar_bloqueio(id_tarefa):
            raise RuntimeError(f"Tarefa {id_tarefa} ({nome_tarefa}) bloqueada ou inacessível")

        # 1) Roteia até 502 (Conclusão ao magistrado) usando idTarefa (nunca idTaskInstance)
        for _ in range(4):
            if id_tarefa == TAREFA_CONCLUSAO:
                break
            if id_tarefa == 333:
                nova = api.encerrar_sobrestamento(id_tarefa)
                if not nova:
                    raise RuntimeError(f"Falha ao encerrar sobrestamento (tarefa {id_tarefa})")
                id_tarefa = int(nova["idTarefa"])
                nome_tarefa = nova.get("nomeTarefa", "")
                continue
            if id_tarefa == TAREFA_ANALISE:
                nova = api.transitar_direto(id_tarefa, TRANSICAO_CONCLUSAO)
                if nova:
                    id_tarefa = int(nova["idTarefa"])
                    nome_tarefa = nova.get("nomeTarefa", "")
                    continue
            trans = api.transicoes(id_tarefa)
            destino = (
                _achar_transicao(trans, TRANSICAO_CONCLUSAO)
                or _achar_transicao(trans, TRANSICAO_ANALISE)
                or _achar_transicao(trans, TRANSICAO_DESARQUIVAR_SEM_REATIVACAO)
            )
            if not destino:
                raise RuntimeError(f"Sem transição para Conclusão/Análise a partir de {id_tarefa} ({nome_tarefa})")
            nova = api.transitar_direto(id_tarefa, destino)
            if not nova:
                raise RuntimeError(f"Falha ao transitar {id_tarefa} -> {destino}")
            logger.info("[ATO-API] Transição %s → %s (%s)", id_tarefa, nova.get("idTarefa"), nova.get("nomeTarefa"))
            id_tarefa = int(nova["idTarefa"])
            nome_tarefa = nova.get("nomeTarefa", "")

        if id_tarefa != TAREFA_CONCLUSAO:
            raise RuntimeError(f"Não alcançou Conclusão (502); tarefa atual: {id_tarefa} ({nome_tarefa})")

        # 2) Em 502, escolhe magistrado + tipo de conclusão e conclui direto para 503/504/505
        dados_conc = api.dados_conclusao()
        if not dados_conc:
            raise RuntimeError("Falha ao obter dados de conclusão (502)")
        id_mag = dados_conc.get("idMagistradoSugerido")
        if not id_mag:
            raise RuntimeError("Sem magistrado sugerido na conclusão (502)")
        tipo_obj = resolver_tipo_conclusao(
            dados_conc.get("tipos") or [],
            conclusao_tipo,
            conclusao_api=conclusao_api,
        )
        if not tipo_obj:
            raise RuntimeError(f"Tipo de conclusão '{conclusao_tipo}' (api={conclusao_api!r}) não encontrado")
        minuta = api.concluir_direto(tipo_obj["nomeBotao"], id_mag)
        if not minuta or not minuta.get("idTarefa"):
            raise RuntimeError(f"Falha em concluir_direto('{tipo_obj['nomeBotao']}')")
        id_tarefa = int(minuta["idTarefa"])
        logger.info("[ATO-API] Concluso '%s' → %s (%s)", tipo_obj["nomeBotao"], id_tarefa, minuta.get("nomeTarefa"))
        # Marca que a própria API moveu o processo para Elaborar: se o restante do ato falhar,
        # o fallback DOM NÃO pode tratar "já em elaborar" como ato cumprido.
        try:
            if _driver_tem_estado(driver):
                driver._pje_api_moveu_para_elaborar = str(id_processo)
        except Exception:
            pass

    # Desbloqueia/reserva a tarefa (PUT /processos/id/{id}/tarefas/{idTarefa}/)
    client.request_gateway(
        "PUT",
        f"/pje-comum-api/api/processos/id/{id_processo}/tarefas/{id_tarefa}/",
        json_data={"idProcesso": int(id_processo)},
        headers={"Content-Type": "application/json"},
    )
    return id_tarefa


def ato_judicial_api(
    driver: Any = None,
    *,
    client: Optional[Any] = None,
    id_processo: Optional[str] = None,
    conclusao_tipo: str = "Decisão Geral",
    conclusao_api: Optional[str] = None,
    modelo_nome: Optional[str] = None,
    descricao: Optional[str] = None,
    prazo: Optional[Any] = None,
    marcar_pec: bool = False,
    marcar_primeiro_destinatario: bool = False,
    intimar: Optional[bool] = None,
    perito: bool = False,
    destinatario: Optional[str] = None,
    destinatarios_alvo: Optional[Any] = None,
    movimento: Optional[str] = None,
    substituir_termos: Optional[Dict[str, str]] = None,
    sigilo: Any = False,
    atribuir_visibilidade_autor: bool = False,
    assinar: Any = False,
    anexar_na_minuta: Optional[bool] = None,
) -> Dict[str, Any]:
    """Salva ato via API; ``assinar=True`` envia à tarefa de assinatura, sem assiná-lo digitalmente."""
    alvo_ctx = client if client is not None else driver
    pid = _extrair_id_processo(alvo_ctx, id_processo)
    if not pid:
        raise ValueError("id_processo não identificado")
    client, trt_host = _criar_client(alvo_ctx)
    driver_ou_client = driver if driver is not None else client
    anexar_efetivo = (
        bool(anexar_na_minuta)
        if anexar_na_minuta is not None
        else bool(_driver_tem_estado(driver) and getattr(driver, "_pje_anexar_ato_minuta", False))
    )
    sigilo_bool = (
        sigilo.strip().lower() in ("sim", "true", "1", "s")
        if isinstance(sigilo, str)
        else bool(sigilo)
    )
    prazo_int: Optional[int] = None
    if prazo is not None and str(prazo).strip() != "":
        m_p = re.search(r"(\d+)", str(prazo))
        if m_p:
            prazo_int = int(m_p.group(1))

    # 1) CLS até a tarefa de minutar
    id_tarefa = _cls_api_puro(
        driver_ou_client,
        client,
        pid,
        conclusao_tipo,
        conclusao_api=conclusao_api,
        preservar_minuta=anexar_efetivo,
    )
    from atos.judicial_api import TAREFAS_ASSINAR
    if id_tarefa in TAREFAS_ASSINAR:
        return {
            "ok": True,
            "ja_em_assinatura": True,
            "id_processo": pid,
            "id_tarefa": id_tarefa,
            "nome_tarefa": TAREFAS_ASSINAR.get(id_tarefa, ""),
        }

    # 2) Parâmetros da minuta M
    res_param = client.request_gateway("GET", f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/M/parametros")
    if not res_param.get("ok") or not isinstance(res_param.get("data"), dict):
        raise RuntimeError(f"Erro em minuta/M/parametros: {res_param.get('error')}")
    params = res_param["data"]
    estruturas = params.get("estruturasDocumento") or []
    estrutura = next((e for e in estruturas if e.get("padraoFuncionalidade")), estruturas[0])
    tipo_obj = _resolver_tipo_documento(params, None)

    # 3) Verifica se já existe minuta M em andamento para reutilizar version/id e tópicos
    res_existing = client.request_gateway("GET", f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/M/metadados")
    existing = res_existing.get("data") if (res_existing.get("ok") and isinstance(res_existing.get("data"), dict)) else None

    # 4) Template (todos os tópicos) + corpo do modelo + substituição opcional
    topicos = _obter_topicos_template(
        client,
        pid,
        "M",
        int(estrutura["id"]),
        id_doc_existente=(existing.get("id") if existing else None),
    )
    if modelo_nome and str(modelo_nome).strip():
        modelo, html_modelo = resolver_modelo_e_corpo(client, trt_host, modelo_nome, pid, substituir_variaveis=True)
    else:
        modelo, html_modelo = {"titulo": "(sem modelo)"}, "<p></p>"
    subs_efetivas = substituir_termos
    if not subs_efetivas and _driver_tem_estado(driver):
        subs_driver = getattr(driver, "_pje_substituir_termos_ato", None)
        if isinstance(subs_driver, dict) and subs_driver:
            subs_efetivas = subs_driver
    html_final, n_subs = substituir_termos_html(html_modelo, subs_efetivas)
    corpo_subst_pos_vistos = (
        getattr(driver, "_pje_substituir_corpo_apos_vistos_html", None)
        if _driver_tem_estado(driver)
        else None
    )
    bloco_pos_vistos = (
        getattr(driver, "_pje_injetar_apos_vistos_html", None)
        if _driver_tem_estado(driver)
        else None
    )
    if isinstance(corpo_subst_pos_vistos, str) and corpo_subst_pos_vistos.strip():
        html_final = substituir_corpo_html_apos_vistos(html_final, corpo_subst_pos_vistos)
    elif isinstance(bloco_pos_vistos, str) and bloco_pos_vistos.strip():
        html_final = injetar_html_apos_vistos(html_final, bloco_pos_vistos)

    meta_payload: Dict[str, Any] = {
        "responder": True,
        "estruturaDocumento": estrutura,
        "numComentariosNaoLidos": 0,
        "tipoArquivo": "HTML",
        "tipo": tipo_obj.get("nomeTipoProcessoDocumento", "Decisão"),
        "anexos": [],
        "idTipo": int(tipo_obj["id"]),
        "titulo": descricao or tipo_obj.get("nomeTipoProcessoDocumento", "Decisão"),
        "sigiloso": sigilo_bool,
    }
    if existing and existing.get("id"):
        for k in ("id", "version", "idBin", "md5", "idProcesso"):
            if k in existing and existing[k] is not None:
                meta_payload[k] = existing[k]

    res_meta = client.request_gateway(
        "POST",
        f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/M/metadados",
        json_data=meta_payload,
        headers={"Content-Type": "application/json"},
    )
    if not res_meta.get("ok") or not isinstance(res_meta.get("data"), dict):
        raise RuntimeError(f"Erro em minuta/M/metadados: {res_meta.get('error')}")
    id_doc = res_meta["data"]["id"]

    # 5) Salva corpo HTML (mantém todos os tópicos do template + version/md5 para evitar PJE-006/PJE-134)
    topicos, _ver, _md5 = _topicos_reais_da_minuta(client, pid, "M", id_doc, res_meta["data"], estrutura, topicos)
    alvo_topico = next((t for t in topicos if not t.get("somenteLeitura")), topicos[0])
    conteudo_anterior = str(alvo_topico.get("conteudo") or "")
    if anexar_efetivo and _texto_plano_html(conteudo_anterior):
        html_final = mesclar_html_atos_minuta(conteudo_anterior, html_final)
        logger.info(
            "[ATO-API] Ato anexado à minuta existente sem conclusão (idDoc=%s, total=%d chars)",
            id_doc, len(html_final),
        )
    alvo_topico["conteudo"] = html_final
    alvo_topico["dataModificacao"] = _iso_utc_agora()
    put_payload_m: Dict[str, Any] = {"topicos": topicos}
    if _ver is not None:
        put_payload_m["version"] = _ver
    if _md5:
        put_payload_m["md5"] = _md5
    res_put = client.request_gateway(
        "PUT",
        f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/{id_doc}",
        json_data=put_payload_m,
        headers={"Content-Type": "application/json"},
    )
    if not res_put.get("ok"):
        raise RuntimeError(f"Erro em PUT minuta/{id_doc}: {res_put.get('error')}")
    try:
        if _driver_tem_estado(driver):
            driver._pje_api_gravou_minuta = str(pid)
    except Exception:
        pass

    # 6) Intimações / Prazos / PEC (suporta intimar=False, perito, destinatario, destinatarios_alvo, primeiro)
    intimacoes_salvas = False
    res_int_get = client.request_gateway("GET", f"/pje-comum-api/api/processos/id/{pid}/documentos/{id_doc}/intimacoes/")
    if res_int_get.get("ok") and isinstance(res_int_get.get("data"), dict):
        int_data = dict(res_int_get["data"])
        int_data["enviarPEC"] = bool(marcar_pec)
        lista_int = int_data.get("intimacoes") or []

        alvos_norm: List[str] = []
        if destinatario:
            alvos_norm.append(_norm(destinatario))
        if destinatarios_alvo:
            if isinstance(destinatarios_alvo, (list, tuple, set)):
                alvos_norm.extend(_norm(x) for x in destinatarios_alvo if x)
            else:
                alvos_norm.append(_norm(destinatarios_alvo))

        for idx, item in enumerate(lista_int):
            id_tipo_d = item.get("idTipoDestinatario")
            nome_d = _norm(item.get("destinario") or item.get("destinatario") or "")
            ja_marcado = bool(item.get("marcado")) if anexar_efetivo else False
            if intimar is False:
                item["marcado"] = ja_marcado
            elif perito:
                item["marcado"] = ja_marcado or (id_tipo_d == 7) or (item.get("parte") is False)
            elif alvos_norm:
                marcar_este = False
                for a in alvos_norm:
                    if a in ("polo ativo", "ativo", "reclamante", "autor"):
                        if id_tipo_d == 1:
                            marcar_este = True
                    elif a in ("polo passivo", "passivo", "reclamada", "reclamado", "reu"):
                        if id_tipo_d == 2:
                            marcar_este = True
                    elif a and (a in nome_d or nome_d in a):
                        marcar_este = True
                item["marcado"] = ja_marcado or marcar_este
            elif marcar_primeiro_destinatario:
                item["marcado"] = ja_marcado or (idx == 0)

            if prazo_int is not None and item.get("marcado"):
                prazo_atual = item.get("prazo")
                if not anexar_efetivo or not isinstance(prazo_atual, int) or prazo_int > prazo_atual:
                    item["prazo"] = prazo_int

        res_int_post = client.request_gateway(
            "POST",
            f"/pje-comum-api/api/processos/id/{pid}/documentos/{id_doc}/intimacoes/",
            json_data=int_data,
            headers={"Content-Type": "application/json"},
        )
        intimacoes_salvas = bool(res_int_post.get("ok"))

    # 7) Lançar movimento (suporta código ou descrição, multi-estágio '+' / '/' / ',' e múltiplos movimentos estilo aaDespacho)
    movimento_lancado = None
    mov_payload_lancado = None
    if movimento:
        _MOVIMENTOS_TEXTO = {
            "frustrada": 276,
            "execucao frustrada": 276,
            "sobrestamento frustrada": 276,
            "bloqueio": 11382,
            "mero expediente": 11010,
        }

        def _eh_erro_qtd_pericias(resp_ou_txt: Any) -> bool:
            if isinstance(resp_ou_txt, dict):
                txt = f"{resp_ou_txt.get('error') or ''} {resp_ou_txt.get('data') or ''}"
            else:
                txt = str(resp_ou_txt or "")
            t = _norm(txt)
            return ("quantidade de pericia" in t) or ("pericia" in t and "erro ao salvar" in t)

        def _parsear_especificacao_movimentos(raw: str) -> List[List[str]]:
            s = re.sub(r"\)\s*-\s*", "),", str(raw or "").strip())
            if not s:
                return []
            grupos_raw: List[str] = []
            for bloco_pv in [b.strip() for b in s.split(";") if b.strip()]:
                # Separa múltiplos movimentos primários por '-' fora de parênteses (estilo aaDespacho: (?<!\d{7})-),
                # preservando prefixo "219 - Descrição" e sufixos legais tipo "art. 852-B".
                buf: List[str] = []
                nivel_paren = 0
                i = 0
                n = len(bloco_pv)
                while i < n:
                    ch = bloco_pv[i]
                    if ch == "(":
                        nivel_paren += 1
                        buf.append(ch)
                        i += 1
                        continue
                    if ch == ")":
                        nivel_paren = max(0, nivel_paren - 1)
                        buf.append(ch)
                        i += 1
                        continue
                    if ch == "-" and nivel_paren == 0:
                        antes = "".join(buf)
                        depois = bloco_pv[i + 1:]
                        eh_cnj = bool(re.search(r"\d{7}$", antes))
                        eh_artigo_letra = bool(re.match(r"^[A-Za-z]\b", depois))
                        eh_cod_desc = bool(
                            re.fullmatch(r"\s*\d+\s*", antes)
                            and re.match(r"^\s*[A-Za-zÀ-ÿ]", depois)
                        )
                        if not eh_cnj and not eh_artigo_letra and not eh_cod_desc and antes.strip() and depois.strip():
                            grupos_raw.append(antes.strip())
                            buf = []
                            i += 1
                            continue
                    buf.append(ch)
                    i += 1
                resto = "".join(buf).strip()
                if resto:
                    grupos_raw.append(resto)

            resultado: List[List[str]] = []
            for g in grupos_raw:
                tokens = [p.strip() for p in re.split(r"[+,/]", g) if p.strip()]
                if tokens:
                    resultado.append(tokens)
            return resultado

        def _achatar_defs(itens: List[Any]) -> List[Dict[str, Any]]:
            acc: List[Dict[str, Any]] = []
            for it in itens or []:
                if not isinstance(it, dict):
                    continue
                filhos = it.get("filhos") or it.get("movimentos")
                if isinstance(filhos, list) and filhos:
                    acc.extend(_achatar_defs(filhos))
                elif it.get("id"):
                    acc.append(it)
            return acc

        def _codigo_def(item: Dict[str, Any]) -> str:
            v = item.get("codigo")
            if v is None:
                v = item.get("codEvento")
            if v is None:
                v = item.get("codigoEvento")
            if v is None:
                v = item.get("id")
            return str(v or "").strip()

        _defs_poss_cache: Optional[List[Dict[str, Any]]] = None

        def _obter_defs_possiveis() -> List[Dict[str, Any]]:
            nonlocal _defs_poss_cache
            if _defs_poss_cache is not None:
                return _defs_poss_cache
            movs_possiveis = params.get("movimentosPossiveis") or []
            if not movs_possiveis:
                _defs_poss_cache = []
                return _defs_poss_cache
            res_poss = client.request_gateway(
                "POST",
                "/pje-comum-api/api/definicaomovimentos",
                params={"agrupamento": "true"},
                json_data=movs_possiveis,
                headers={"Content-Type": "application/json"},
            )
            bruto = res_poss.get("data") if (res_poss.get("ok") and isinstance(res_poss.get("data"), list)) else []
            achatado = _achatar_defs(bruto)
            _defs_poss_cache = achatado if achatado else [x for x in bruto if isinstance(x, dict) and x.get("id")]
            return _defs_poss_cache

        def _resolver_id_por_codigo(cod_num: int) -> Optional[int]:
            res_def = client.request_gateway(
                "POST",
                "/pje-comum-api/api/definicaomovimentos",
                params={"agrupamento": "false"},
                json_data=[cod_num],
                headers={"Content-Type": "application/json"},
            )
            if res_def.get("ok") and isinstance(res_def.get("data"), list) and res_def["data"]:
                defs = [d for d in res_def["data"] if isinstance(d, dict) and d.get("id")]
                exact = next(
                    (d for d in defs if _codigo_def(d) == str(cod_num) or int(d["id"]) == cod_num),
                    defs[0] if defs else None,
                )
                if exact and exact.get("id"):
                    return int(exact["id"])
            for d in _obter_defs_possiveis():
                if _codigo_def(d) == str(cod_num) or int(d["id"]) == cod_num:
                    return int(d["id"])
            return cod_num

        def _resolver_id_movimento(tok: str) -> Optional[int]:
            tok_limpo = re.sub(r"^\(([^()]+)\)$", r"\1", str(tok or "").strip()).strip()
            if not tok_limpo:
                return None
            # Código puro ("219") ou prefixo "219 - Julgado..."
            m_puro = re.fullmatch(r"\d+", tok_limpo)
            m_pref = re.match(r"^(\d+)\s*[-–:]\s+", tok_limpo)
            if m_puro or m_pref:
                cod_num = int(m_puro.group(0) if m_puro else m_pref.group(1))
                return _resolver_id_por_codigo(cod_num)

            def _norm_mov_txt(txt: str) -> str:
                s_clean = re.sub(r"\(s\)", "", str(txt or ""), flags=re.IGNORECASE)
                s_clean = re.sub(r"[()]+", " ", s_clean)
                return re.sub(r"\s+", " ", _norm(s_clean)).strip()

            mov_norm = _norm_mov_txt(tok_limpo)
            if mov_norm:
                itens_poss = _obter_defs_possiveis()
                palavras_alvo = [w for w in mov_norm.split(" ") if w]
                re_frase = re.compile(r"\b" + re.escape(mov_norm) + r"\b")
                re_palavras = [re.compile(r"\b" + re.escape(w)) for w in palavras_alvo]
                melhor = None
                melhor_prio = 99
                melhor_len = 10**9
                for item in itens_poss:
                    desc_raw = str(item.get("descricao") or item.get("nome") or item.get("textoFinal") or "")
                    desc_norm = _norm_mov_txt(desc_raw)
                    if not desc_norm:
                        continue
                    prio = 99
                    if desc_norm == mov_norm:
                        prio = 1
                    elif re_frase.search(desc_norm):
                        prio = 2
                    elif re_palavras and all(rx.search(desc_norm) for rx in re_palavras):
                        prio = 3
                    elif mov_norm in desc_norm:
                        prio = 4
                    elif palavras_alvo and all(w in desc_norm for w in palavras_alvo):
                        prio = 5
                    if prio < melhor_prio or (prio == melhor_prio and prio < 99 and len(desc_norm) < melhor_len):
                        melhor_prio = prio
                        melhor_len = len(desc_norm)
                        melhor = item
                        if prio == 1:
                            break
                if melhor and melhor.get("id"):
                    logger.info(
                        "[ATO-API] Movimento %r resolvido via movimentosPossiveis → id=%s (%s)",
                        tok_limpo,
                        melhor["id"],
                        re.sub(r"\s+", " ", str(melhor.get("descricao") or melhor.get("nome") or "")).strip(),
                    )
                    return int(melhor["id"])

                for chave_txt, cod_txt in _MOVIMENTOS_TEXTO.items():
                    if chave_txt in mov_norm:
                        return _resolver_id_por_codigo(cod_txt)

            m_fallback = re.search(r"\b(\d+)\b", tok_limpo)
            if m_fallback:
                return _resolver_id_por_codigo(int(m_fallback.group(1)))
            return None

        def _resolver_complementos_api(id_mov_alvo: int, termos: List[str]) -> List[Dict[str, Any]]:
            if not termos:
                return []
            res_comps = client.request_gateway(
                "GET",
                f"/pje-comum-api/api/lancadormovimentos/{pid}/{id_mov_alvo}/complementos",
                params={"filtrarLancamentoManual": "true"},
            )
            defs_comp = res_comps.get("data") if (res_comps.get("ok") and isinstance(res_comps.get("data"), list)) else []
            usados_ids = set()
            excluidos_desc = set()
            payload_comps: List[Dict[str, Any]] = []

            for termo in termos:
                t_limpo = re.sub(r"[()]+", "", str(termo or "")).strip()
                if not t_limpo:
                    continue
                t_norm = re.sub(r"\s+", " ", _norm(t_limpo)).strip()
                m_cod_puro = re.fullmatch(r"\d+", t_limpo)
                m_cod_pref = re.match(r"^(\d+)\s*[-–:]\s*(.+)$", t_limpo)
                t_cod = m_cod_puro.group(0) if m_cod_puro else (m_cod_pref.group(1) if m_cod_pref else "")
                t_txt_norm = re.sub(r"\s+", " ", _norm(m_cod_pref.group(2))).strip() if m_cod_pref else t_norm
                palavras_t = [w for w in t_txt_norm.split(" ") if w]

                def _buscar_comp(modo: str):
                    for cdef in defs_comp:
                        if not isinstance(cdef, dict):
                            continue
                        cid = cdef.get("id")
                        cdesc = re.sub(r"\s+", " ", _norm(cdef.get("descricao") or cdef.get("nomeParametrizado") or "")).strip()
                        if cid in usados_ids or (cdesc and cdesc in excluidos_desc):
                            continue
                        for op in (cdef.get("opcoes") or []):
                            if not isinstance(op, dict):
                                continue
                            op_cod = str(op.get("codigo") or "").strip()
                            op_id = str(op.get("id") or "").strip()
                            op_val_raw = str(op.get("valor") or "")
                            op_val = re.sub(r"\s+", " ", _norm(op_val_raw)).strip()
                            op_val_sp = re.sub(r"\s+", " ", _norm(re.sub(r"[()]+", " ", op_val_raw))).strip()
                            if modo == "exato":
                                if t_cod and (op_cod == t_cod or op_id == t_cod):
                                    return (cdef, op)
                                if t_txt_norm and (op_val == t_txt_norm or op_val_sp == t_txt_norm):
                                    return (cdef, op)
                            elif modo == "substr":
                                if t_txt_norm and (t_txt_norm in op_val or t_txt_norm in op_val_sp):
                                    return (cdef, op)
                            elif modo == "palavras":
                                if len(palavras_t) > 1 and all(w in op_val_sp for w in palavras_t):
                                    return (cdef, op)
                    return None

                achou = _buscar_comp("exato") or _buscar_comp("substr") or _buscar_comp("palavras")
                if achou:
                    cdef, op = achou
                    usados_ids.add(cdef.get("id"))
                    par_exc = re.sub(r"\s+", " ", _norm(cdef.get("parExcludente") or "")).strip()
                    if par_exc:
                        excluidos_desc.add(par_exc)
                    comp_item: Dict[str, Any] = {
                        "id": cdef.get("id"),
                        "idOpcao": op.get("id"),
                        "tipoComplemento": cdef.get("tipoComplemento"),
                    }
                    # Obrigatório pelo PJe para tipoComplemento == "DINAMICO" (evita HTTP 500 PJE-115)
                    if cdef.get("tipoComplementoDinamico"):
                        comp_item["tipoComplementoDinamico"] = cdef.get("tipoComplementoDinamico")
                    payload_comps.append(comp_item)
                else:
                    c_livre = next(
                        (
                            c for c in defs_comp
                            if isinstance(c, dict)
                            and c.get("id") not in usados_ids
                            and re.sub(r"\s+", " ", _norm(c.get("descricao") or c.get("nomeParametrizado") or "")).strip() not in excluidos_desc
                            and str(c.get("tipoComplemento") or "").upper() == "LIVRE"
                        ),
                        None,
                    )
                    if c_livre:
                        usados_ids.add(c_livre.get("id"))
                        par_exc_l = re.sub(r"\s+", " ", _norm(c_livre.get("parExcludente") or "")).strip()
                        if par_exc_l:
                            excluidos_desc.add(par_exc_l)
                        payload_comps.append({
                            "id": c_livre.get("id"),
                            "valor": t_limpo,
                            "tipoComplemento": c_livre.get("tipoComplemento"),
                        })
                    else:
                        logger.warning("[ATO-API] Complemento %r não encontrado para movimento %s", termo, id_mov_alvo)

            return payload_comps

        grupos_mov = _parsear_especificacao_movimentos(str(movimento))
        movimentos_payload: List[Dict[str, Any]] = []
        for partes_mov in grupos_mov:
            primeiro_tok = partes_mov[0]
            termos_comp = partes_mov[1:]
            id_mov = _resolver_id_movimento(primeiro_tok)
            if id_mov is None:
                logger.warning("[ATO-API] Movimento %r sem código ou descrição reconhecida — ignorado", primeiro_tok)
                continue
            complementos_payload = _resolver_complementos_api(id_mov, termos_comp)
            mov_item: Dict[str, Any] = {"id": id_mov}
            if complementos_payload:
                mov_item["complementos"] = complementos_payload
            movimentos_payload.append(mov_item)

        if movimentos_payload:
            mov_payload_lancado = {
                "idProcessoDocumento": int(id_doc),
                "assinar": True,
                "movimentos": movimentos_payload,
            }

            def _postar_movimentos_com_retry() -> Dict[str, Any]:
                ultimo_res: Dict[str, Any] = {}
                for tentativa in range(1, 3):
                    ultimo_res = client.request_gateway(
                        "POST",
                        f"/pje-comum-api/api/lancadormovimentos/{pid}",
                        json_data=mov_payload_lancado,
                        headers={"Content-Type": "application/json"},
                    )
                    if ultimo_res.get("ok"):
                        return ultimo_res
                    if tentativa == 1 and _eh_erro_qtd_pericias(ultimo_res):
                        logger.warning(
                            "[ATO-API] Erro de quantidade de perícias ao lançar movimento (tentativa %s) — recarregando e tentando novamente",
                            tentativa,
                        )
                        try:
                            if driver is not None and "/minutar" in str(getattr(driver, "current_url", "") or ""):
                                driver.refresh()
                        except Exception:
                            pass
                        client.request_gateway("GET", f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/M/metadados")
                        continue
                    break
                return ultimo_res

            res_mov = _postar_movimentos_com_retry()
            if not res_mov.get("ok"):
                raise RuntimeError(f"Erro ao lançar movimento {movimento}: {res_mov.get('error')}")
            movimento_lancado = res_mov.get("data")

    # 7b) Sentença / tela com quantidade de perícias / verificação de persistência:
    #     garante que os movimentos e complementos gravados persistam mesmo diante de
    #     "erro ao salvar quantidade de pericias" ou perda de estado em Sentença (tarefa 505).
    eh_sentenca = (id_tarefa == 505) or ("sentenc" in _norm(conclusao_tipo))
    exibe_qtd_pericias = bool(params.get("exibirCamposQuantidadesPericias"))
    precisa_ciclo_reload = False
    if mov_payload_lancado:
        if eh_sentenca or exibe_qtd_pericias:
            precisa_ciclo_reload = True
        else:
            try:
                res_verif = client.request_gateway(
                    "GET",
                    f"/pje-comum-api/api/processos/id/{pid}/movimentos/temporario/documento/{id_doc}",
                )
                salvos_temp = res_verif.get("data") if (res_verif.get("ok") and isinstance(res_verif.get("data"), list)) else []
                esperados_ids = {int(m["id"]) for m in mov_payload_lancado.get("movimentos", [])}
                salvos_ids = {int(m.get("id") or 0) for m in salvos_temp if isinstance(m, dict)}
                if not esperados_ids.issubset(salvos_ids):
                    precisa_ciclo_reload = True
                else:
                    for m_esp in mov_payload_lancado.get("movimentos", []):
                        comps_esp = m_esp.get("complementos") or []
                        if comps_esp:
                            m_salvo = next((x for x in salvos_temp if isinstance(x, dict) and int(x.get("id") or 0) == int(m_esp["id"])), None)
                            if not m_salvo or len(m_salvo.get("complementos") or []) < len(comps_esp):
                                precisa_ciclo_reload = True
                                break
            except Exception:
                pass

    if precisa_ciclo_reload and mov_payload_lancado:
        try:
            origin_s = trt_host if str(trt_host).startswith("http") else f"https://{trt_host}"
            referer_minutar = f"{origin_s.rstrip('/')}/pjekz/processo/{pid}/tarefa/{id_tarefa}/minutar"
            url_atual_s = str(getattr(driver, "current_url", "") or "")
            if driver is not None and ("/minutar" in url_atual_s or "/tarefa/505/" in url_atual_s):
                try:
                    driver.refresh()
                except Exception:
                    pass
            res_meta_reload = client.request_gateway(
                "GET",
                f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/M/metadados",
                headers={"Referer": referer_minutar},
            )
            meta_re = res_meta_reload.get("data") if (res_meta_reload.get("ok") and isinstance(res_meta_reload.get("data"), dict)) else {}
            res_mov2 = client.request_gateway(
                "POST",
                f"/pje-comum-api/api/lancadormovimentos/{pid}",
                json_data=mov_payload_lancado,
                headers={"Content-Type": "application/json"},
            )
            if res_mov2.get("ok"):
                movimento_lancado = res_mov2.get("data") or movimento_lancado
            put_resave = {"topicos": topicos}
            ver_re = meta_re.get("version")
            md5_re = meta_re.get("md5")
            if ver_re is not None:
                put_resave["version"] = ver_re
            if md5_re:
                put_resave["md5"] = md5_re
            res_put_re = client.request_gateway(
                "PUT",
                f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/{id_doc}",
                json_data=put_resave,
                headers={"Content-Type": "application/json", "Referer": referer_minutar},
            )
            if not res_put_re.get("ok") and ("quantidade de pericia" in _norm(f"{res_put_re.get('error') or ''} {res_put_re.get('data') or ''}")):
                logger.warning("[ATO-API] Erro de quantidade de perícias no re-salvamento — recarregando metadados e regravando movimento")
                res_meta_re2 = client.request_gateway(
                    "GET",
                    f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/M/metadados",
                    headers={"Referer": referer_minutar},
                )
                meta_re2 = res_meta_re2.get("data") if (res_meta_re2.get("ok") and isinstance(res_meta_re2.get("data"), dict)) else {}
                res_mov3 = client.request_gateway(
                    "POST",
                    f"/pje-comum-api/api/lancadormovimentos/{pid}",
                    json_data=mov_payload_lancado,
                    headers={"Content-Type": "application/json"},
                )
                if res_mov3.get("ok"):
                    movimento_lancado = res_mov3.get("data") or movimento_lancado
                put_resave2 = {"topicos": topicos}
                if meta_re2.get("version") is not None:
                    put_resave2["version"] = meta_re2.get("version")
                if meta_re2.get("md5"):
                    put_resave2["md5"] = meta_re2.get("md5")
                client.request_gateway(
                    "PUT",
                    f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/{id_doc}",
                    json_data=put_resave2,
                    headers={"Content-Type": "application/json", "Referer": referer_minutar},
                )
            logger.info("[ATO-API] Ciclo de recarga + re-gravação de movimento + re-salvamento concluído (idDoc=%s)", id_doc)
        except Exception as e_sent:
            logger.warning("[ATO-API] Aviso no ciclo extra de persistência de movimento (reload+mov+salvar): %s", e_sent)

    # 8) Visibilidade ao polo ativo (quando sigiloso + atribuir_visibilidade_autor=True)
    visibilidade_autor_ok = False
    if atribuir_visibilidade_autor and sigilo_bool:
        atribuir_visibilidade_sigilo_api(driver_ou_client, [id_doc], id_processo=pid, polo="ATIVO", visibilidade=True)
        visibilidade_autor_ok = True

    quer_assinar = (
        assinar.strip().lower() in ("sim", "true", "1", "s")
        if isinstance(assinar, str) else bool(assinar)
    )
    resultado = {
        "ok": True,
        "id_processo": pid,
        "id_tarefa": id_tarefa,
        "id_documento": id_doc,
        "modelo": modelo["titulo"],
        "intimacoes_salvas": intimacoes_salvas,
        "movimento_lancado": movimento_lancado,
        "visibilidade_autor": visibilidade_autor_ok,
        "substituicoes": n_subs,
        "minuta_salva": True,
        "enviado_para_assinatura": False,
        "assinatura_pendente": False,
        "assinado": False,
    }
    if quer_assinar:
        # Mesmo endpoint usado por RoboPJE/despacho.ts. Esta transição NÃO é a
        # assinatura digital: ela deixa o ato na tarefa para o assinador.
        try:
            res_vista = client.request_gateway(
                "POST",
                f"/pje-comum-api/api/processos/id/{pid}/tarefas/{id_tarefa}/conclusao/vista",
            )
            tarefa_final = res_vista.get("data") if isinstance(res_vista, dict) else None
            erro_tarefa = (tarefa_final.get("mensagemDeErro") or tarefa_final.get("erro")
                           if isinstance(tarefa_final, dict) else None)
            if (not isinstance(res_vista, dict) or not res_vista.get("ok") or erro_tarefa
                    or (isinstance(tarefa_final, dict) and tarefa_final.get("sucesso") is False)):
                detalhe = erro_tarefa or (res_vista.get("error") if isinstance(res_vista, dict) else "resposta inválida")
                resultado.update(ok=False, assinatura_pendente=True,
                                 erro_assinatura=f"Envio para assinatura não confirmado: {detalhe}")
                logger.error("[ATO-API][ASSINAR] Envio não confirmado para documento %s; minuta já salva", id_doc)
                return resultado
            def _tarefa_de_assinatura(tarefa: Any) -> bool:
                if not isinstance(tarefa, dict):
                    return False
                try:
                    tarefa_id = int(tarefa.get("idTarefa") or 0)
                except (TypeError, ValueError):
                    tarefa_id = 0
                nome = _norm(tarefa.get("nomeTarefa") or "")
                rota = _norm(tarefa.get("caminhoRecursoTarefa") or "")
                return tarefa_id in (506, 507, 508) or "assinar" in nome or "assinar" in rota

            if not _tarefa_de_assinatura(tarefa_final):
                res_tarefa = client.request_gateway(
                    "GET", f"/pje-comum-api/api/processos/id/{pid}/tarefas",
                    params={"maisRecente": "true"},
                )
                tarefas = res_tarefa.get("data") if isinstance(res_tarefa, dict) and res_tarefa.get("ok") else None
                tarefa_final = tarefas[0] if isinstance(tarefas, list) and tarefas else tarefas
            if not _tarefa_de_assinatura(tarefa_final):
                resultado.update(ok=False, assinatura_pendente=True,
                                 erro_assinatura="Tarefa de assinatura não confirmada após envio; conferir antes de repetir")
                logger.error("[ATO-API][ASSINAR] Tarefa de assinatura não confirmada para documento %s", id_doc)
                return resultado
            if tarefa_final.get("idTarefa"):
                resultado["id_tarefa"] = tarefa_final["idTarefa"]
            resultado["enviado_para_assinatura"] = True
            resultado["assinatura_pendente"] = True
            logger.info("[ATO-API][ASSINAR] Documento %s enviado para tarefa de assinatura", id_doc)
        except Exception as exc:
            # Uma falha de transporte pode ocorrer depois de o servidor receber o POST.
            # Não reenviar nem refazer a minuta automaticamente.
            resultado.update(ok=False, assinatura_pendente=True,
                             erro_assinatura=f"Envio para assinatura não confirmado: {type(exc).__name__}")
            logger.error("[ATO-API][ASSINAR] Falha no envio de documento %s (%s); conferir tarefa antes de repetir",
                         id_doc, type(exc).__name__)
    return resultado


def ato_meiosub_api(
    driver: Any,
    *,
    id_processo: Optional[str] = None,
) -> Dict[str, Any]:
    """Wrapper de teste para ato_meiosub (Decisão Geral + modelo 'meiosub' + movimento '50071')."""
    return ato_judicial_api(
        driver,
        id_processo=id_processo,
        conclusao_tipo="Decisão Geral",
        modelo_nome="meiosub",
        prazo=None,
        marcar_pec=False,
        marcar_primeiro_destinatario=False,
        movimento="50071",
        sigilo=False,
    )


# ============================================================================
# 3. PEC_ (COMUNICAÇÃO PROCESSUAL VIA POST /comunicacoesprocessuais)
# ============================================================================

def _meio_eh_correios(meio_obj: Dict[str, Any]) -> bool:
    """Identifica se um item de expedientesmeioexpedicao corresponde a Correios/eCarta."""
    me = meio_obj.get("meioExpedicao") or {}
    desc = _norm(me.get("descricao") or meio_obj.get("descricao") or "")
    sigla = _norm(me.get("sigla") or "")
    return ("correio" in desc) or ("ecarta" in desc) or (sigla in ("c", "ec"))


def _endereco_eh_sp(end: Any) -> bool:
    """Verifica se o endereço é de São Paulo (estado SP ou município de SP)."""
    if not isinstance(end, dict):
        return False
    estado = end.get("estado") or {}
    if isinstance(estado, dict):
        if str(estado.get("sigla") or "").strip().upper() == "SP":
            return True
        if "sao paulo" in _norm(estado.get("descricao") or estado.get("nome") or ""):
            return True
    if str(end.get("uf") or "").strip().upper() == "SP":
        return True
    municipio = _norm(end.get("municipio") or end.get("cidade") or "")
    return "sao paulo" in municipio or municipio == "sp"


def _destinatario_tem_endereco_valido(dest: Dict[str, Any], exigir_sp: bool = False) -> bool:
    """Verifica se o destinatário possui endereço válido preenchido."""
    if dest.get("enderecoDesconhecido") is True:
        return False
    end = dest.get("endereco")
    if isinstance(end, dict):
        if not (end.get("id") or end.get("cep") or end.get("nroCep") or end.get("logradouro")):
            return False
        return _endereco_eh_sp(end) if exigir_sp else True
    return bool(end) and (not exigir_sp or _endereco_eh_sp(end))


_CEP_TRT_PADRAO = "01302906"


def _resolver_endereco_trt(
    client: Any,
    proc_data: Dict[str, Any],
    id_pessoa_dest: Any,
    cep_trt: str = _CEP_TRT_PADRAO,
) -> Optional[Dict[str, Any]]:
    """Escolhe endereço do Tribunal (CEP 01302-906 / 'tribunal') na pessoa ou inclui via API de CEP.

    Espelha `_selecionar_endereco_tribunal` + `_incluir_tribunal_por_cep` (atos/comunicacao_destinatarios.py):
    1. Consulta `GET /pessoas/{idPessoa}/enderecos` e reutiliza se já houver endereço com CEP `01302-906`
       ou logradouro contendo `'tribunal'`.
    2. Caso contrário, busca `GET /pje-comum-api/api/cep/01302906` (`TRIBUNAL REGIONAL DO TRABALHO`,
       CONSOLACAO, SAO PAULO/SP) e cadastra o endereço para a pessoa via `POST /enderecos`
       (fallback `POST /pessoas/{idPessoa}/enderecos`).
    """
    cep_alvo = re.sub(r"\D", "", str(cep_trt or _CEP_TRT_PADRAO))

    # 1) Procura endereço do tribunal já cadastrado na 1ª reclamada
    if id_pessoa_dest:
        res_ends = client.request_gateway("GET", f"/pje-comum-api/api/pessoas/{int(id_pessoa_dest)}/enderecos")
        if res_ends.get("ok") and isinstance(res_ends.get("data"), list):
            for e in res_ends["data"]:
                if not isinstance(e, dict):
                    continue
                cep_e = re.sub(r"\D", "", str(e.get("nroCep") or ""))
                logr_e = _norm(e.get("logradouro") or "")
                if (cep_alvo and cep_e == cep_alvo) or "tribunal" in logr_e:
                    logger.info("[API_FLUXOS][TRT] Endereço do tribunal já cadastrado reutilizado (id=%s, cep=%s)",
                                e.get("id"), e.get("nroCep"))
                    return e

    # 2) Consulta dados oficiais do CEP 01302906 no PJe
    res_cep = client.request_gateway("GET", f"/pje-comum-api/api/cep/{cep_alvo}")
    cep_data = res_cep.get("data") if (res_cep.get("ok") and isinstance(res_cep.get("data"), dict)) else {}
    nro_cep_fmt = cep_data.get("numero") or f"{cep_alvo[:5]}-{cep_alvo[5:]}"
    payload_novo: Dict[str, Any] = {
        "logradouro": cep_data.get("nomeLogradouro") or "TRIBUNAL REGIONAL DO TRABALHO",
        "numero": "",
        "complemento": "",
        "bairro": cep_data.get("nomeBairro") or "CONSOLACAO",
        "idMunicipio": int(cep_data.get("idMunicipio") or 4689),
        "municipio": cep_data.get("nomeMunicipio") or "SAO PAULO",
        "estado": {
            "id": int(cep_data.get("idEstado") or 26),
            "sigla": cep_data.get("siglaUf") or "SP",
            "descricao": cep_data.get("nomeEstado") or "SÃO PAULO",
        },
        "pais": {"id": 271, "codigo": "076", "descricao": "Brasil"},
        "nroCep": nro_cep_fmt,
        "correspondencia": False,
        "situacao": "P",
    }
    if id_pessoa_dest:
        payload_novo["idPessoa"] = int(id_pessoa_dest)
        for ep in (
            f"/pje-comum-api/api/pessoas/{int(id_pessoa_dest)}/enderecos",
            "/pje-comum-api/api/enderecos",
        ):
            res_add = client.request_gateway(
                "POST",
                ep,
                json_data=payload_novo,
                headers={"Content-Type": "application/json"},
            )
            if res_add.get("ok") and isinstance(res_add.get("data"), dict) and res_add["data"].get("id"):
                logger.info("[API_FLUXOS][TRT] Endereço do tribunal (CEP %s) incluído via %s (id=%s)",
                            nro_cep_fmt, ep, res_add["data"].get("id"))
                return res_add["data"]

    logger.info("[API_FLUXOS][TRT] Usando payload de endereço do tribunal (CEP %s)", nro_cep_fmt)
    return payload_novo


_CACHE_EXPEDIENTES_MATERIA: Dict[int, List[Dict[str, Any]]] = {}


def _obter_expedientes_materia(client: Any, meio_id: Any) -> List[Dict[str, Any]]:
    """Consulta /expedientesmateria/{meio_id} com cache em sessao e retry (timeout=30s)."""
    chave = int(meio_id)
    cached = _CACHE_EXPEDIENTES_MATERIA.get(chave)
    if cached:
        return cached

    ultimo_erro = None
    for tentativa in range(1, 4):
        res_mat = client.request_gateway(
            "GET",
            f"/pje-comum-api/api/expedientesmateria/{chave}",
            params={"idTarefa": 0},
            timeout=30,
        )
        if res_mat.get("ok") and isinstance(res_mat.get("data"), list) and res_mat["data"]:
            _CACHE_EXPEDIENTES_MATERIA[chave] = res_mat["data"]
            return res_mat["data"]
        ultimo_erro = res_mat.get("error")
        status = res_mat.get("status")
        if tentativa < 3 and (status is None or int(status) >= 500):
            logger.warning(
                "[API_FLUXOS] expedientesmateria/%s falhou (tentativa %d/3): %s — repetindo...",
                chave,
                tentativa,
                ultimo_erro,
            )
            continue
        break
    raise RuntimeError(f"Erro em expedientesmateria/{chave}: {ultimo_erro}")


def comunicacao_judicial_api(
    driver: Any = None,
    *,
    client: Optional[Any] = None,
    id_processo: Optional[str] = None,
    tipo_expediente: str = "Notificação inicial",
    subtipo: str = "Notificação",
    modelo_nome: str = "zordd",
    prazo: int = 5,
    polo: str = "P",
    substituir_termos: Optional[Dict[str, str]] = None,
    sigilo: bool = False,
    todos_polo: bool = False,
    endereco_tipo: Optional[str] = None,
    trocar_modelo: bool = False,
    modelo_troca_correios: Optional[str] = None,
    remover_endereco_invalido: bool = False,
    exigir_endereco_sp: bool = False,
    tipo_prazo: str = "dias uteis",
    conteudo_texto: Optional[str] = None,
    destinatarios_alvo: Optional[List[Any]] = None,
    polos_candidatos: Optional[List[str]] = None,
    repeticoes_destinatario: int = 1,
    infojud_auto: bool = False,
) -> Dict[str, Any]:
    """Cria minuta(s) de comunicação processual (temporario=True, sem assinar) 100% via API.

    Suporta múltiplos destinatários do polo (`todos_polo=True`), seleção de meio
    Correios (`endereco_tipo='correios'`), descarte de endereço inválido e troca
    automática de modelo para linhas de Correios (`trocar_modelo=True`).
    """
    alvo_ctx = client if client is not None else driver
    pid = _extrair_id_processo(alvo_ctx, id_processo)
    if not pid:
        raise ValueError("id_processo não identificado")
    client, trt_host = _criar_client(alvo_ctx)
    driver_ou_client = driver if driver is not None else client

    # 1) Dados básicos do processo
    res_proc = client.request_gateway("GET", f"/pje-comum-api/api/processos/id/{pid}")
    if not res_proc.get("ok") or not isinstance(res_proc.get("data"), dict):
        raise RuntimeError(f"Erro ao obter processo {pid}: {res_proc.get('error')}")
    proc_data = res_proc["data"]

    # 2) Tipo de expediente (ex.: N = Notificação inicial)
    res_te = client.request_gateway(
        "GET",
        "/pje-comum-api/api/tiposexpediente/",
        params={"apenasUsuarioAssina": "true", "atoAgrupado": "true"},
    )
    if not res_te.get("ok") or not isinstance(res_te.get("data"), list):
        raise RuntimeError(f"Erro em tiposexpediente: {res_te.get('error')}")
    te_alvo = _norm(tipo_expediente)
    te_obj = next(
        (t for t in res_te["data"] if _norm(t.get("descricao")) == te_alvo or te_alvo in _norm(t.get("descricao"))),
        None,
    )
    if not te_obj:
        raise LookupError(f"Tipo de expediente '{tipo_expediente}' não encontrado")
    cod_te = te_obj["codigo"]

    # 3) Subtipo / tipoDocumento permitido para o tipo de expediente
    res_docs_te = client.request_gateway("GET", f"/pje-comum-api/api/expedientesdocumento/{cod_te}")
    if not res_docs_te.get("ok") or not isinstance(res_docs_te.get("data"), list) or not res_docs_te["data"]:
        raise RuntimeError(f"Erro em expedientesdocumento/{cod_te}: {res_docs_te.get('error')}")
    sub_alvo = _norm(subtipo)
    doc_te_entry = next(
        (
            d for d in res_docs_te["data"]
            if _norm((d.get("tipoDocumentoProcesso") or d.get("tipoDocumento") or d).get("nomeTipoProcessoDocumento")) == sub_alvo
            or sub_alvo in _norm((d.get("tipoDocumentoProcesso") or d.get("tipoDocumento") or d).get("nomeTipoProcessoDocumento"))
        ),
        res_docs_te["data"][0],
    )
    tipo_documento_obj = doc_te_entry.get("tipoDocumentoProcesso") or doc_te_entry.get("tipoDocumento") or doc_te_entry

    # 4) Destinatários elegíveis do polo desejado (com candidatos condicionais, ex.: T -> P para CP)
    polos_tentados: List[str] = []
    for _p in [polo] + [str(p) for p in (polos_candidatos or [])]:
        _p = str(_p).strip().upper()
        if _p and _p not in polos_tentados:
            polos_tentados.append(_p)
    dest_lista: List[Dict[str, Any]] = []
    fallback_nao_elegivel: List[Dict[str, Any]] = []
    polo_usado = str(polo).upper()
    chave_polo = {"A": "ATIVO", "P": "PASSIVO", "T": "TERCEIROS"}.get(polo_usado, "PASSIVO")
    for polo_tentado in polos_tentados:
        res_dest = client.request_gateway(
            "GET",
            f"/pje-comum-api/api/comunicacoesprocessuais/{pid}/destinatarios",
            params={"pagina": 1, "tamanhoPagina": 50, "polos": polo_tentado},
        )
        if not res_dest.get("ok") or not res_dest.get("data"):
            continue
        dest_raw = res_dest["data"]
        chave_tentada = {"A": "ATIVO", "P": "PASSIVO", "T": "TERCEIROS"}.get(polo_tentado, "PASSIVO")
        if isinstance(dest_raw, dict):
            bloco_polo = dest_raw.get(chave_tentada) or dest_raw
            lista_tentada = bloco_polo.get("resultado") if isinstance(bloco_polo, dict) else []
        else:
            lista_tentada = dest_raw or []
        if not lista_tentada:
            continue
        if remover_endereco_invalido and exigir_endereco_sp:
            lista_elegivel = [d for d in lista_tentada if _destinatario_tem_endereco_valido(d, exigir_sp=True)]
            if lista_elegivel:
                dest_lista = lista_elegivel
                polo_usado = polo_tentado
                chave_polo = chave_tentada
                break
            if not fallback_nao_elegivel:
                fallback_nao_elegivel = lista_tentada
            continue
        dest_lista = lista_tentada
        polo_usado = polo_tentado
        chave_polo = chave_tentada
        break
    if not dest_lista and fallback_nao_elegivel:
        dest_lista = fallback_nao_elegivel
    if not dest_lista:
        raise RuntimeError(f"Nenhum destinatário encontrado no polo {polos_tentados} para processo {pid}")

    # Destinatários informados (ex.: sentença por contexto) substituem a seleção por polo.
    if destinatarios_alvo:
        alvos_norm = {_norm(a) for a in destinatarios_alvo if a and not isinstance(a, dict)}
        alvos_docs = set()
        alvos_ids = set()
        for alvo in destinatarios_alvo:
            if not isinstance(alvo, dict):
                continue
            for campo in ("idPessoa", "id"):
                try:
                    valor_id = int(alvo.get(campo) or 0)
                except Exception:
                    valor_id = 0
                if valor_id:
                    alvos_ids.add(valor_id)
            for campo in ("nome_oficial", "nome_identificado", "nome", "nomeParte"):
                valor = _norm(alvo.get(campo) or "")
                if valor:
                    alvos_norm.add(valor)
            for campo in ("documento", "documento_normalizado", "cpfCnpj", "cpfCnj"):
                valor_doc = _norm(alvo.get(campo) or "")
                if valor_doc:
                    alvos_docs.add(valor_doc)
                    alvos_norm.add(valor_doc)
        alvos_norm.discard("")

        def _destino_alvo(dest: Dict[str, Any]) -> bool:
            id_pessoa = dest.get("idPessoa") or (dest.get("pessoa") or {}).get("id")
            if id_pessoa and int(id_pessoa) in alvos_ids:
                return True
            nome_dest = _norm(dest.get("nome") or dest.get("nomeParte") or "")
            if nome_dest and nome_dest in alvos_norm:
                return True
            doc = _norm(dest.get("documento") or dest.get("cpfCnpj") or dest.get("cpfCnj") or "")
            if doc and any(a and a in doc for a in alvos_norm):
                return True
            docs_dest = {
                _norm(dest.get("documento") or ""),
                _norm((dest.get("parteProcessualResumo") or {}).get("numeroDocumentoPrincipal") or ""),
            }
            return bool(docs_dest & alvos_docs)

        dest_lista = [d for d in dest_lista if _destino_alvo(d)]
        if not dest_lista:
            raise RuntimeError(f"Nenhum destinatário informado encontrado no polo {polo_usado} para processo {pid}")

    alvos = dest_lista if (todos_polo or destinatarios_alvo) else dest_lista[:1]

    # 5) Papel signatário + usuário logado + template P + modelos HTML
    res_papel = client.request_gateway(
        "GET",
        f"/pje-comum-api/api/papelsignatarioexpediente/{cod_te}/",
        params={"idTarefa": 0},
    )
    papel_ident = "USUARIO"
    if res_papel.get("ok") and isinstance(res_papel.get("data"), list) and res_papel["data"]:
        papel_ident = res_papel["data"][0].get("nome") or res_papel["data"][0].get("identificador") or "USUARIO"
    usuario_logado = _obter_usuario_logado(client)

    res_param_p = client.request_gateway("GET", f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/P/parametros")
    estruturas_p = (res_param_p.get("data") or {}).get("estruturasDocumento") or []
    estrutura_p = next((e for e in estruturas_p if e.get("padraoFuncionalidade")), estruturas_p[0] if estruturas_p else {"id": 70})
    tmpl_p = _obter_template_completo(client, pid, "P", int(estrutura_p["id"]))
    topicos_base = [dict(t) for t in (tmpl_p.get("topicos") or []) if isinstance(t, dict)]
    if not topicos_base:
        topicos_base = _obter_topicos_template(client, pid, "P", int(estrutura_p["id"]))

    modelo_padrao, html_padrao_raw = resolver_modelo_e_corpo(
        client, trt_host, modelo_nome, pid, substituir_variaveis=True
    )
    html_padrao, n_subs = substituir_termos_html(html_padrao_raw, substituir_termos)

    def _aplicar_conteudo(html: str) -> str:
        if not conteudo_texto:
            return html
        com_marcador = _inserir_no_marcador_travessao(html, conteudo_texto)
        if com_marcador is not None:
            return com_marcador
        for marcador in ("##", "{conteudo}", "{CONTEUDO}", "%CONTEUDO%", "<!--CONTEUDO-->"):
            if marcador in html:
                return html.replace(marcador, conteudo_texto, 1)
        if "</body>" in html:
            return html.replace("</body>", conteudo_texto + "</body>", 1)
        return html + conteudo_texto

    html_padrao = _aplicar_conteudo(html_padrao)

    html_correios: Optional[str] = None
    modelo_correios_titulo: Optional[str] = None

    def _obter_html_correios() -> Tuple[str, str]:
        nonlocal html_correios, modelo_correios_titulo
        if html_correios is None and modelo_troca_correios:
            mod_c, raw_c = resolver_modelo_e_corpo(
                client, trt_host, modelo_troca_correios, pid, substituir_variaveis=True
            )
            html_correios, _ = substituir_termos_html(raw_c, substituir_termos)
            html_correios = _aplicar_conteudo(html_correios)
            modelo_correios_titulo = mod_c["titulo"]
        return (html_correios or html_padrao), (modelo_correios_titulo or modelo_padrao["titulo"])

    # Minutas temporárias já existentes (evita ARQ-516)
    res_minutas_pec = client.request_gateway(
        "GET",
        "/pje-comum-api/api/comunicacoesprocessuais/minutas/",
        params={"idProcesso": pid, "temporario": "true", "origemExpedientes": "PEC_MENU"},
    )
    minutas_existentes = res_minutas_pec.get("data") if (res_minutas_pec.get("ok") and isinstance(res_minutas_pec.get("data"), list)) else []

    tp_norm = _norm(tipo_prazo)
    if "sem" in tp_norm or str(cod_te).upper() == "M":
        codigo_tipo_prazo_base = "S"
    elif "corrid" in tp_norm:
        codigo_tipo_prazo_base = "X"
    elif "certa" in tp_norm:
        codigo_tipo_prazo_base = "C"
    else:
        codigo_tipo_prazo_base = "D"

    forcar_correios = bool(endereco_tipo and "correio" in _norm(endereco_tipo))
    forcar_trt = bool(endereco_tipo and _norm(endereco_tipo) == "trt")
    qtd_rep = max(1, int(repeticoes_destinatario or 1))
    minutas_usadas_idx: set = set()
    expedientes: List[Dict[str, Any]] = []
    destinatarios_resumo: List[str] = []
    meios_resumo: List[str] = []
    modelos_usados: List[str] = []
    qtd_correios_trocados = 0
    infojud_res: Dict[str, Any] = {"ativo": False, "enderecos_por_pessoa": {}, "itens_certidao": []}
    if infojud_auto and alvos:
        try:
            from .infojud_api import preparar_enderecos_infojud_para_destinatarios
            infojud_res = preparar_enderecos_infojud_para_destinatarios(driver_ou_client, client, alvos)
        except Exception as e_ij:
            logger.warning("[API_FLUXOS][INFOJUD] Falha na pré-consulta INFOJUD (mantendo fallback padrão): %s", e_ij)
            infojud_res = {"ativo": False, "enderecos_por_pessoa": {}, "itens_certidao": []}

    for dest in alvos:
        tipo_dest_obj = dest.get("tipoDestinatario") or {}
        id_tipo_dest = tipo_dest_obj.get("id") or dest.get("idTipoDestinatario") or (2 if polo_usado == "P" else 1)
        id_pessoa_dest = dest.get("idPessoa") or (dest.get("pessoa") or {}).get("id")
        hab_meio = str(bool(dest.get("habilitadaMeioExpedicao", dest.get("domicilioEletronico", True)))).lower()

        res_meios = client.request_gateway(
            "GET",
            f"/pje-comum-api/api/expedientesmeioexpedicao/{id_tipo_dest}/{cod_te}",
            params={
                "idPessoaDestinatario": id_pessoa_dest,
                "pessoaHabilitadaMeioExpedicao": hab_meio,
                "idProcesso": pid,
            },
        )
        if not res_meios.get("ok") or not isinstance(res_meios.get("data"), list) or not res_meios["data"]:
            raise RuntimeError(f"Erro em expedientesmeioexpedicao: {res_meios.get('error')}")

        meios_ordenados = sorted(
            res_meios["data"],
            key=lambda m: int(m.get("prioridade") or 0) if int(m.get("prioridade") or 0) > 0 else 999,
        )
        if forcar_correios:
            meio_obj = next((m for m in meios_ordenados if _meio_eh_correios(m)), None)
            if not meio_obj:
                raise LookupError(f"Meio Correios indisponível para destinatário {dest.get('nome') or id_pessoa_dest}")
        else:
            meio_obj = meios_ordenados[0]

        eh_correios = _meio_eh_correios(meio_obj)
        meio_inner = meio_obj.get("meioExpedicao") or {}
        cod_meio = str(meio_inner.get("codigo") or "").upper()
        eh_domicilio = bool(meio_inner.get("domicilioEletronico")) or cod_meio in ("J", "G") or "domicilio" in _norm(meio_inner.get("descricao") or "")
        tipo_exp_cod = str((meio_inner.get("tipoExpedicao") or {}).get("codigo") or "").upper()
        eh_fisico = (tipo_exp_cod == "F") or (cod_meio in ("M", "C"))

        if remover_endereco_invalido and eh_correios and not _destinatario_tem_endereco_valido(dest, exigir_sp=exigir_endereco_sp):
            logger.info("[API_FLUXOS] Destinatário Correios sem endereço válido (SP=%s) ignorado: %s", exigir_endereco_sp, dest.get("nome"))
            continue

        materias_lista = _obter_expedientes_materia(client, meio_obj["id"])
        materia_raw = next((mt for mt in materias_lista if mt.get("expedienteMateriaPadrao")), materias_lista[0])
        if eh_domicilio and meio_obj.get("idConfiguracaoExpedicaoSistemaExterno") is not None:
            materia_obj = dict(materia_raw)
            eme = dict(materia_obj.get("expedienteMeioExpedicao") or {})
            eme["idConfiguracaoExpedicaoSistemaExterno"] = meio_obj["idConfiguracaoExpedicaoSistemaExterno"]
            if meio_obj.get("prioridade") is not None:
                eme["prioridade"] = meio_obj["prioridade"]
            materia_obj["expedienteMeioExpedicao"] = eme
        else:
            materia_obj = materia_raw

        sem_prazo_efetivo = (
            codigo_tipo_prazo_base == "S"
            or (materia_obj.get("tipoPrazo") == "SEM_PRAZO" and bool(materia_obj.get("bloqueiaPrazo")))
        )
        codigo_tipo_prazo = "S" if sem_prazo_efetivo else codigo_tipo_prazo_base
        mult_auto = int(dest.get("prazoExpedienteAutomatico") or 1)
        prazo_legal = 0 if sem_prazo_efetivo else int(prazo) * (mult_auto if mult_auto > 0 else 1)

        if trocar_modelo and modelo_troca_correios and eh_correios:
            html_final, titulo_modelo_usado = _obter_html_correios()
            qtd_correios_trocados += 1
        else:
            html_final, titulo_modelo_usado = html_padrao, modelo_padrao["titulo"]

        end_trt_cache = _resolver_endereco_trt(client, proc_data, id_pessoa_dest) if (eh_fisico and forcar_trt) else None

        ends_infojud_dest = (
            infojud_res["enderecos_por_pessoa"].get(int(id_pessoa_dest))
            if (eh_fisico and infojud_res.get("ativo") and id_pessoa_dest and int(id_pessoa_dest) in infojud_res.get("enderecos_por_pessoa", {}))
            else None
        )
        if ends_infojud_dest is not None:
            enderecos_iter = list(ends_infojud_dest)
        elif forcar_trt and end_trt_cache:
            enderecos_iter = [end_trt_cache] * qtd_rep
        else:
            enderecos_iter = [dest.get("endereco")] * qtd_rep

        for end_iter_item in enderecos_iter:
            minuta_match = None
            for idx_m, m_ex in enumerate(minutas_existentes):
                if idx_m in minutas_usadas_idx:
                    continue
                epp_ex = m_ex.get("expedienteParteProcessual") or {}
                id_pes_ex = (epp_ex.get("pessoaParte") or {}).get("id")
                if id_pes_ex == id_pessoa_dest and (m_ex.get("tipoDocumento") or {}).get("id") == tipo_documento_obj.get("id"):
                    minuta_match = m_ex
                    minutas_usadas_idx.add(idx_m)
                    break

            doc_min_base = dict((minuta_match or {}).get("documentoMinuta") or {})
            tops_src = doc_min_base.get("topicos") or topicos_base
            topicos_p = [dict(t) for t in tops_src]
            for t in topicos_p:
                if not t.get("somenteLeitura") and t.get("conteudo") is None:
                    t["conteudo"] = ""
            alvo_topico_p = next((t for t in topicos_p if not t.get("somenteLeitura")), topicos_p[0])
            alvo_topico_p["conteudo"] = html_final
            alvo_topico_p["dataModificacao"] = _iso_utc_agora()

            doc_minuta: Dict[str, Any] = dict(doc_min_base)
            doc_minuta["topicos"] = topicos_p
            if tmpl_p.get("conteudoCabecalho") and not doc_minuta.get("conteudoCabecalho"):
                doc_minuta["conteudoCabecalho"] = tmpl_p["conteudoCabecalho"]

            doc_pdf_base = dict((minuta_match or {}).get("documentoProcessualPDF") or {
                "idProcesso": int(pid),
                "tipoArquivo": "HTML",
                "sigiloso": bool(sigilo),
                "anexos": [],
                "responder": True,
                "numComentariosNaoLidos": 0,
                "estruturaDocumento": estrutura_p,
            })
            doc_pdf_base.update({
                "idTipoDocumento": int(tipo_documento_obj["id"]),
                "idTipo": int(tipo_documento_obj["id"]),
                "codigoTipoDocumento": tipo_documento_obj.get("codigoDocumento"),
                "tipo": tipo_documento_obj.get("nomeTipoProcessoDocumento", subtipo),
                "titulo": tipo_documento_obj.get("nomeTipoProcessoDocumento", subtipo),
                "sigiloso": bool(sigilo),
            })

            resumo_parte = dest.get("parteProcessualResumo") or {}
            pessoa_parte: Dict[str, Any] = {"id": id_pessoa_dest or 0}
            if dest.get("documento"):
                pessoa_parte["documentoIdentificacaoPrincipal"] = dest["documento"]

            expediente_parte: Dict[str, Any] = {
                "codigoTipoPrazo": codigo_tipo_prazo,
                "fechado": False,
                "nomeParte": dest.get("nome") or dest.get("nomeParte") or "",
                "prazoLegal": prazo_legal,
                "prazoExpedienteAutomatico": mult_auto,
                "pessoaParte": pessoa_parte,
                "idDestinatarioExpedienteDomicilioEletronico": int(dest.get("idDestinatarioExpedienteDomicilioEletronico") or 0) if eh_domicilio else -1,
                "idDestinatarioExpedienteCorreiosEcarta": -1 if cod_meio == "C" else 0,
            }
            if eh_domicilio and meio_obj.get("idConfiguracaoExpedicaoSistemaExterno") is not None:
                expediente_parte["idConfiguracaoExpedicaoSistemaExterno"] = meio_obj["idConfiguracaoExpedicaoSistemaExterno"]

            id_parte_proc = resumo_parte.get("idProcessoParte") or dest.get("idParteProcesso") or dest.get("id")
            if id_parte_proc is not None:
                expediente_parte["idParteProcessual"] = id_parte_proc
            if eh_fisico and end_iter_item:
                expediente_parte["endereco"] = end_iter_item
            if dest.get("email"):
                expediente_parte["email"] = dest["email"]
            if dest.get("nomeFantasia"):
                expediente_parte["nomeFantasia"] = dest["nomeFantasia"]
            if dest.get("procuradoria"):
                expediente_parte["procuradoria"] = dest["procuradoria"]

            if minuta_match and isinstance(minuta_match.get("expedienteParteProcessual"), dict):
                epp_ant = minuta_match["expedienteParteProcessual"]
                if epp_ant.get("idProcessoParteExpediente"):
                    expediente_parte["idProcessoParteExpediente"] = epp_ant["idProcessoParteExpediente"]
                if eh_fisico and epp_ant.get("idProcessoParteExpedienteEndereco"):
                    expediente_parte["idProcessoParteExpedienteEndereco"] = epp_ant["idProcessoParteExpedienteEndereco"]

            expediente: Dict[str, Any] = {
                "processo": {"id": int(pid)},
                "enviadoParaCentralPje2": False,
                "tipoDocumento": tipo_documento_obj,
                "temporario": True,
                "origemExpediente": "PEC_MENU",
                "expedienteMateria": materia_obj,
                "urgencia": False,
                "papelAssinatura": {"identificador": papel_ident},
                "impresso": False,
                "expedienteParteProcessual": expediente_parte,
                "documentoProcessualPDF": doc_pdf_base,
                "documentoMinuta": doc_minuta,
                "anexosPdf": (minuta_match or {}).get("anexosPdf") or [],
            }
            if minuta_match and minuta_match.get("id") is not None:
                expediente["id"] = minuta_match["id"]
            if usuario_logado:
                expediente["usuarioAssinatura"] = usuario_logado

            expedientes.append(expediente)
            destinatarios_resumo.append(expediente_parte.get("nomeParte") or "")
            meios_resumo.append((meio_obj.get("meioExpedicao") or {}).get("descricao") or "")
            modelos_usados.append(titulo_modelo_usado)

    if not expedientes:
        raise RuntimeError(f"Nenhum expediente elegível após filtros para processo {pid}")

    origin = f"https://{trt_host}"
    res_post = client.request_gateway(
        "POST",
        "/pje-comum-api/api/comunicacoesprocessuais",
        json_data={"expedientes": expedientes},
        headers={
            "Content-Type": "application/json",
            "Origin": origin,
            "Referer": f"{origin}/pjekz/processo/{pid}/comunicacoesprocessuais/minutas",
            "X-Grau-Instancia": "1",
        },
        timeout=25,
    )
    if not res_post.get("ok"):
        raise RuntimeError(
            f"Erro em POST /comunicacoesprocessuais (HTTP {res_post.get('status')}): {res_post.get('error')}"
        )

    certidao_infojud_res = None
    if infojud_res.get("ativo") and infojud_res.get("itens_certidao"):
        try:
            from .infojud_api import anexar_certidao_infojud_api
            certidao_infojud_res = anexar_certidao_infojud_api(client, pid, infojud_res["itens_certidao"])
        except Exception as e_cert:
            logger.warning("[API_FLUXOS][INFOJUD] Falha ao juntar certidão INFOJUD via API: %s", e_cert)

    return {
        "ok": True,
        "status": res_post.get("status"),
        "id_processo": pid,
        "quantidade": len(expedientes),
        "destinatario": ", ".join(d for d in destinatarios_resumo if d),
        "meio": ", ".join(dict.fromkeys(m for m in meios_resumo if m)),
        "modelo": ", ".join(dict.fromkeys(m for m in modelos_usados if m)),
        "trocas_correios": qtd_correios_trocados,
        "substituicoes": n_subs,
        "tamanho_html": len(html_padrao),
        "infojud_ativo": bool(infojud_res.get("ativo")),
        "certidao_infojud": certidao_infojud_res,
    }


def pec_ord_api(
    driver: Any,
    *,
    id_processo: Optional[str] = None,
    substituir_termos: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Wrapper de teste para pec_ord (Notificação inicial / modelo 'zordd' com substituição de termos)."""
    subs = substituir_termos or {
        "DESTINATÁRIO:": "DESTINATÁRIO (teste API pura):",
    }
    return comunicacao_judicial_api(
        driver,
        id_processo=id_processo,
        tipo_expediente="Notificação inicial",
        subtipo="Notificação",
        modelo_nome="zordd",
        prazo=5,
        polo="P",
        substituir_termos=subs,
        sigilo=False,
    )


# ============================================================================
# 4. SIGILO E VISIBILIDADE EM LOTE (MANDADO ARGOS + ATO_ VISIBILIDADE AUTOR)
# ============================================================================

def aplicar_sigilo_api(
    driver: Any,
    ids_documentos: List[Any],
    *,
    id_processo: Optional[str] = None,
) -> Dict[str, Any]:
    """Aplica sigilo em lote via POST /documentos/0/sigilo."""
    pid = _extrair_id_processo(driver, id_processo)
    if not pid:
        raise ValueError("id_processo não identificado")
    docs_int = [int(d) for d in (ids_documentos or []) if d]
    if not docs_int:
        return {"ok": True, "quantidade": 0}
    client, _ = _criar_client(driver)
    res = client.request_gateway(
        "POST",
        f"/pje-comum-api/api/processos/id/{pid}/documentos/0/sigilo",
        json_data=docs_int,
        headers={"Content-Type": "application/json"},
    )
    if not res.get("ok"):
        raise RuntimeError(f"Erro ao aplicar sigilo em {docs_int}: {res.get('error')}")
    return {"ok": True, "status": res.get("status"), "ids": docs_int, "quantidade": len(docs_int)}


def remover_sigilo_api(
    driver: Any,
    ids_documentos: List[Any],
    *,
    id_processo: Optional[str] = None,
) -> Dict[str, Any]:
    """Remove sigilo em lote via PATCH /documentos/0/sigilo."""
    pid = _extrair_id_processo(driver, id_processo)
    if not pid:
        raise ValueError("id_processo não identificado")
    docs_int = [int(d) for d in (ids_documentos or []) if d]
    if not docs_int:
        return {"ok": True, "quantidade": 0}
    client, _ = _criar_client(driver)
    res = client.request_gateway(
        "PATCH",
        f"/pje-comum-api/api/processos/id/{pid}/documentos/0/sigilo",
        json_data=docs_int,
        headers={"Content-Type": "application/json"},
    )
    if not res.get("ok"):
        raise RuntimeError(f"Erro ao remover sigilo em {docs_int}: {res.get('error')}")
    return {"ok": True, "status": res.get("status"), "ids": docs_int, "quantidade": len(docs_int)}


def atribuir_visibilidade_sigilo_api(
    driver: Any,
    ids_documentos: List[Any],
    *,
    id_processo: Optional[str] = None,
    ids_pessoas: Optional[List[Any]] = None,
    polo: str = "ATIVO",
    visibilidade: bool = True,
) -> Dict[str, Any]:
    """Atribui/remove visibilidade de documentos sigilosos em lote via API.

    Se `ids_pessoas` não for informado, consulta GET /partes e aplica a todas as
    partes (e representantes) do `polo` especificado (padrão: 'ATIVO').
    """
    pid = _extrair_id_processo(driver, id_processo)
    if not pid:
        raise ValueError("id_processo não identificado")
    docs_int = [int(d) for d in (ids_documentos or []) if d]
    if not docs_int:
        return {"ok": True, "registros": 0}
    client, _ = _criar_client(driver)

    pessoas_int: List[int] = [int(p) for p in (ids_pessoas or []) if p]
    if not pessoas_int:
        partes_raw = client.partes(pid) or {}
        lista_polo = partes_raw.get(str(polo).upper()) or []
        vistos = set()
        for p in lista_polo:
            idp = p.get("idPessoa") or p.get("id")
            if idp and int(idp) not in vistos:
                vistos.add(int(idp))
                pessoas_int.append(int(idp))
            for rep in (p.get("representantes") or []):
                idr = rep.get("idPessoa") or rep.get("id")
                if idr and int(idr) not in vistos:
                    vistos.add(int(idr))
                    pessoas_int.append(int(idr))
    if not pessoas_int:
        raise RuntimeError(f"Nenhuma pessoa encontrada no polo {polo} para processo {pid}")

    payload = [
        {
            "terceiro": False,
            "visibilidade": bool(visibilidade),
            "idPessoa": id_p,
            "idDocumento": id_d,
        }
        for id_d in docs_int
        for id_p in pessoas_int
    ]
    res = client.request_gateway(
        "POST",
        f"/pje-comum-api/api/processos/id/{pid}/documentos/0/sigilo/0/visibilidadesigilo",
        params={"apenasPessoaComParteENaoParte": "false", "armazenarHistorico": "true"},
        json_data=payload,
        headers={"Content-Type": "application/json"},
    )
    if not res.get("ok"):
        raise RuntimeError(f"Erro ao atribuir visibilidade: {res.get('error')}")
    return {
        "ok": True,
        "status": res.get("status"),
        "ids_documentos": docs_int,
        "ids_pessoas": pessoas_int,
        "registros": len(payload),
    }


# ============================================================================
# 5. SOBRESTAMENTO PRAZO (PUT /tarefas/333/ + POST /sobrestamentos/prazo)
# ============================================================================

def _somar_meses_utc(base: datetime, meses: int) -> datetime:
    """Soma `meses` calendário preservando hora UTC e ajustando último dia do mês."""
    import calendar
    total_meses = (base.month - 1) + int(meses)
    ano = base.year + total_meses // 12
    mes = (total_meses % 12) + 1
    ultimo_dia = calendar.monthrange(ano, mes)[1]
    dia = min(base.day, ultimo_dia)
    return base.replace(year=ano, month=mes, day=dia)


def sobrestar_prazo_api(
    driver: Any,
    prazo_meses: int,
    *,
    id_processo: Optional[str] = None,
) -> Dict[str, Any]:
    """Define prazo de sobrestamento na tarefa 333 (aguardandofinal) 100% via API."""
    pid = _extrair_id_processo(driver, id_processo)
    if not pid:
        raise ValueError("id_processo não identificado")
    meses = int(prazo_meses)
    if meses <= 0:
        raise ValueError(f"prazo_meses inválido: {prazo_meses}")

    client, trt_host = _criar_client(driver)
    origin = f"https://{trt_host}"
    referer_sob = f"{origin}/pjekz/processo/{pid}/tarefa/333/sobrestamento/aguardandofinal"
    headers_json = {
        "Content-Type": "application/json",
        "Origin": origin,
        "Referer": referer_sob,
        "X-Grau-Instancia": "1",
    }

    # 1) Confirma tarefa atual do processo
    res_tar = client.request_gateway(
        "GET",
        f"/pje-comum-api/api/processos/id/{pid}/tarefas",
        params={"maisRecente": "true"},
    )
    if not res_tar.get("ok") or not isinstance(res_tar.get("data"), list) or not res_tar["data"]:
        raise RuntimeError(f"Erro ao obter tarefa atual do processo {pid}: {res_tar.get('error')}")

    tarefa_atual = res_tar["data"][0]
    id_tarefa = tarefa_atual.get("idTarefa")
    nome_tarefa = str(tarefa_atual.get("nomeTarefa") or "")
    nome_norm = _norm(nome_tarefa)

    if "aguardando prazo" in nome_norm:
        return {"ok": True, "ja_aguardando_prazo": True, "id_processo": pid, "tarefa_atual": nome_tarefa}

    if id_tarefa != 333 and "aguardando final" not in nome_norm and "sobrestamento" not in nome_norm:
        return {"ok": True, "fora_sobrestamento": True, "id_processo": pid, "tarefa_atual": nome_tarefa}

    # 2) Obtém idEventoSobrestamento ativo
    res_sob = client.request_gateway(
        "GET",
        f"/pje-comum-api/api/processos/id/{pid}/sobrestamentos",
    )
    if not res_sob.get("ok") or not isinstance(res_sob.get("data"), list) or not res_sob["data"]:
        raise RuntimeError(f"Erro ao listar sobrestamentos do processo {pid}: {res_sob.get('error')}")

    sob_ativo = next(
        (s for s in res_sob["data"] if isinstance(s, dict) and s.get("idEventoSobrestamento")),
        None,
    )
    if not sob_ativo:
        raise RuntimeError(f"Sobrestamento sem idEventoSobrestamento para processo {pid}")

    id_evento = int(sob_ativo["idEventoSobrestamento"])

    # 3) Lock/abertura da tarefa 333 (mesmo fluxo do Angular antes do POST)
    res_put = client.request_gateway(
        "PUT",
        f"/pje-comum-api/api/processos/id/{pid}/tarefas/333/",
        json_data={"idProcesso": int(pid)},
        headers=headers_json,
    )
    if not res_put.get("ok"):
        raise RuntimeError(f"Erro em PUT /tarefas/333/ (HTTP {res_put.get('status')}): {res_put.get('error')}")

    # 4) Define prazo de expiração em UTC (mesmo formato ISO capturado no probe)
    expira_utc = _somar_meses_utc(datetime.now(timezone.utc), meses)
    prazo_iso = expira_utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{expira_utc.microsecond // 1000:03d}Z"

    res_post = client.request_gateway(
        "POST",
        f"/pje-comum-api/api/processos/id/{pid}/sobrestamentos/prazo",
        json_data={
            "idProcesso": int(pid),
            "idEventoSobrestamento": id_evento,
            "prazoExpiracao": prazo_iso,
        },
        headers=headers_json,
    )
    if not res_post.get("ok"):
        raise RuntimeError(
            f"Erro em POST /sobrestamentos/prazo (HTTP {res_post.get('status')}): {res_post.get('error')}"
        )

    return {
        "ok": True,
        "status": res_post.get("status"),
        "id_processo": pid,
        "id_evento": id_evento,
        "prazo_meses": meses,
        "prazo_expiracao": prazo_iso,
    }


# ============================================================================
# 6. FECHAMENTO DE EXPEDIENTES (PATCH /expedientes/fechamentos)
# ============================================================================

def fechar_expedientes_api(
    driver: Any,
    ids_expedientes: List[Any],
    *,
    id_processo: Optional[str] = None,
) -> Dict[str, Any]:
    """Fecha um ou mais expedientes abertos via PATCH /processos/id/{pid}/expedientes/fechamentos."""
    pid = _extrair_id_processo(driver, id_processo)
    if not pid:
        raise ValueError("id_processo não identificado")
    ids_int = [int(i) for i in (ids_expedientes or []) if i]
    if not ids_int:
        return {"ok": True, "id_processo": pid, "fechados": [], "quantidade": 0}

    client, trt_host = _criar_client(driver)
    origin = f"https://{trt_host}"
    res = client.request_gateway(
        "PATCH",
        f"/pje-comum-api/api/processos/id/{pid}/expedientes/fechamentos",
        json_data=ids_int,
        headers={
            "Content-Type": "application/json",
            "Origin": origin,
            "Referer": f"{origin}/pjekz/processo/{pid}/detalhe",
            "X-Grau-Instancia": "1",
        },
        timeout=20,
    )
    if not res.get("ok"):
        raise RuntimeError(
            f"Erro em PATCH /expedientes/fechamentos (HTTP {res.get('status')}): {res.get('error')}"
        )
    return {
        "ok": True,
        "status": res.get("status"),
        "id_processo": pid,
        "fechados": ids_int,
        "quantidade": len(ids_int),
    }


def atualizar_timeline_parcial(driver: Any) -> bool:
    """Recarrega apenas a timeline do PJe (sem F5 na página toda) para refletir mutações API."""
    try:
        from Fix.core import _executar_js
        ok = _executar_js(
            driver,
            """
            const btn =
                document.querySelector('button[aria-label*="Recarregar linha do tempo" i]') ||
                document.querySelector('button[mattooltip*="Recarregar linha do tempo" i]');
            if (btn) { btn.click(); return 'btn'; }
            const tl = document.querySelector('pje-timeline');
            if (tl && tl.__ngContext__) {
                for (const item of tl.__ngContext__) {
                    if (item && typeof item === 'object' && typeof item.atualizarDados === 'function') {
                        item.atualizarDados();
                        return 'ng';
                    }
                }
            }
            return '';
            """,
        )
        return bool(ok)
    except Exception:
        return False
