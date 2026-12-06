"""tools/gerar_fixtures_api.py — Extrai e sanitiza contratos de endpoints a partir de Play/medicoes/probe-api-*.json."""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_RE_CPF = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
_RE_CNPJ = re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")
_RE_CNJ = re.compile(r"\b\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}\b")
_RE_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_RE_DOC_PURO = re.compile(r"(?<!\d)\d{11}(?!\d)|(?<!\d)\d{14}(?!\d)")
_RE_ID_NUM = re.compile(r"/(\d{4,})")

_CHAVES_SENSIVEIS = {
    "nome",
    "nomeparte",
    "destinatario",
    "advogado",
    "texto",
    "conteudo",
    "descricao",
    "cpf",
    "cnpj",
    "documento",
    "numeroprocesso",
    "email",
    "telefone",
    "celular",
    "endereco",
    "logradouro",
    "cep",
    "oab",
    "token",
    "authorization",
    "cookie",
    "refresh_token",
    "access_token",
    "senha",
    "pin",
    "secret",
}


def sanitizar_texto(texto: str) -> str:
    s = _RE_CNJ.sub("<CNJ>", texto)
    s = _RE_CNPJ.sub("<CNPJ>", s)
    s = _RE_CPF.sub("<CPF>", s)
    s = _RE_EMAIL.sub("<EMAIL>", s)
    s = _RE_DOC_PURO.sub("<DOC>", s)
    return s


def sanitizar_valor(valor: Any, chave_atual: str = "") -> Any:
    if isinstance(valor, dict):
        return {k: sanitizar_valor(v, str(k)) for k, v in valor.items()}
    if isinstance(valor, list):
        return [sanitizar_valor(item, chave_atual) for item in valor]
    if isinstance(valor, str):
        chave_norm = chave_atual.strip().lower()
        if chave_norm in _CHAVES_SENSIVEIS:
            return f"<REDACTED:{chave_norm}>"
        return sanitizar_texto(valor)
    return valor


def normalizar_path_endpoint(path: str) -> str:
    return _RE_ID_NUM.sub("/{id}", path or "")


def localizar_probe_mais_recente(pasta_medicoes: Path) -> Optional[Path]:
    candidatos = glob.glob(str(pasta_medicoes / "probe-api-*.json"))
    if not candidatos:
        return None
    return Path(max(candidatos, key=os.path.getmtime))


def gerar_contratos_sanitizados(origem: Path, limite: int = 20) -> List[Dict[str, Any]]:
    with open(origem, "r", encoding="utf-8") as fp:
        bruto = json.load(fp)

    endpoints = bruto.get("endpoints") if isinstance(bruto, dict) else bruto
    if not isinstance(endpoints, list):
        return []

    vistos: set[Tuple[str, str]] = set()
    saida: List[Dict[str, Any]] = []

    for item in endpoints:
        if not isinstance(item, dict):
            continue
        method = str(item.get("method") or "GET").upper()
        raw_path = str(item.get("path") or "")
        if "/pje-" not in raw_path:
            continue
        norm_path = normalizar_path_endpoint(raw_path)
        chave = (method, norm_path)
        if chave in vistos:
            continue
        vistos.add(chave)

        saida.append(
            {
                "method": method,
                "servico": item.get("servico") or "",
                "path": norm_path,
                "query": sanitizar_texto(str(item.get("query") or "")),
                "statuses": item.get("statuses") or {},
                "req_payload": sanitizar_valor(item.get("req_payload")),
                "res_shape": sanitizar_valor(item.get("res_shape")),
            }
        )
        if len(saida) >= limite:
            break

    return saida


def main(argv: Optional[List[str]] = None) -> int:
    raiz = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Gera contratos JSON sanitizados a partir de probe-api.")
    parser.add_argument("--origem", type=Path, default=None, help="Arquivo probe-api-*.json específico")
    parser.add_argument("--limite", type=int, default=20, help="Máximo de endpoints únicos (padrão: 20)")
    parser.add_argument("--gravar", action="store_true", help="Grava em tests/fixtures/pje_api_contracts.json")
    args = parser.parse_args(argv)

    origem = args.origem or localizar_probe_mais_recente(raiz / "Play" / "medicoes")
    if not origem or not origem.is_file():
        print("Nenhum arquivo probe-api-*.json encontrado.")
        return 1

    contratos = gerar_contratos_sanitizados(origem, limite=args.limite)
    payload = {"origem": origem.name, "total": len(contratos), "contratos": contratos}

    if args.gravar:
        destino = raiz / "tests" / "fixtures" / "pje_api_contracts.json"
        destino.parent.mkdir(parents=True, exist_ok=True)
        with open(destino, "w", encoding="utf-8") as fp:
            json.dump(payload, fp, ensure_ascii=False, indent=2)
        print(f"Gravado: {destino} ({len(contratos)} contratos)")
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:1500])
        print(f"\n[dry-run] {len(contratos)} contratos sanitizados (use --gravar para persistir).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
