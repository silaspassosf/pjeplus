"""Validador CLI de unicidade de códigos de modelos novos do PJe.

Garante que cada ``codigo_unico`` (e opcionalmente qualquer lista arbitrária
de substrings passada via ``--substrings``) retorne EXATAMENTE 1 único modelo
ao ser pesquisado (case-insensitive, sem acentos, substring match) contra:
  1. Todos os modelos atuais da árvore do PJe (``cache_modelos_pje.json``);
  2. Todos os modelos novos do catálogo (``modelos_novos_pje.json``).

Uso:
    py fluxos/peticao/buscador_padroes/validar_unicidade_modelos.py
    py fluxos/peticao/buscador_padroes/validar_unicidade_modelos.py --substrings xp836 xptest
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

RAIZ_PROJETO = Path(__file__).resolve().parents[3]
CAMINHO_CACHE_PADRAO = RAIZ_PROJETO / "logs" / "buscador_padroes" / "cache_modelos_pje.json"
CAMINHO_CATALOGO_PADRAO = Path(__file__).resolve().parent / "modelos_novos_pje.json"

PREFIXOS_PROIBIDOS = (
    "geral -",
    "conhecimento -",
    "execucao -",
    "liquidacao -",
    "3a vtzs -",
    "3ª vtzs -",
)

CAMPOS_OBRIGATORIOS = (
    "codigo_unico",
    "titulo",
    "tipo_ato",
    "categoria",
    "frequencia_90d",
    "modelo_base_referencia",
    "prazo_sugerido",
    "destinatario_sugerido",
    "sigilo",
    "texto_pos_vistos",
    "corpo_html",
    "wrapper_py_sugerido",
    "acao_robopje_sugerida",
)


def normalizar_texto(texto: str) -> str:
    """Remove acentos, converte para minúsculas e normaliza espaços."""
    sem_acento = (
        unicodedata.normalize("NFKD", texto or "")
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    return re.sub(r"\s+", " ", sem_acento).strip().lower()


def carregar_modelos_existentes(caminho_cache: Path) -> list[dict[str, Any]]:
    dados = json.loads(caminho_cache.read_text(encoding="utf-8"))
    if isinstance(dados, dict) and "modelos" in dados:
        return list(dados["modelos"])
    if isinstance(dados, list):
        return dados
    raise ValueError(f"Formato inesperado em {caminho_cache}")


def carregar_modelos_novos(caminho_catalogo: Path) -> list[dict[str, Any]]:
    dados = json.loads(caminho_catalogo.read_text(encoding="utf-8"))
    if isinstance(dados, dict) and "modelos" in dados:
        return list(dados["modelos"])
    if isinstance(dados, list):
        return dados
    raise ValueError(f"Formato inesperado em {caminho_catalogo}")


def validar_catalogo(
    modelos_existentes: list[dict[str, Any]],
    modelos_novos: list[dict[str, Any]],
) -> dict[str, Any]:
    """Valida unicidade, integridade estrutural e ausência de colisões."""
    titulos_existentes = [
        {
            "id": m.get("id"),
            "titulo": str(m.get("titulo") or ""),
            "norm": normalizar_texto(str(m.get("titulo") or "")),
        }
        for m in modelos_existentes
    ]

    titulos_novos = [
        {
            "codigo_unico": str(m.get("codigo_unico") or ""),
            "codigo_norm": normalizar_texto(str(m.get("codigo_unico") or "")),
            "titulo": str(m.get("titulo") or ""),
            "norm": normalizar_texto(str(m.get("titulo") or "")),
        }
        for m in modelos_novos
    ]

    colisoes_existentes: list[dict[str, Any]] = []
    colisoes_entre_novos: list[dict[str, Any]] = []
    erros_estrutura: list[str] = []

    codigos_vistos: set[str] = set()

    for idx, modelo in enumerate(modelos_novos):
        codigo = str(modelo.get("codigo_unico") or "").strip()
        codigo_norm = normalizar_texto(codigo)
        titulo = str(modelo.get("titulo") or "").strip()
        titulo_norm = normalizar_texto(titulo)

        # 1. Campos obrigatórios
        for campo in CAMPOS_OBRIGATORIOS:
            if campo not in modelo:
                erros_estrutura.append(
                    f"[{idx}] {codigo or titulo}: campo obrigatório ausente: {campo}"
                )

        # 2. Formato do código e título
        if not re.fullmatch(r"xp[a-z0-9]{2,8}", codigo_norm):
            erros_estrutura.append(
                f"[{idx}] '{codigo}': codigo_unico fora do padrão 'xp' + 2..8 alfanuméricos"
            )

        if codigo_norm in codigos_vistos:
            colisoes_entre_novos.append(
                {
                    "codigo_unico": codigo,
                    "motivo": "codigo_unico duplicado",
                    "alvo": titulo,
                }
            )
        codigos_vistos.add(codigo_norm)

        if not titulo_norm.startswith(codigo_norm + " "):
            erros_estrutura.append(
                f"[{idx}] '{titulo}': título deve iniciar com '{codigo} '"
            )

        for pref in PREFIXOS_PROIBIDOS:
            if pref in titulo_norm:
                erros_estrutura.append(
                    f"[{idx}] '{titulo}': contém prefixo proibido '{pref}'"
                )

        if modelo.get("tipo_ato") not in ("Despacho", "Decisão", "Sentença"):
            erros_estrutura.append(
                f"[{idx}] '{codigo}': tipo_ato inválido ({modelo.get('tipo_ato')!r})"
            )

        if modelo.get("categoria") not in ("novo", "adaptacao_novo"):
            erros_estrutura.append(
                f"[{idx}] '{codigo}': categoria inválida ({modelo.get('categoria')!r})"
            )

        # 3. Colisão contra os 912 modelos existentes na árvore do PJe
        for ex in titulos_existentes:
            if codigo_norm and codigo_norm in ex["norm"]:
                colisoes_existentes.append(
                    {
                        "codigo_unico": codigo,
                        "modelo_existente_id": ex["id"],
                        "modelo_existente_titulo": ex["titulo"],
                    }
                )

        # 4. Colisão contra todos os outros modelos novos (título e código)
        matches_novos = [
            outro["titulo"]
            for j, outro in enumerate(titulos_novos)
            if codigo_norm and codigo_norm in outro["norm"]
        ]
        if len(matches_novos) != 1:
            colisoes_entre_novos.append(
                {
                    "codigo_unico": codigo,
                    "motivo": f"retornou {len(matches_novos)} matches entre novos (esperado: 1)",
                    "matches": matches_novos,
                }
            )

    total_colisoes = len(colisoes_existentes) + len(colisoes_entre_novos)
    return {
        "total_modelos_existentes": len(modelos_existentes),
        "total_modelos_novos": len(modelos_novos),
        "colisoes_existentes": colisoes_existentes,
        "colisoes_entre_novos": colisoes_entre_novos,
        "erros_estrutura": erros_estrutura,
        "total_colisoes": total_colisoes,
        "aprovado": total_colisoes == 0 and len(erros_estrutura) == 0,
    }


def validar_substrings(
    substrings: list[str],
    modelos_existentes: list[dict[str, Any]],
    modelos_novos: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Simula busca por substring (case-insensitive, sem acentos) na árvore unificada."""
    existentes_norm = [
        (m.get("id"), str(m.get("titulo") or ""), normalizar_texto(str(m.get("titulo") or "")))
        for m in modelos_existentes
    ]
    novos_norm = [
        (
            str(m.get("codigo_unico") or ""),
            str(m.get("titulo") or ""),
            normalizar_texto(str(m.get("titulo") or "")),
        )
        for m in modelos_novos
    ]

    resultados: list[dict[str, Any]] = []
    for sub in substrings:
        sub_norm = normalizar_texto(sub)
        m_ex = [
            {"id": mid, "titulo": tit}
            for mid, tit, tnorm in existentes_norm
            if sub_norm and sub_norm in tnorm
        ]
        m_nv = [
            {"codigo_unico": cod, "titulo": tit}
            for cod, tit, tnorm in novos_norm
            if sub_norm and sub_norm in tnorm
        ]
        total = len(m_ex) + len(m_nv)
        resultados.append(
            {
                "substring": sub,
                "substring_norm": sub_norm,
                "matches_existentes": m_ex,
                "matches_novos": m_nv,
                "total_matches": total,
                "unico": total == 1,
            }
        )
    return resultados


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Valida 0 colisões dos códigos únicos dos modelos novos do PJe."
    )
    parser.add_argument(
        "--cache",
        type=Path,
        default=CAMINHO_CACHE_PADRAO,
        help="Caminho para cache_modelos_pje.json",
    )
    parser.add_argument(
        "--catalogo",
        type=Path,
        default=CAMINHO_CATALOGO_PADRAO,
        help="Caminho para modelos_novos_pje.json",
    )
    parser.add_argument(
        "--substrings",
        nargs="+",
        default=None,
        help="Lista opcional de substrings de busca para testar contra existentes + novos.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="saida_json",
        help="Emite resultado completo em JSON.",
    )
    args = parser.parse_args(argv)

    modelos_existentes = carregar_modelos_existentes(args.cache)
    modelos_novos = carregar_modelos_novos(args.catalogo)

    if args.substrings:
        res_sub = validar_substrings(args.substrings, modelos_existentes, modelos_novos)
        if args.saida_json:
            print(json.dumps(res_sub, ensure_ascii=False, indent=2))
        else:
            for item in res_sub:
                status = "OK (1 único)" if item["unico"] else f"ATENÇÃO ({item['total_matches']} matches)"
                print(f"[{status}] '{item['substring']}': existentes={len(item['matches_existentes'])}, novos={len(item['matches_novos'])}")
                for m in item["matches_existentes"]:
                    print(f"    EXISTENTE [{m['id']}]: {m['titulo']}")
                for m in item["matches_novos"]:
                    print(f"    NOVO      [{m['codigo_unico']}]: {m['titulo']}")
        return 0 if all(item["unico"] for item in res_sub) else 1

    relatorio = validar_catalogo(modelos_existentes, modelos_novos)

    if args.saida_json:
        print(json.dumps(relatorio, ensure_ascii=False, indent=2))
    else:
        print("=== VALIDAÇÃO DE UNICIDADE — MODELOS NOVOS DO PJE ===")
        print(f"Modelos existentes verificados : {relatorio['total_modelos_existentes']}")
        print(f"Modelos novos verificados      : {relatorio['total_modelos_novos']}")
        print(f"Colisões contra existentes     : {len(relatorio['colisoes_existentes'])}")
        print(f"Colisões entre modelos novos   : {len(relatorio['colisoes_entre_novos'])}")
        print(f"Erros estruturais              : {len(relatorio['erros_estrutura'])}")
        print(f"TOTAL DE COLISÕES              : {relatorio['total_colisoes']}")
        print(f"RESULTADO                      : {'APROVADO (0 colisões)' if relatorio['aprovado'] else 'REPROVADO'}")

        if relatorio["colisoes_existentes"]:
            print("\n--- Colisões contra modelos existentes ---")
            for c in relatorio["colisoes_existentes"]:
                print(
                    f"  {c['codigo_unico']} colidiu com [{c['modelo_existente_id']}] {c['modelo_existente_titulo']}"
                )

        if relatorio["colisoes_entre_novos"]:
            print("\n--- Colisões entre modelos novos ---")
            for c in relatorio["colisoes_entre_novos"]:
                print(f"  {c['codigo_unico']}: {c['motivo']} -> {c.get('matches') or c.get('alvo')}")

        if relatorio["erros_estrutura"]:
            print("\n--- Erros estruturais ---")
            for err in relatorio["erros_estrutura"]:
                print(f"  {err}")

    return 0 if relatorio["aprovado"] else 1


if __name__ == "__main__":
    sys.exit(main())
