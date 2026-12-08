# -*- coding: utf-8 -*-
"""SISB/cancelar_nao_resposta.py — Cancela em lote todas as (98) Não-Resposta da vara via API SISBAJUD.

Independente do número do processo: consulta GET /v1/ordem filtrado por vara (padrão 30006),
situação pendente + respondida e data de protocolo anterior a N dias (padrão 60 dias).

Segurança:
  - Envia EXCLUSIVAMENTE `acao: 'Cancelar'` para instituições cujo último item de resposta
    contenha `(98)` (Não-Resposta). NUNCA desbloqueia nem transfere saldos bloqueados.
  - Só marca a ordem como lida (`PUT /v1/ordem/{id}/lida/true`) se NÃO houver saldo
    remanescente bloqueado (> 0) na mesma ordem.
  - Por padrão roda em modo simulação (`--dry-run`). Para efetivamente cancelar e protocolar,
    passe `--executar`.

Uso CLI:
  # Simulação (somente leitura) — padrão vara 30006, mais antigas que 60 dias
  py SISB/cancelar_nao_resposta.py --dry-run

  # Testar cancelamento real nas 5 primeiras ordens
  py SISB/cancelar_nao_resposta.py --executar --limite 5

  # Cancelar TODAS as (98) Não-Resposta da vara 30006 com mais de 60 dias (últimos 2 anos)
  py SISB/cancelar_nao_resposta.py --executar --vara 30006 --dias 60 --dias-max 730
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import requests  # noqa: E402

from browser_quarantine.sisb.api_series import (  # noqa: E402
    URL_API_BASE,
    URL_API_V2,
    _formatar_cnj,
    _obter_identidade_e_juiz_api,
    _resolver_token,
)

logger = logging.getLogger(__name__)

VARA_PADRAO = "30006"
TRIBUNAL_PADRAO_TRT2 = "13198"


def resolver_tribunal_por_vara(cod_vara: str, token: str) -> str:
    """Resolve `tribunal.codigo` via GET /v1/orgao/{cod_vara} (ex.: 30006 -> 13198)."""
    vara = "".join(ch for ch in str(cod_vara or "") if ch.isdigit())
    if not vara:
        return TRIBUNAL_PADRAO_TRT2
    try:
        r = requests.get(
            f"{URL_API_BASE}/orgao/{vara}",
            headers={"Accept": "application/json", "Authorization": f"Bearer {token}"},
            timeout=15,
        )
        if r.status_code == 200:
            data = r.json() or {}
            cod_trib = str((data.get("tribunal") or {}).get("codigo") or "").strip()
            if cod_trib:
                return cod_trib
    except Exception as exc:
        logger.warning("[SISB][NR] Falha ao resolver tribunal para vara %s: %s", vara, exc)
    return TRIBUNAL_PADRAO_TRT2


def listar_ordens_pendentes_vara(
    cod_vara: str = VARA_PADRAO,
    *,
    dias_min: int = 60,
    dias_max: int = 730,
    cod_tribunal: str | None = None,
    token: str | None = None,
    max_paginas: int = 200,
) -> list[dict[str, Any]]:
    """Lista todas as ordens pendentes e respondidas da vara mais antigas que `dias_min` dias."""
    tok = _resolver_token(token, log=True)
    if not tok:
        raise RuntimeError("Token SISBAJUD indisponível. Faça login/renove o token antes de executar.")

    vara = "".join(ch for ch in str(cod_vara or VARA_PADRAO) if ch.isdigit())
    trib = cod_tribunal or resolver_tribunal_por_vara(vara, tok)
    headers = {"Accept": "application/json", "Authorization": f"Bearer {tok}"}

    agora = datetime.now()
    dt_fim = agora - timedelta(days=max(0, int(dias_min)))
    dt_ini = agora - timedelta(days=max(int(dias_min) + 1, int(dias_max)))
    ts_ini = str(int(dt_ini.timestamp() * 1000))
    ts_fim = str(int(dt_fim.timestamp() * 1000))

    ordens: list[dict[str, Any]] = []
    vistos: set[str] = set()
    ultimo_oid = ""

    for page_idx in range(max_paginas):
        params = {
            "pageIndex": page_idx,
            "colunaAtiva": "protocolo",
            "ordenacaoAsc": "false",
            "codOrdemJudicial": ultimo_oid if page_idx > 0 else "",
            "direcaoPaginacao": 1,
            "protocolo": "",
            "codProcesso": "",
            "codVara": vara,
            "tipoOrdemInicial": "",
            "tipoSituacao": "4",  # Respondida
            "dataInicioProtocolo": ts_ini,
            "dataFimProtocolo": ts_fim,
            "dataInicioUltimoProtocolo": "",
            "dataFimUltimoProtocolo": "",
            "lida": "",
            "pendente": "1",
            "bloqueioSemDesdobramento": "",
            "semRepeticao": "",
            "liquidacaoExtrajudicial": "",
            "codReuExecutado": "",
            "codJuizDestinatario": "",
            "codAssessor": "",
            "codComarca": "",
            "codTribunal": trib,
            "codTransferencia": "",
        }
        url = f"{URL_API_BASE}/ordem?{urlencode(params)}"
        r = requests.get(url, headers=headers, timeout=25)
        if r.status_code != 200:
            logger.warning("[SISB][NR] GET /v1/ordem página %d retornou HTTP %s", page_idx, r.status_code)
            break

        data = r.json() or {}
        itens = data.get("content") or data.get("lista") or []
        if not itens:
            break

        novos_na_pagina = 0
        for it in itens:
            oid = str(it.get("codOrdemJudicial") or "").strip()
            if not oid or oid in vistos:
                continue
            vistos.add(oid)
            ordens.append(it)
            novos_na_pagina += 1
            ultimo_oid = oid

        if novos_na_pagina == 0 or len(itens) < 20:
            break

    return ordens


def cancelar_somente_nao_respostas_ordem(
    id_ordem: str | int,
    *,
    token: str | None = None,
    identidade: tuple[str, str, str, str] | None = None,
    executar: bool = False,
    marcar_lida_sem_bloqueio: bool = True,
) -> dict[str, Any]:
    """Inspeciona 1 ordem e cancela EXCLUSIVAMENTE instituições com (98) Não-Resposta.

    Nunca desbloqueia nem transfere saldos bloqueados.
    """
    oid = "".join(ch for ch in str(id_ordem or "") if ch.isdigit())
    res: dict[str, Any] = {
        "ok": False,
        "id_ordem": oid,
        "nao_respostas": 0,
        "bloqueios_encontrados": 0,
        "pulada_com_bloqueio": False,
        "ja_aguardando": False,
        "protocolada": False,
        "marcada_lida": False,
        "erro": None,
    }
    if not oid:
        res["erro"] = "id_ordem inválido"
        return res

    tok = _resolver_token(token, log=False)
    if not tok:
        res["erro"] = "token indisponível"
        return res

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Authorization": f"Bearer {tok}",
    }

    rr = requests.get(f"{URL_API_BASE}/ordem/{oid}/reus-com-resposta", headers=headers, timeout=20)
    if rr.status_code != 200:
        res["erro"] = f"GET reus-com-resposta HTTP {rr.status_code}"
        return res

    reus = rr.json() or []
    desdobramentos: list[dict[str, Any]] = []
    ja_aguardando = False
    bloqueios_encontrados = 0

    for reu in reus:
        cpf_cnpj = str(reu.get("cpfCnpj") or "").strip()
        for inst in (reu.get("instituicoes") or []):
            itens = inst.get("itensResposta") or []
            if not itens:
                continue

            # Regra estrita: qualquer sinal de bloqueio (> 0) em qualquer item da instituição
            # invalida a ordem para cancelamento em lote (só cancelamos ordens 100% não-resposta).
            tem_bloq_inst = False
            for it_resp in itens:
                for campo_val in (
                    "valorBloqueado",
                    "valorEfetivado",
                    "saldoRemanescente",
                    "saldoBloqueado",
                    "valorTransferido",
                ):
                    try:
                        if float(it_resp.get(campo_val) or 0.0) > 0.0:
                            tem_bloq_inst = True
                            break
                    except (TypeError, ValueError):
                        pass
                if tem_bloq_inst:
                    break
            if not tem_bloq_inst:
                for campo_inst in ("saldoRemanescenteAtualizado", "valorBloqueado", "valorBloqueio"):
                    try:
                        if float(inst.get(campo_inst) or 0.0) > 0.0:
                            tem_bloq_inst = True
                            break
                    except (TypeError, ValueError):
                        pass
            if tem_bloq_inst:
                bloqueios_encontrados += 1
                continue

            ult = itens[-1]
            res_ult = str(ult.get("resultado") or "").strip()
            if res_ult == "Aguardando protocolamento":
                ja_aguardando = True
                continue

            if "(98)" in res_ult:
                desdobramentos.append(
                    {
                        "cpfCnpj": cpf_cnpj,
                        "codigoInstituicao": str(inst.get("codigoSisbacen") or "").strip(),
                        "contaInstituicao": str(inst.get("conta") or ""),
                        "agenciaInstituicao": str(inst.get("agencia") or ""),
                        "instituicaoResposta": False,
                        "acao": "Cancelar",
                    }
                )

    res["nao_respostas"] = len(desdobramentos)
    res["bloqueios_encontrados"] = bloqueios_encontrados
    res["ja_aguardando"] = ja_aguardando

    # Se houver QUALQUER bloqueio na ordem, não toca na ordem (pula integralmente)
    if bloqueios_encontrados > 0:
        res["pulada_com_bloqueio"] = True
        res["ok"] = True
        return res

    if not desdobramentos and not ja_aguardando:
        res["ok"] = True
        return res

    if not executar:
        res["ok"] = True
        return res

    rj = requests.get(f"{URL_API_BASE}/ordem/judicial/{oid}", headers=headers, timeout=20)
    if rj.status_code != 200:
        res["erro"] = f"GET ordem/judicial HTTP {rj.status_code}"
        return res
    oj = rj.json() or {}

    cpf_u, senha_u, juiz_cpf, juiz_nome = identidade or _obter_identidade_e_juiz_api(tok, log=False)
    if not cpf_u or not senha_u:
        res["erro"] = "credenciais (CPF/senha) indisponíveis para protocolar"
        return res
    if not juiz_cpf:
        juiz_cpf = str(oj.get("codJuiz") or "").strip()
    if not juiz_nome:
        juiz_nome = str(oj.get("nomeJuiz") or "").strip()

    if not ja_aguardando:
        payload = {
            "cpfJuiz": juiz_cpf,
            "nomeJuiz": juiz_nome,
            "hashControleEntidade": oj.get("hashControleEntidade"),
            "codProcessoAlteracao": _formatar_cnj(oj.get("codProcesso")),
            "desdobramentos": desdobramentos,
        }
        r_post = requests.post(
            f"{URL_API_BASE}/ordem/{oid}/desdobramentos",
            headers=headers,
            json=payload,
            timeout=30,
        )
        if r_post.status_code not in (200, 201, 204):
            res["erro"] = f"POST desdobramentos HTTP {r_post.status_code}: {r_post.text[:200]}"
            return res

    headers_prot = dict(headers)
    headers_prot["cpf"] = cpf_u
    headers_prot["chave"] = senha_u
    r_prot = requests.patch(
        f"{URL_API_V2}/ordem/{oid}/desdobramentos/protocolo",
        headers=headers_prot,
        json={},
        timeout=30,
    )
    if r_prot.status_code not in (200, 201, 204):
        res["erro"] = f"PATCH protocolo HTTP {r_prot.status_code}: {r_prot.text[:200]}"
        return res
    res["protocolada"] = True

    if marcar_lida_sem_bloqueio and bloqueios_encontrados == 0:
        try:
            r_lida = requests.put(f"{URL_API_BASE}/ordem/{oid}/lida/true", headers=headers, timeout=20)
            res["marcada_lida"] = r_lida.status_code in (200, 204)
        except Exception:
            pass

    res["ok"] = True
    return res


def executar_lote_cancelamento_nao_respostas(
    cod_vara: str = VARA_PADRAO,
    *,
    dias_min: int = 60,
    dias_max: int = 730,
    executar: bool = False,
    limite: int = 0,
    token: str | None = None,
) -> dict[str, Any]:
    """Varre ordens pendentes da vara (> dias_min) e cancela todas as (98) Não-Resposta."""
    tok = _resolver_token(token, log=True)
    if not tok:
        raise RuntimeError("Token SISBAJUD indisponível.")

    ordens = listar_ordens_pendentes_vara(
        cod_vara=cod_vara,
        dias_min=dias_min,
        dias_max=dias_max,
        token=tok,
    )

    identidade = _obter_identidade_e_juiz_api(tok, log=True) if executar else None

    resumo: dict[str, Any] = {
        "vara": cod_vara,
        "dias_min": dias_min,
        "dias_max": dias_max,
        "modo": "EXECUTAR" if executar else "DRY_RUN",
        "ordens_varridas": len(ordens),
        "ordens_com_98": 0,
        "puladas_com_bloqueio": 0,
        "instituicoes_98_total": 0,
        "ordens_canceladas": 0,
        "falhas": [],
        "detalhes": [],
    }

    processadas_com_98 = 0
    for it in ordens:
        oid = str(it.get("codOrdemJudicial") or "").strip()
        proto = str(it.get("protocolo") or oid)
        proc = str(it.get("codProcesso") or "")
        ts = it.get("dataProtocolo")
        dt_txt = datetime.fromtimestamp(ts / 1000.0).strftime("%d/%m/%Y") if ts else "?"

        r = cancelar_somente_nao_respostas_ordem(
            oid,
            token=tok,
            identidade=identidade,
            executar=executar,
        )
        if not r["ok"]:
            resumo["falhas"].append({"id_ordem": oid, "protocolo": proto, "processo": proc, "erro": r["erro"]})
            continue

        if r["pulada_com_bloqueio"]:
            resumo["puladas_com_bloqueio"] += 1
            print(
                f"  [PULADA_BLOQUEIO] {dt_txt} | proc={proc} | proto={proto} | "
                f"bloqueios={r['bloqueios_encontrados']} | (98)={r['nao_respostas']}"
            )
            continue

        if r["nao_respostas"] > 0 or r["ja_aguardando"]:
            resumo["ordens_com_98"] += 1
            resumo["instituicoes_98_total"] += r["nao_respostas"]
            if r["protocolada"]:
                resumo["ordens_canceladas"] += 1
            resumo["detalhes"].append(
                {
                    "id_ordem": oid,
                    "protocolo": proto,
                    "processo": proc,
                    "data": dt_txt,
                    "nao_respostas": r["nao_respostas"],
                    "protocolada": r["protocolada"],
                    "marcada_lida": r["marcada_lida"],
                }
            )
            print(
                f"  [{resumo['modo']}] {dt_txt} | proc={proc} | proto={proto} | "
                f"(98)={r['nao_respostas']} | bloqueios=0 | protocolada={r['protocolada']}"
            )
            processadas_com_98 += 1
            if limite > 0 and processadas_com_98 >= limite:
                break

    return resumo


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Cancela em lote ordens (98) Não-Resposta no SISBAJUD via API, filtrando por vara e idade."
    )
    parser.add_argument("--vara", default=VARA_PADRAO, help=f"Código da vara/órgão CNJ (padrão: {VARA_PADRAO}).")
    parser.add_argument("--dias", type=int, default=60, help="Idade mínima em dias (padrão: 60).")
    parser.add_argument("--dias-max", type=int, default=730, help="Janela máxima para trás em dias (padrão: 730).")
    parser.add_argument("--limite", type=int, default=0, help="Máximo de ordens com (98) a processar (0 = todas).")
    parser.add_argument("--dry-run", action="store_true", help="Somente simula e lista as ordens (padrão).")
    parser.add_argument("--executar", action="store_true", help="Efetivamente cancela e protocola as (98) Não-Resposta.")
    args = parser.parse_args(argv)

    executar = bool(args.executar) and not bool(args.dry_run)
    print(
        f"[SISB][NR] Modo={'EXECUTAR' if executar else 'DRY_RUN'} | "
        f"vara={args.vara} | idade>{args.dias}d (ate {args.dias_max}d) | limite={args.limite or 'todas'}"
    )
    res = executar_lote_cancelamento_nao_respostas(
        cod_vara=args.vara,
        dias_min=args.dias,
        dias_max=args.dias_max,
        executar=executar,
        limite=args.limite,
    )
    print(
        f"\n[RESUMO] varridas={res['ordens_varridas']} | puras_(98)={res['ordens_com_98']} | "
        f"puladas_com_bloqueio={res['puladas_com_bloqueio']} | "
        f"instituicoes_(98)={res['instituicoes_98_total']} | canceladas={res['ordens_canceladas']} | "
        f"falhas={len(res['falhas'])}"
    )
    return 0 if not res["falhas"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
