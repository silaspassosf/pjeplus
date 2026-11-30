"""
atos/api_fluxos.py — Protótipo de camada API-pura (sem DOM/CKEditor) para:
  1. anex_  (juntada de minuta via /documentos/minuta/A/*)
  2. ato_   (CLS-API + /documentos/minuta/M/* + /intimacoes/ + /lancadormovimentos/)
  3. pec_   (comunicação processual via POST /comunicacoesprocessuais)

Todos os fluxos operam sem assinatura (somente gravação de minuta/expediente temporário)
e usam substituição de variáveis server-side em /modelosdocumentos/modelos/{id}/corpo.
"""

from __future__ import annotations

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

# Cache por host da árvore de modelos (GET /modelosdocumentos/pastas/raiz)
_CACHE_MODELOS: Dict[str, List[Dict[str, Any]]] = {}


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


def _criar_client(driver: Any):
    from Fix.variaveis import PjeApiClient, session_from_driver

    sess, trt_host = session_from_driver(driver)
    if not sess or not trt_host:
        raise RuntimeError("Sessão HTTP do PJe indisponível no driver")
    return PjeApiClient(sess, trt_host), trt_host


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


def buscar_modelo_por_nome(client: Any, trt_host: str, nome_modelo: str) -> Dict[str, Any]:
    """Localiza o modelo na árvore /modelosdocumentos/pastas/raiz (com cache por sessão)."""
    if trt_host not in _CACHE_MODELOS:
        res = client.request_gateway("GET", "/pje-comum-api/api/modelosdocumentos/pastas/raiz", timeout=20)
        if not res.get("ok") or not res.get("data"):
            raise RuntimeError(f"Falha ao obter árvore de modelos: {res.get('error')}")
        lista: List[Dict[str, Any]] = []
        _achatar_modelos(res["data"], lista)
        _CACHE_MODELOS[trt_host] = lista
        logger.info("[API_FLUXOS] Árvore de modelos carregada: %d modelos", len(lista))

    alvo = _norm(nome_modelo)
    modelos = _CACHE_MODELOS[trt_host]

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

    raise LookupError(f"Modelo '{nome_modelo}' não encontrado na árvore ({len(modelos)} modelos)")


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


def _obter_usuario_logado(client: Any) -> Optional[Dict[str, Any]]:
    """Obtém {id, nome, login} do usuário autenticado via pje-seguranca (sem gerar 500)."""
    res = client.request_gateway("GET", "/pje-seguranca/api/token/usuario", timeout=10)
    if res.get("ok") and isinstance(res.get("data"), dict):
        d = res["data"]
        uid = d.get("id") or d.get("idUsuario")
        if uid:
            return {
                "id": int(uid),
                "nome": d.get("nome") or d.get("nomeUsuario") or "",
                "login": d.get("login") or d.get("cpf") or "",
            }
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
    driver: Any,
    *,
    id_processo: Optional[str] = None,
    tipo_doc: str = "Certidão",
    titulo: str = "Certidão",
    modelo_nome: str,
    substituir_termos: Optional[Dict[str, str]] = None,
    sigilo: bool = False,
) -> Dict[str, Any]:
    """Cria e salva uma minuta de juntada (codTipoMinuta='A') 100% via API (sem assinar)."""
    pid = _extrair_id_processo(driver, id_processo)
    if not pid:
        raise ValueError("id_processo não identificado")
    client, trt_host = _criar_client(driver)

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
    modelo = buscar_modelo_por_nome(client, trt_host, modelo_nome)
    html_modelo = obter_corpo_modelo(client, modelo["id"], pid, substituir_variaveis=True)
    html_final, n_subs = substituir_termos_html(html_modelo, substituir_termos)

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
    alvo_topico = next((t for t in topicos if not t.get("somenteLeitura")), topicos[0])
    alvo_topico["conteudo"] = html_final
    alvo_topico["dataModificacao"] = _iso_utc_agora()
    put_payload: Dict[str, Any] = {"topicos": topicos}
    if res_meta["data"].get("version") is not None:
        put_payload["version"] = res_meta["data"]["version"]
    if res_meta["data"].get("md5"):
        put_payload["md5"] = res_meta["data"]["md5"]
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

def _cls_api_puro(
    driver: Any,
    client: Any,
    id_processo: str,
    conclusao_tipo: str,
    conclusao_api: Optional[str] = None,
) -> int:
    """Leva o processo até a tarefa de minutar (Despacho/Decisão/Sentença) usando só HTTP.

    Suporta transição direta de Prazos Vencidos (511), Análise (500), Sobrestamento (333)
    e qualquer outra tarefa com rota até Conclusão ao magistrado (502).
    """
    from atos.judicial_api import (
        _ApiTarefas,
        TAREFA_ANALISE,
        TAREFA_CONCLUSAO,
        TAREFAS_MINUTAR,
        TRANSICAO_ANALISE,
        TRANSICAO_CONCLUSAO,
        resolver_tipo_conclusao,
        _achar_transicao,
    )

    api = _ApiTarefas(driver, int(id_processo))
    tarefa = api.tarefa_atual()
    if not tarefa or not isinstance(tarefa.get("idTarefa"), int):
        raise RuntimeError(f"Não foi possível obter tarefa atual do processo {id_processo}")

    id_tarefa = int(tarefa["idTarefa"])
    nome_tarefa = tarefa.get("nomeTarefa", "")

    if id_tarefa in TAREFAS_MINUTAR:
        logger.info("[ATO-API] Já está em tarefa de minutar: %s (%s)", id_tarefa, nome_tarefa)
    else:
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

    # Desbloqueia/reserva a tarefa (PUT /processos/id/{id}/tarefas/{idTarefa}/)
    client.request_gateway(
        "PUT",
        f"/pje-comum-api/api/processos/id/{id_processo}/tarefas/{id_tarefa}/",
        json_data={"idProcesso": int(id_processo)},
        headers={"Content-Type": "application/json"},
    )
    return id_tarefa


def ato_judicial_api(
    driver: Any,
    *,
    id_processo: Optional[str] = None,
    conclusao_tipo: str = "Decisão Geral",
    conclusao_api: Optional[str] = None,
    modelo_nome: str,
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
) -> Dict[str, Any]:
    """Executa fluxo completo de ato judicial (minuta M + intimações + movimento) 100% via API (sem assinar)."""
    pid = _extrair_id_processo(driver, id_processo)
    if not pid:
        raise ValueError("id_processo não identificado")
    client, trt_host = _criar_client(driver)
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
    id_tarefa = _cls_api_puro(driver, client, pid, conclusao_tipo, conclusao_api=conclusao_api)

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
    modelo = buscar_modelo_por_nome(client, trt_host, modelo_nome)
    html_modelo = obter_corpo_modelo(client, modelo["id"], pid, substituir_variaveis=True)
    html_final, n_subs = substituir_termos_html(html_modelo, substituir_termos)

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
    alvo_topico = next((t for t in topicos if not t.get("somenteLeitura")), topicos[0])
    alvo_topico["conteudo"] = html_final
    alvo_topico["dataModificacao"] = _iso_utc_agora()
    put_payload_m: Dict[str, Any] = {"topicos": topicos}
    if res_meta["data"].get("version") is not None:
        put_payload_m["version"] = res_meta["data"]["version"]
    if res_meta["data"].get("md5"):
        put_payload_m["md5"] = res_meta["data"]["md5"]
    res_put = client.request_gateway(
        "PUT",
        f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/{id_doc}",
        json_data=put_payload_m,
        headers={"Content-Type": "application/json"},
    )
    if not res_put.get("ok"):
        raise RuntimeError(f"Erro em PUT minuta/{id_doc}: {res_put.get('error')}")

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
            if intimar is False:
                item["marcado"] = False
            elif perito:
                item["marcado"] = (id_tipo_d == 7) or (item.get("parte") is False)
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
                item["marcado"] = marcar_este
            elif marcar_primeiro_destinatario:
                item["marcado"] = idx == 0

            if prazo_int is not None and item.get("marcado"):
                item["prazo"] = prazo_int

        res_int_post = client.request_gateway(
            "POST",
            f"/pje-comum-api/api/processos/id/{pid}/documentos/{id_doc}/intimacoes/",
            json_data=int_data,
            headers={"Content-Type": "application/json"},
        )
        intimacoes_salvas = bool(res_int_post.get("ok"))

    # 7) Lançar movimento (ex.: '50071' ou '11010')
    movimento_lancado = None
    if movimento:
        m_cod = re.search(r"(\d+)", str(movimento))
        if m_cod:
            cod_mov = int(m_cod.group(1))
            res_def = client.request_gateway(
                "POST",
                "/pje-comum-api/api/definicaomovimentos",
                params={"agrupamento": "false"},
                json_data=[cod_mov],
                headers={"Content-Type": "application/json"},
            )
            id_mov = cod_mov
            if res_def.get("ok") and isinstance(res_def.get("data"), list) and res_def["data"]:
                id_mov = int(res_def["data"][0].get("id", cod_mov))
            res_mov = client.request_gateway(
                "POST",
                f"/pje-comum-api/api/lancadormovimentos/{pid}",
                json_data={
                    "idProcessoDocumento": int(id_doc),
                    "assinar": True,
                    "movimentos": [{"id": id_mov}],
                },
                headers={"Content-Type": "application/json"},
            )
            if not res_mov.get("ok"):
                raise RuntimeError(f"Erro ao lançar movimento {cod_mov}: {res_mov.get('error')}")
            movimento_lancado = res_mov.get("data")

    # 8) Visibilidade ao polo ativo (quando sigiloso + atribuir_visibilidade_autor=True)
    visibilidade_autor_ok = False
    if atribuir_visibilidade_autor and sigilo_bool:
        atribuir_visibilidade_sigilo_api(driver, [id_doc], id_processo=pid, polo="ATIVO", visibilidade=True)
        visibilidade_autor_ok = True

    return {
        "ok": True,
        "id_processo": pid,
        "id_tarefa": id_tarefa,
        "id_documento": id_doc,
        "modelo": modelo["titulo"],
        "intimacoes_salvas": intimacoes_salvas,
        "movimento_lancado": movimento_lancado,
        "visibilidade_autor": visibilidade_autor_ok,
        "substituicoes": n_subs,
    }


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


def _destinatario_tem_endereco_valido(dest: Dict[str, Any]) -> bool:
    """Verifica se o destinatário possui endereço válido preenchido."""
    if dest.get("enderecoDesconhecido") is True:
        return False
    end = dest.get("endereco")
    if isinstance(end, dict):
        return bool(end.get("id") or end.get("cep") or end.get("logradouro"))
    return bool(end)


def comunicacao_judicial_api(
    driver: Any,
    *,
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
    tipo_prazo: str = "dias uteis",
) -> Dict[str, Any]:
    """Cria minuta(s) de comunicação processual (temporario=True, sem assinar) 100% via API.

    Suporta múltiplos destinatários do polo (`todos_polo=True`), seleção de meio
    Correios (`endereco_tipo='correios'`), descarte de endereço inválido e troca
    automática de modelo para linhas de Correios (`trocar_modelo=True`).
    """
    pid = _extrair_id_processo(driver, id_processo)
    if not pid:
        raise ValueError("id_processo não identificado")
    client, trt_host = _criar_client(driver)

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

    # 4) Destinatários elegíveis do polo desejado
    res_dest = client.request_gateway(
        "GET",
        f"/pje-comum-api/api/comunicacoesprocessuais/{pid}/destinatarios",
        params={"pagina": 1, "tamanhoPagina": 50, "polos": polo},
    )
    if not res_dest.get("ok") or not res_dest.get("data"):
        raise RuntimeError(f"Erro em destinatarios: {res_dest.get('error')}")
    dest_raw = res_dest["data"]
    chave_polo = {"A": "ATIVO", "P": "PASSIVO", "T": "TERCEIROS"}.get(str(polo).upper(), "PASSIVO")
    if isinstance(dest_raw, dict):
        bloco_polo = dest_raw.get(chave_polo) or dest_raw
        dest_lista = bloco_polo.get("resultado") if isinstance(bloco_polo, dict) else []
    else:
        dest_lista = dest_raw or []
    if not dest_lista:
        raise RuntimeError(f"Nenhum destinatário encontrado no polo {polo} ({chave_polo}) para processo {pid}")

    alvos = dest_lista if todos_polo else dest_lista[:1]

    # 5) Papel signatário + usuário logado + template P + modelos HTML
    res_papel = client.request_gateway(
        "GET",
        f"/pje-comum-api/api/papelsignatarioexpediente/{cod_te}/",
        params={"idTarefa": 0},
    )
    papel_ident = "USUARIO"
    if res_papel.get("ok") and isinstance(res_papel.get("data"), list) and res_papel["data"]:
        papel_ident = res_papel["data"][0].get("identificador") or "USUARIO"
    usuario_logado = _obter_usuario_logado(client)

    res_param_p = client.request_gateway("GET", f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/P/parametros")
    estruturas_p = (res_param_p.get("data") or {}).get("estruturasDocumento") or []
    estrutura_p = next((e for e in estruturas_p if e.get("padraoFuncionalidade")), estruturas_p[0] if estruturas_p else {"id": 70})
    tmpl_p = _obter_template_completo(client, pid, "P", int(estrutura_p["id"]))
    topicos_base = [dict(t) for t in (tmpl_p.get("topicos") or []) if isinstance(t, dict)]
    if not topicos_base:
        topicos_base = _obter_topicos_template(client, pid, "P", int(estrutura_p["id"]))

    modelo_padrao = buscar_modelo_por_nome(client, trt_host, modelo_nome)
    html_padrao_raw = obter_corpo_modelo(client, modelo_padrao["id"], pid, substituir_variaveis=True)
    html_padrao, n_subs = substituir_termos_html(html_padrao_raw, substituir_termos)

    html_correios: Optional[str] = None
    modelo_correios_titulo: Optional[str] = None

    def _obter_html_correios() -> Tuple[str, str]:
        nonlocal html_correios, modelo_correios_titulo
        if html_correios is None and modelo_troca_correios:
            mod_c = buscar_modelo_por_nome(client, trt_host, modelo_troca_correios)
            raw_c = obter_corpo_modelo(client, mod_c["id"], pid, substituir_variaveis=True)
            html_correios, _ = substituir_termos_html(raw_c, substituir_termos)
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
    if "sem" in tp_norm:
        codigo_tipo_prazo = "S"
    elif "corrid" in tp_norm:
        codigo_tipo_prazo = "C"
    else:
        codigo_tipo_prazo = "D"

    forcar_correios = bool(endereco_tipo and "correio" in _norm(endereco_tipo))
    expedientes: List[Dict[str, Any]] = []
    destinatarios_resumo: List[str] = []
    meios_resumo: List[str] = []
    modelos_usados: List[str] = []
    qtd_correios_trocados = 0

    for dest in alvos:
        tipo_dest_obj = dest.get("tipoDestinatario") or {}
        id_tipo_dest = tipo_dest_obj.get("id") or dest.get("idTipoDestinatario") or (2 if polo == "P" else 1)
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

        if forcar_correios:
            meio_obj = next((m for m in res_meios["data"] if _meio_eh_correios(m)), None)
            if not meio_obj:
                raise LookupError(f"Meio Correios indisponível para destinatário {dest.get('nome') or id_pessoa_dest}")
        else:
            meio_obj = res_meios["data"][0]

        eh_correios = _meio_eh_correios(meio_obj)
        if remover_endereco_invalido and eh_correios and not _destinatario_tem_endereco_valido(dest):
            logger.info("[API_FLUXOS] Destinatário Correios sem endereço válido ignorado: %s", dest.get("nome"))
            continue

        res_mat = client.request_gateway(
            "GET",
            f"/pje-comum-api/api/expedientesmateria/{meio_obj['id']}",
            params={"idTarefa": 0},
        )
        if not res_mat.get("ok") or not isinstance(res_mat.get("data"), list) or not res_mat["data"]:
            raise RuntimeError(f"Erro em expedientesmateria/{meio_obj['id']}: {res_mat.get('error')}")
        materia_obj = res_mat["data"][0]

        if trocar_modelo and modelo_troca_correios and eh_correios:
            html_final, titulo_modelo_usado = _obter_html_correios()
            qtd_correios_trocados += 1
        else:
            html_final, titulo_modelo_usado = html_padrao, modelo_padrao["titulo"]

        topicos_p = [dict(t) for t in topicos_base]
        minuta_match = None
        for m_ex in minutas_existentes:
            epp_ex = m_ex.get("expedienteParteProcessual") or {}
            id_pes_ex = (epp_ex.get("pessoaParte") or {}).get("id")
            if id_pes_ex == id_pessoa_dest and (m_ex.get("tipoDocumento") or {}).get("id") == tipo_documento_obj.get("id"):
                minuta_match = m_ex
                break

        if minuta_match:
            expediente = dict(minuta_match)
            expediente["processo"] = {"id": int(pid), "valorDaCausa": proc_data.get("valorDaCausa") or 0.01}
            expediente["expedienteMateria"] = materia_obj
            expediente["papelAssinatura"] = {"identificador": papel_ident}
            expediente["anexosPdf"] = expediente.get("anexosPdf") or []
            doc_min_ex = dict(expediente.get("documentoMinuta") or {})
            tops_ex = [dict(t) for t in (doc_min_ex.get("topicos") or topicos_p)]
            alvo_t = next((t for t in tops_ex if not t.get("somenteLeitura")), tops_ex[0])
            alvo_t["conteudo"] = html_final
            alvo_t["dataModificacao"] = _iso_utc_agora()
            doc_min_ex["topicos"] = tops_ex
            expediente["documentoMinuta"] = doc_min_ex
            epp_ex = dict(expediente.get("expedienteParteProcessual") or {})
            epp_ex.pop("destinatario", None)
            epp_ex.pop("pessoal", None)
            epp_ex["codigoTipoPrazo"] = codigo_tipo_prazo
            epp_ex["prazoLegal"] = int(prazo)
            expediente["expedienteParteProcessual"] = epp_ex
            expediente_parte = epp_ex
        else:
            alvo_topico_p = next((t for t in topicos_p if not t.get("somenteLeitura")), topicos_p[0])
            alvo_topico_p["conteudo"] = html_final
            alvo_topico_p["dataModificacao"] = _iso_utc_agora()

            res_meta_p = client.request_gateway(
                "POST",
                f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/P/metadados",
                json_data={
                    "responder": True,
                    "estruturaDocumento": estrutura_p,
                    "numComentariosNaoLidos": 0,
                    "tipoArquivo": "HTML",
                    "tipo": tipo_documento_obj.get("nomeTipoProcessoDocumento", subtipo),
                    "anexos": [],
                    "idTipo": int(tipo_documento_obj["id"]),
                    "titulo": tipo_documento_obj.get("nomeTipoProcessoDocumento", subtipo),
                    "sigiloso": bool(sigilo),
                },
                headers={"Content-Type": "application/json"},
            )
            doc_minuta: Dict[str, Any] = {"topicos": topicos_p}
            if tmpl_p.get("conteudoCabecalho"):
                doc_minuta["conteudoCabecalho"] = tmpl_p["conteudoCabecalho"]
            doc_pdf_meta = None
            if res_meta_p.get("ok") and isinstance(res_meta_p.get("data"), dict):
                doc_pdf_meta = res_meta_p["data"]
                id_doc_p = doc_pdf_meta["id"]
                put_p: Dict[str, Any] = {"topicos": topicos_p}
                if doc_pdf_meta.get("version") is not None:
                    put_p["version"] = doc_pdf_meta["version"]
                if doc_pdf_meta.get("md5"):
                    put_p["md5"] = doc_pdf_meta["md5"]
                res_put_p = client.request_gateway(
                    "PUT",
                    f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/{id_doc_p}",
                    json_data=put_p,
                    headers={"Content-Type": "application/json"},
                )
                if res_put_p.get("ok") and isinstance(res_put_p.get("data"), dict):
                    doc_minuta = res_put_p["data"]

            resumo_parte = dest.get("parteProcessualResumo") or {}
            pessoa_parte: Dict[str, Any] = {"id": id_pessoa_dest}
            if dest.get("documento"):
                pessoa_parte["documentoIdentificacaoPrincipal"] = dest["documento"]

            expediente_parte = {
                "idDestinatarioExpedienteDomicilioEletronico": 0,
                "idDestinatarioExpedienteCorreiosEcarta": 0,
                "codigoTipoPrazo": codigo_tipo_prazo,
                "fechado": False,
                "nomeParte": dest.get("nome") or dest.get("nomeParte") or "",
                "prazoLegal": int(prazo),
                "prazoExpedienteAutomatico": int(dest.get("prazoExpedienteAutomatico") or 1),
                "pessoaParte": pessoa_parte,
                "idParteProcessual": resumo_parte.get("idProcessoParte") or dest.get("idParteProcesso") or dest.get("id"),
            }
            if dest.get("email"):
                expediente_parte["email"] = dest["email"]
            if dest.get("nomeFantasia"):
                expediente_parte["nomeFantasia"] = dest["nomeFantasia"]
            if dest.get("endereco"):
                expediente_parte["endereco"] = dest["endereco"]

            expediente = {
                "processo": {
                    "id": int(pid),
                    "valorDaCausa": proc_data.get("valorDaCausa") or 0.01,
                },
                "enviadoParaCentralPje2": False,
                "tipoDocumento": tipo_documento_obj,
                "temporario": True,
                "origemExpediente": "PEC_MENU",
                "expedienteMateria": materia_obj,
                "urgencia": False,
                "papelAssinatura": {"identificador": papel_ident},
                "impresso": False,
                "expedienteParteProcessual": expediente_parte,
                "documentoMinuta": doc_minuta,
                "anexosPdf": [],
            }
            if doc_pdf_meta:
                expediente["documentoProcessualPDF"] = doc_pdf_meta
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
