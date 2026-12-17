"""fluxos/peticao/conferir_esclarecimentos.py — Conferência de Esclarecimentos Periciais.

Varre todas as execuções do script de Petição em `logs_execucao/` desde ontem
(ou data informada), coleta todos os processos em que houve petição de
Esclarecimentos periciais e cria o comentário GIGS `"Silas esclarecimentosp"`
via API (com verificação de idempotência para evitar duplicidade).
"""

from __future__ import annotations

import logging
import re
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

logger = logging.getLogger(__name__)

COMENTARIO_PADRAO = "Silas esclarecimentosp"

_RE_DATA_LOG = re.compile(r"_(\d{8})_\d{6}\.log$", re.IGNORECASE)
_RE_PET_EXEC = re.compile(
    r"\[PET_EXEC\]\s*([^|]+?)\s*\|\s*(\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4})\s*\|\s*(.+)$"
)

_MARCADORES_LOG_PET = (
    "[PET_ORQ]",
    "[PET_EXEC]",
    "[PROGRESSO_PET]",
)


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", str(texto or ""))
    sem_acento = "".join(ch for ch in sem_acento if not unicodedata.combining(ch))
    return " ".join(sem_acento.lower().split())


def _data_do_log(caminho: Path) -> date:
    m = _RE_DATA_LOG.search(caminho.name)
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y%m%d").date()
        except ValueError:
            pass
    return datetime.fromtimestamp(caminho.stat().st_mtime).date()


def _tipo_eh_esclarecimento_pericial(tipo_peticao: str) -> bool:
    norm = _normalizar(tipo_peticao)
    return "esclarecimento" in norm


def encontrar_logs_peticao_desde(
    desde: Optional[date] = None,
    log_dir: str = "logs_execucao",
    ignorar_caminho: Optional[str] = None,
) -> List[Path]:
    """Retorna todos os `.log` de execuções de Petição a partir de `desde` (padrão: ontem)."""
    pasta = Path(log_dir)
    if not pasta.exists() or not pasta.is_dir():
        return []

    data_min = desde if desde is not None else (date.today() - timedelta(days=1))
    ignorar_res = Path(ignorar_caminho).resolve() if ignorar_caminho else None

    candidatos = sorted(
        pasta.glob("*.log"),
        key=lambda p: (p.name, p.stat().st_mtime),
    )
    encontrados: List[Path] = []
    for arq in candidatos:
        try:
            if ignorar_res and arq.resolve() == ignorar_res:
                continue
            if _data_do_log(arq) < data_min:
                continue
            texto = arq.read_text(encoding="utf-8", errors="replace")
            if any(m in texto for m in _MARCADORES_LOG_PET):
                encontrados.append(arq)
        except Exception:
            continue
    return encontrados


def extrair_processos_esclarecimentos_dos_logs(
    caminhos_logs: Sequence[Path],
) -> List[Dict[str, Any]]:
    """Extrai processos únicos (em ordem) com petição de Esclarecimentos periciais."""
    encontrados: List[Dict[str, Any]] = []
    vistos: set[str] = set()

    for caminho in caminhos_logs:
        try:
            linhas = Path(caminho).read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception as e:
            logger.warning("[CONF_ESCL] Falha ao ler log %s: %s", caminho, e)
            continue

        for linha in linhas:
            m = _RE_PET_EXEC.search(linha)
            if not m:
                continue
            bucket = m.group(1).strip()
            cnj = m.group(2).strip()
            tipo = m.group(3).strip()
            if not _tipo_eh_esclarecimento_pericial(tipo):
                continue
            if cnj in vistos:
                continue
            vistos.add(cnj)
            encontrados.append({
                "numero": cnj,
                "bucket": bucket,
                "tipo": tipo,
                "log": Path(caminho).name,
            })

    return encontrados


def _resolver_api_client(driver_ou_client: Any):
    if driver_ou_client is None:
        return None
    if hasattr(driver_ou_client, "id_processo_por_numero") and hasattr(
        driver_ou_client, "criar_comentario_gigs_api"
    ):
        return driver_ou_client
    from Fix.variaveis import cliente_para

    return cliente_para(driver_ou_client)


def _comentario_ja_existe(
    comentarios: Optional[List[Dict[str, Any]]],
    alvo: str,
) -> bool:
    if not comentarios:
        return False
    alvo_norm = _normalizar(alvo)
    for c in comentarios:
        if not isinstance(c, dict):
            continue
        desc = (
            c.get("descricao")
            or c.get("observacao")
            or c.get("texto")
            or c.get("comentario")
            or ""
        )
        if alvo_norm in _normalizar(desc):
            return True
    return False


def executar_conferir_esclarecimentos(
    driver_ou_client: Any,
    *,
    desde: Optional[date] = None,
    log_dir: str = "logs_execucao",
    ignorar_caminho: Optional[str] = None,
    comentario: str = COMENTARIO_PADRAO,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Confere execuções de Petição desde ontem e cria comentário GIGS nos processos de esclarecimentos."""
    from pje_api.gigs import criar_comentario_api, listar_comentarios_api

    data_min = desde if desde is not None else (date.today() - timedelta(days=1))
    logs = encontrar_logs_peticao_desde(
        desde=data_min,
        log_dir=log_dir,
        ignorar_caminho=ignorar_caminho,
    )
    logger.info(
        "[CONF_ESCL] Logs de Petição desde %s: %d (%s)",
        data_min.isoformat(),
        len(logs),
        ", ".join(p.name for p in logs) if logs else "nenhum",
    )

    processos = extrair_processos_esclarecimentos_dos_logs(logs)
    logger.info(
        "[CONF_ESCL] Processos com petição de Esclarecimentos periciais: %d",
        len(processos),
    )

    if not processos:
        return {
            "sucesso": True,
            "status": "SEM_PROCESSOS",
            "desde": data_min.isoformat(),
            "logs": [p.name for p in logs],
            "total": 0,
            "criados": 0,
            "ja_existentes": 0,
            "erros": 0,
            "detalhes": [],
        }

    client = None if dry_run else _resolver_api_client(driver_ou_client)
    if not dry_run and not client:
        logger.error("[CONF_ESCL] PjeApiClient indisponível.")
        return {
            "sucesso": False,
            "status": "FALHA",
            "erro": "PjeApiClient indisponível",
            "desde": data_min.isoformat(),
            "logs": [p.name for p in logs],
            "total": len(processos),
            "criados": 0,
            "ja_existentes": 0,
            "erros": len(processos),
            "detalhes": [],
        }

    criados = 0
    ja_existentes = 0
    erros = 0
    detalhes: List[Dict[str, Any]] = []

    for idx, item in enumerate(processos, start=1):
        cnj = item["numero"]
        tipo = item["tipo"]
        origem = item["log"]

        if dry_run:
            logger.info(
                "[CONF_ESCL][DRY-RUN] (%d/%d) %s | %s | log=%s -> criaria comentário '%s'",
                idx,
                len(processos),
                cnj,
                tipo,
                origem,
                comentario,
            )
            detalhes.append({**item, "acao": "dry_run"})
            continue

        try:
            id_proc = client.id_processo_por_numero(cnj)
            if not id_proc:
                logger.warning(
                    "[CONF_ESCL] (%d/%d) %s: id_processo não encontrado via API",
                    idx,
                    len(processos),
                    cnj,
                )
                erros += 1
                detalhes.append({**item, "acao": "erro", "erro": "id_processo_nao_encontrado"})
                continue

            existentes = listar_comentarios_api(client, id_proc)
            if _comentario_ja_existe(existentes, comentario):
                logger.info(
                    "[CONF_ESCL] (%d/%d) %s (id=%s): comentário '%s' já existe — pulando",
                    idx,
                    len(processos),
                    cnj,
                    id_proc,
                    comentario,
                )
                ja_existentes += 1
                detalhes.append({**item, "id_processo": id_proc, "acao": "ja_existente"})
                continue

            res = criar_comentario_api(
                client,
                comentario,
                id_processo=id_proc,
                log=True,
            )
            if res.get("ok"):
                logger.info(
                    "[CONF_ESCL] (%d/%d) %s (id=%s): comentário '%s' criado (id_cmt=%s)",
                    idx,
                    len(processos),
                    cnj,
                    id_proc,
                    comentario,
                    res.get("id"),
                )
                criados += 1
                detalhes.append({
                    **item,
                    "id_processo": id_proc,
                    "id_comentario": res.get("id"),
                    "acao": "criado",
                })
            else:
                logger.warning(
                    "[CONF_ESCL] (%d/%d) %s (id=%s): falha ao criar comentário: %s",
                    idx,
                    len(processos),
                    cnj,
                    id_proc,
                    res.get("error") or res.get("motivo"),
                )
                erros += 1
                detalhes.append({
                    **item,
                    "id_processo": id_proc,
                    "acao": "erro",
                    "erro": res.get("error") or res.get("motivo"),
                })
        except Exception as e:
            logger.error("[CONF_ESCL] (%d/%d) %s: exceção %s: %s", idx, len(processos), cnj, type(e).__name__, e)
            erros += 1
            detalhes.append({**item, "acao": "erro", "erro": f"{type(e).__name__}: {e}"})

    sucesso = erros == 0
    logger.info(
        "[CONF_ESCL] Resumo: total=%d criados=%d ja_existentes=%d erros=%d",
        len(processos),
        criados,
        ja_existentes,
        erros,
    )
    return {
        "sucesso": sucesso,
        "status": "SUCESSO" if sucesso else "PARCIAL",
        "desde": data_min.isoformat(),
        "logs": [p.name for p in logs],
        "total": len(processos),
        "criados": criados,
        "ja_existentes": ja_existentes,
        "erros": erros,
        "detalhes": detalhes,
    }


__all__ = [
    "COMENTARIO_PADRAO",
    "encontrar_logs_peticao_desde",
    "extrair_processos_esclarecimentos_dos_logs",
    "executar_conferir_esclarecimentos",
]
