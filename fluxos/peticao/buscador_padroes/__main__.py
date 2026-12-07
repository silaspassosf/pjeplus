# -*- coding: utf-8 -*-
"""CLI do Buscador Automatico de Padroes de Peticoes (py -m Peticao.buscador_padroes)."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from .orquestrador import executar_busca_padroes
from .tipos import RelatorioPadroes


def _configurar_logging(verbose: bool = False) -> None:
    nivel = logging.DEBUG if verbose else logging.INFO
    fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    datefmt = "%H:%M:%S"
    logging.basicConfig(level=nivel, format=fmt, datefmt=datefmt)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)


def _normalizar_tipos(valores: Optional[Sequence[str]]) -> Tuple[str, ...]:
    if not valores:
        return ("Despacho", "Decisão", "Sentença")
    resultado: List[str] = []
    for item in valores:
        for parte in str(item).split(","):
            limpo = parte.strip()
            if limpo and limpo not in resultado:
                resultado.append(limpo)
    return tuple(resultado) if resultado else ("Despacho", "Decisão", "Sentença")


def _criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="py -m fluxos.peticao.buscador_padroes",
        description=(
            "Descobre e prioriza padroes recorrentes entre peticoes anteriores "
            "e modelos de despachos/decisoes/sentencas no PJe (camada HTTP API pura)."
        ),
    )
    parser.add_argument(
        "--termo",
        default="ANDREI BOARETO",
        help="Termo para pesquisa textual de atos no PJe (padrao: 'ANDREI BOARETO').",
    )
    parser.add_argument(
        "--dias",
        type=int,
        default=90,
        help="Janela retroativa em dias quando data-inicio nao informada (padrao: 90).",
    )
    parser.add_argument(
        "--tipos",
        nargs="+",
        default=None,
        help="Tipos de ato a buscar, separados por espaco ou virgula (padrao: Despacho Decisão Sentença).",
    )
    parser.add_argument(
        "--porta-bidi",
        "--porta",
        dest="porta_bidi",
        type=int,
        default=9222,
        help="Porta WebDriver BiDi/CDP para reusar cookies de sessao PJe (padrao: 9222).",
    )
    parser.add_argument(
        "--limiar-modelo",
        type=float,
        default=0.60,
        help="Score minimo [0.0..1.0] para considerar match com modelo PJe (padrao: 0.60).",
    )
    parser.add_argument(
        "--min-repeticoes",
        type=int,
        default=2,
        help="Minimo de repeticoes para classificar um par como recorrente (padrao: 2).",
    )
    parser.add_argument(
        "--limite-docs",
        "--limite",
        dest="limite_docs",
        type=int,
        default=None,
        help="Limite maximo de atos a coletar/analisar (util para testes rapidos).",
    )
    parser.add_argument(
        "--atualizar-modelos",
        action="store_true",
        help="Forca recarregamento da arvore de modelos do PJe ignorando cache local.",
    )
    parser.add_argument(
        "--apenas-pastas-decisorias",
        action="store_true",
        help="Restringe pareamento apenas a modelos de pastas decisorias.",
    )
    parser.add_argument(
        "--max-workers",
        "--workers",
        dest="max_workers",
        type=int,
        default=16,
        help="Numero de workers paralelos para consulta na API REST do PJe (padrao: 16).",
    )
    parser.add_argument(
        "--sem-cache-coleta",
        action="store_true",
        help="Desabilita o cache SQLite de timelines/documentos durante a coleta.",
    )
    parser.add_argument(
        "--fonte",
        choices=("auto", "painel_global", "pesquisa_textual"),
        default="auto",
        help="Fonte de coleta dos atos (auto usa painel_global p/ >14 dias; padrao: auto).",
    )
    parser.add_argument(
        "--diretorio-saida",
        "--saida",
        dest="diretorio_saida",
        type=Path,
        default=None,
        help="Diretorio para salvar relatorios .md e .json (padrao: logs/buscador_padroes).",
    )
    parser.add_argument(
        "--cache-modelos",
        dest="cache_modelos_path",
        type=Path,
        default=None,
        help="Caminho alternativo do arquivo JSON de cache da arvore de modelos.",
    )
    parser.add_argument(
        "--data-inicio",
        default=None,
        help="Data inicial do filtro (YYYY-MM-DD ou DD/MM/YYYY).",
    )
    parser.add_argument(
        "--data-fim",
        default=None,
        help="Data final do filtro (YYYY-MM-DD ou DD/MM/YYYY).",
    )
    parser.add_argument(
        "--reanalisar-json",
        type=Path,
        default=None,
        help="Re-executa classificacao de nucleos e priorizacao offline a partir de um JSON ja gerado.",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=15,
        help="Quantidade de padroes recorrentes a exibir no resumo do terminal (padrao: 15).",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Ativa logs detalhados (nivel DEBUG).",
    )
    return parser


def _imprimir_resumo(
    relatorio: RelatorioPadroes,
    path_md: Path,
    path_json: Path,
    top_n: int = 15,
) -> None:
    est = relatorio.estatisticas or {}
    sep = "=" * 88
    print("")
    print(sep)
    print("BUSCADOR DE PADROES DE PETICOES -> MODELOS PJE | RESUMO EXECUTIVO")
    print(sep)
    print(
        f"Atos analisados: {est.get('total_atos', 0)} | "
        f"Com 'Vistos': {est.get('total_com_vistos', 0)} | "
        f"Com modelo: {est.get('total_com_modelo', 0)} "
        f"({float(est.get('taxa_match_modelo', 0.0)) * 100:.1f}%)"
    )
    print(
        f"Peticao anterior (global): {est.get('total_com_peticao_global', est.get('total_com_peticao_anterior', 0))}/{est.get('total_atos', 0)} "
        f"({float(est.get('taxa_peticao_global', 0.0)) * 100:.1f}%) | "
        f"Sem modelo: {est.get('total_sem_modelo', 0)} ({est.get('total_clusters_sem_modelo', 0)} clusters) | "
        f"Erros: {est.get('total_erros', 0)}"
    )
    dist_vinc = est.get("distribuicao_vinculos_peticao") or {}
    if dist_vinc:
        vinc_str = ", ".join(f"{k}={v}" for k, v in dist_vinc.items())
        print(f"Vinculos peticao: {vinc_str}")
    print(
        f"Padroes recorrentes: {est.get('total_pares_recorrentes', 0)} "
        f"({est.get('total_casos_em_recorrentes', 0)} casos) | "
        f"Oportunidades novas: {est.get('total_oportunidades_novas', 0)} "
        f"({est.get('total_casos_oportunidades_novas', 0)} casos)"
    )
    print("-" * 88)

    recorrentes = relatorio.padroes_recorrentes[: max(1, top_n)]
    if not recorrentes:
        print("Nenhum padrao recorrente atingiu o minimo de repeticoes.")
    else:
        print(f"TOP {len(recorrentes)} PADROES RECORRENTES (ordenados por repeticoes e prioridade):")
        for p in recorrentes:
            tag_cob = "COBERTO" if p.ja_coberto_em_peticao else "NOVO"
            print(
                f"  #{p.rank:02d} [{p.faixa_prioridade:7s}] {p.repeticoes:3d}x ({p.processos_unicos:3d} proc.) "
                f"pureza={p.pureza_modelo * 100:5.1f}% score={p.score_medio_modelo:.2f} [{tag_cob:7s}] "
                f"| {p.nucleo_rotulo} ({p.nucleo_id}) -> {p.modelo_titulo}"
            )
    print("-" * 88)
    print(f"Relatorio Markdown: {path_md}")
    print(f"Relatorio JSON:     {path_json}")
    print(sep)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _criar_parser()
    args = parser.parse_args(argv)
    _configurar_logging(verbose=args.verbose)

    try:
        relatorio, path_md, path_json = executar_busca_padroes(
            termo=args.termo,
            dias=args.dias,
            tipos=_normalizar_tipos(args.tipos),
            driver=None,
            porta_bidi=args.porta_bidi,
            limiar_modelo=args.limiar_modelo,
            min_repeticoes=args.min_repeticoes,
            limite_docs=args.limite_docs,
            atualizar_modelos=args.atualizar_modelos,
            apenas_pastas_decisorias=args.apenas_pastas_decisorias,
            max_workers=args.max_workers,
            diretorio_saida=args.diretorio_saida,
            cache_modelos_path=args.cache_modelos_path,
            data_inicio=args.data_inicio,
            data_fim=args.data_fim,
            reanalisar_json=args.reanalisar_json,
            usar_cache_coleta=not args.sem_cache_coleta,
            fonte=args.fonte,
        )
        _imprimir_resumo(relatorio, path_md, path_json, top_n=args.top)
        return 0
    except KeyboardInterrupt:
        print("\nExecucao interrompida pelo usuario.", file=sys.stderr)
        return 130
    except Exception as exc:
        logging.getLogger("peticao.buscador_padroes.cli").error(
            "[CLI] Falha na execucao do buscador de padroes: %s", exc, exc_info=args.verbose
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
