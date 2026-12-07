# -*- coding: utf-8 -*-
"""Publicador idempotente de modelos novos na arvore do PJe via API REST pura.

Fluxo (baseado no probe oficial da tela /pjekz/configuracao/modelos-documentos):
  1. GET   /pje-comum-api/api/modelosdocumentos/pastas/raiz
  2. Localiza pasta alvo ("Novos modelos Pet") e subpastas (Geral, Conhecimento, Liquidação, Execução)
     (cria subpasta faltante via POST /pje-comum-api/api/modelosdocumentos/pastas se necessario)
  3. Valida idempotencia (nao duplica modelos ja existentes pelo codigo_unico ou titulo)
  4. POST  /pje-comum-api/api/modelosdocumentos/modelos
  5. PATCH /pje-comum-api/api/modelosdocumentos/modelos/{id}  (grava corpo.conteudo HTML)
  6. POST  /pje-comum-api/api/modelosdocumentos/modelos/{id}/corpo (confirma persistencia do HTML)
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _raiz_projeto() -> Path:
    atual = Path(__file__).resolve()
    for pai in atual.parents:
        if (pai / "pw.py").is_file() or (pai / "pje_api").is_dir():
            return pai
    return atual.parents[3]


def _norm(texto: str) -> str:
    decomp = unicodedata.normalize("NFD", str(texto or ""))
    sem = "".join(ch for ch in decomp if unicodedata.category(ch) != "Mn")
    return " ".join(sem.lower().split())


def _encontrar_pasta_por_titulo(
    nodo: Any,
    titulo_alvo: str,
) -> Optional[Dict[str, Any]]:
    alvo_norm = _norm(titulo_alvo)
    if isinstance(nodo, list):
        for item in nodo:
            achado = _encontrar_pasta_por_titulo(item, titulo_alvo)
            if achado is not None:
                return achado
        return None
    if not isinstance(nodo, dict):
        return None
    if bool(nodo.get("nodoPasta")) and _norm(nodo.get("titulo", "")) == alvo_norm:
        return nodo
    for filho in nodo.get("nodosFilhos") or []:
        achado = _encontrar_pasta_por_titulo(filho, titulo_alvo)
        if achado is not None:
            return achado
    return None


def _coletar_modelos_na_subarvore(nodo: Any) -> Dict[str, Dict[str, Any]]:
    """Mapeia titulo_norm -> nodo de todos os modelos (folhas) abaixo de `nodo`."""
    mapa: Dict[str, Dict[str, Any]] = {}

    def _walk(cur: Any) -> None:
        if isinstance(cur, list):
            for x in cur:
                _walk(x)
            return
        if not isinstance(cur, dict):
            return
        if not bool(cur.get("nodoPasta")):
            tn = _norm(cur.get("titulo", ""))
            if tn:
                mapa[tn] = cur
            return
        for filho in cur.get("nodosFilhos") or []:
            _walk(filho)

    _walk(nodo)
    return mapa


def _garantir_subpasta(
    sess: Any,
    base_url: str,
    pasta_pai: Dict[str, Any],
    nome_subpasta: str,
    dry_run: bool = False,
) -> Dict[str, Any]:
    alvo_norm = _norm(nome_subpasta)
    for filho in pasta_pai.get("nodosFilhos") or []:
        if isinstance(filho, dict) and bool(filho.get("nodoPasta")) and _norm(filho.get("titulo", "")) == alvo_norm:
            return filho

    if dry_run:
        return {
            "id": -1,
            "titulo": nome_subpasta,
            "idNodoPai": pasta_pai["id"],
            "localizacao": pasta_pai.get("localizacao"),
            "nodoPasta": True,
            "nodosFilhos": [],
        }

    id_pai = int(pasta_pai["id"])
    payload = {
        "id": -id_pai,
        "idNodoPai": id_pai,
        "localizacao": pasta_pai.get("localizacao"),
        "nodoPasta": True,
        "nodosFilhos": [],
        "pastaSistema": False,
        "permissao": {"podeEditar": True, "podeCompartilhar": True},
        "titulo": nome_subpasta,
        "filtrado": False,
    }
    resp = sess.post(f"{base_url}/pje-comum-api/api/modelosdocumentos/pastas", json=payload, timeout=20)
    resp.raise_for_status()
    criada = resp.json()
    pasta_pai.setdefault("nodosFilhos", []).append(criada)
    return criada


def criar_um_modelo_api(
    sess: Any,
    base_url: str,
    subpasta: Dict[str, Any],
    titulo: str,
    corpo_html: str,
) -> Tuple[int, int]:
    """Cria modelo via POST /modelos e grava HTML via PATCH /modelos/{id}.

    Retorna `(id_modelo, len_html_confirmado)`.
    """
    id_pai = int(subpasta["id"])
    localizacao = subpasta.get("localizacao")

    payload_create = {
        "id": -id_pai,
        "idNodoPai": id_pai,
        "localizacao": localizacao,
        "nodoPasta": False,
        "permissao": {"podeEditar": True, "podeCompartilhar": True},
        "titulo": titulo,
        "filtrado": False,
    }
    r_create = sess.post(
        f"{base_url}/pje-comum-api/api/modelosdocumentos/modelos",
        json=payload_create,
        timeout=20,
    )
    if not r_create.ok:
        raise RuntimeError(
            f"POST /modelos falhou ({r_create.status_code}) para '{titulo}': {r_create.text[:300]}"
        )
    criado = r_create.json()
    id_novo = int(criado["id"])

    payload_patch = {
        "id": id_novo,
        "corpo": {"conteudo": corpo_html},
        "idNodoPai": int(criado.get("idNodoPai") or id_pai),
        "localizacao": criado.get("localizacao") or localizacao,
        "nodoPasta": False,
        "permissao": criado.get("permissao") or {"podeEditar": True, "podeCompartilhar": True},
        "titulo": criado.get("titulo") or titulo,
        "filtrado": False,
    }
    r_patch = sess.patch(
        f"{base_url}/pje-comum-api/api/modelosdocumentos/modelos/{id_novo}",
        json=payload_patch,
        timeout=25,
    )
    if not r_patch.ok:
        raise RuntimeError(
            f"PATCH /modelos/{id_novo} falhou ({r_patch.status_code}) para '{titulo}': {r_patch.text[:300]}"
        )

    # Leitura de confirmacao do corpo persistido
    r_chk = sess.post(
        f"{base_url}/pje-comum-api/api/modelosdocumentos/modelos/{id_novo}/corpo",
        data="",
        timeout=20,
    )
    len_conf = 0
    if r_chk.ok:
        try:
            d_chk = r_chk.json()
            if isinstance(d_chk, dict):
                len_conf = len(str(d_chk.get("conteudo") or ""))
            elif isinstance(d_chk, str):
                len_conf = len(d_chk)
        except ValueError:
            len_conf = len(r_chk.text or "")
    return id_novo, len_conf


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Publica modelos novos do catalogo JSON na pasta 'Novos modelos Pet' do PJe via API REST pura."
    )
    parser.add_argument(
        "--catalogo",
        type=Path,
        default=Path(__file__).resolve().parent / "modelos_novos_pje.json",
        help="Caminho do arquivo modelos_novos_pje.json.",
    )
    parser.add_argument(
        "--pasta-raiz",
        default="Novos modelos Pet",
        help="Nome da pasta pai na arvore do PJe (padrao: 'Novos modelos Pet').",
    )
    parser.add_argument(
        "--apenas",
        nargs="+",
        default=None,
        help="Publica apenas os codigos_unicos listados (ex.: --apenas xp836).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simula sem criar nem alterar nada no PJe.",
    )
    parser.add_argument(
        "--atualizar-corpo",
        action="store_true",
        help="Se o modelo ja existir na pasta alvo, atualiza seu corpo HTML via PATCH.",
    )
    args = parser.parse_args(argv)

    raiz_proj = _raiz_projeto()
    if str(raiz_proj) not in sys.path:
        sys.path.insert(0, str(raiz_proj))

    catalogo = json.loads(args.catalogo.read_text(encoding="utf-8"))
    modelos = catalogo.get("modelos") or []
    if args.apenas:
        filtro = {_norm(x) for x in args.apenas}
        modelos = [m for m in modelos if _norm(m.get("codigo_unico", "")) in filtro]

    if not modelos:
        print("Nenhum modelo selecionado para publicacao.")
        return 1

    from pje_api.session import obter_cliente_http_puro

    client = obter_cliente_http_puro(
        grau=1,
        porta_bidi=9222,
        permitir_renovar_headless=True,
        validar=True,
        pasta_cookies=str(raiz_proj / "cookies_sessoes"),
    )
    sess = client.sess
    base_url = f"https://{client.trt_host}"

    r_raiz = sess.get(f"{base_url}/pje-comum-api/api/modelosdocumentos/pastas/raiz", timeout=20)
    r_raiz.raise_for_status()
    arvore = r_raiz.json()

    pasta_alvo = _encontrar_pasta_por_titulo(arvore, args.pasta_raiz)
    if pasta_alvo is None:
        print(f"ERRO: Pasta '{args.pasta_raiz}' nao encontrada na arvore do PJe.", file=sys.stderr)
        return 2

    existentes_pasta = _coletar_modelos_na_subarvore(pasta_alvo)
    codigos_existentes = {tn.split()[0]: nd for tn, nd in existentes_pasta.items() if tn.split()}

    print(f"Pasta alvo: {pasta_alvo['titulo']} (id={pasta_alvo['id']}) | modelos ja existentes nela: {len(existentes_pasta)}")

    subpastas_cache: Dict[str, Dict[str, Any]] = {}
    criados = 0
    pulados = 0
    atualizados = 0
    erros = 0
    mapa_ids: Dict[str, int] = {}

    for m in modelos:
        cod = str(m["codigo_unico"]).strip()
        tit = str(m["titulo"]).strip()
        sub_nome = str(m.get("subpasta") or "Geral").strip()
        corpo_html = str(m.get("corpo_html") or "").strip()

        if sub_nome not in subpastas_cache:
            subpastas_cache[sub_nome] = _garantir_subpasta(
                sess, base_url, pasta_alvo, sub_nome, dry_run=args.dry_run
            )
        sub = subpastas_cache[sub_nome]

        ja_nodo = existentes_pasta.get(_norm(tit)) or codigos_existentes.get(_norm(cod))
        if ja_nodo is not None and not args.atualizar_corpo:
            print(f"  [SKIP] {cod:10s} | {sub_nome:12s} | ja existe id={ja_nodo.get('id')} ({ja_nodo.get('titulo')})")
            mapa_ids[cod] = int(ja_nodo["id"])
            pulados += 1
            continue

        if args.dry_run:
            acao = "UPDATE" if ja_nodo is not None else "CREATE"
            print(f"  [DRY-{acao}] {cod:10s} | {sub_nome:12s} (pai={sub.get('id')}) | {tit} ({len(corpo_html)} chars HTML)")
            continue

        try:
            if ja_nodo is not None and args.atualizar_corpo:
                id_ex = int(ja_nodo["id"])
                payload_patch = {
                    "id": id_ex,
                    "corpo": {"conteudo": corpo_html},
                    "idNodoPai": int(ja_nodo.get("idNodoPai") or sub["id"]),
                    "localizacao": ja_nodo.get("localizacao") or sub.get("localizacao"),
                    "nodoPasta": False,
                    "permissao": ja_nodo.get("permissao") or {"podeEditar": True, "podeCompartilhar": True},
                    "titulo": tit,
                    "filtrado": False,
                }
                rp = sess.patch(
                    f"{base_url}/pje-comum-api/api/modelosdocumentos/modelos/{id_ex}",
                    json=payload_patch,
                    timeout=25,
                )
                rp.raise_for_status()
                mapa_ids[cod] = id_ex
                atualizados += 1
                print(f"  [UPD ] {cod:10s} | {sub_nome:12s} | id={id_ex} | {tit}")
            else:
                id_novo, len_conf = criar_um_modelo_api(sess, base_url, sub, tit, corpo_html)
                mapa_ids[cod] = id_novo
                criados += 1
                print(f"  [OK  ] {cod:10s} | {sub_nome:12s} | id={id_novo} | html_ok={len_conf}c | {tit}")
        except Exception as exc:
            erros += 1
            print(f"  [ERRO] {cod:10s} | {sub_nome:12s} | {exc}", file=sys.stderr)

    print(
        f"\nRESUMO: criados={criados}, atualizados={atualizados}, pulados={pulados}, erros={erros} "
        f"(total selecionados={len(modelos)})"
    )
    if mapa_ids and not args.dry_run:
        # Grava os IDs publicados de volta no catalogo JSON para rastreabilidade
        for m in catalogo.get("modelos") or []:
            c = str(m.get("codigo_unico") or "")
            if c in mapa_ids:
                m["id_pje_publicado"] = mapa_ids[c]
        args.catalogo.write_text(json.dumps(catalogo, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"IDs publicados registrados em {args.catalogo}")

    return 0 if erros == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
