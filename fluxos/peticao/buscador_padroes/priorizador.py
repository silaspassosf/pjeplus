# -*- coding: utf-8 -*-
"""Priorizacao, analise de cobertura e geracao de relatorios de padroes de peticoes."""

from __future__ import annotations

import ast
import json
import logging
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .coleta_api import _raiz_projeto
from .matcher_modelos import clusterizar_atos_sem_modelo, normalizar_ascii
from .matcher_peticao import sintetizar_regex_cluster
from .tipos import OcorrenciaAnalisada, PadraoPriorizado, RelatorioPadroes

logger = logging.getLogger("peticao.buscador_padroes.priorizador")

_STOPWORDS_MODELO = {
    "geral",
    "conhecimento",
    "liquidacao",
    "execucao",
    "despacho",
    "decisao",
    "sentenca",
    "para",
    "pelo",
    "pela",
    "pelos",
    "pelas",
    "com",
    "sem",
    "dos",
    "das",
    "nos",
    "nas",
    "autos",
    "parte",
    "partes",
    "processo",
    "acao",
    "pedido",
    "requerimento",
    "peticao",
    "manifestacao",
    "ciencia",
    "prazo",
    "juizo",
}

_TERMOS_GENERICOS_COBERTURA = {
    "conhecimento",
    "liquidacao",
    "execucao",
    "manifestacao",
    "peticao",
    "despacho",
    "decisao",
    "sentenca",
    "analise",
    "apagar",
    "execucao_direta",
    "pericias",
    "recurso",
    "diretos",
    "triagem inicial",
    "aguardando cumprimento de acordo",
    "flag_apagar",
}

_FASES_IGNORAR = {"conhecimento", "liquidacao", "execucao"}


def _norm(texto: str) -> str:
    return re.sub(r"\s+", " ", normalizar_ascii(texto or "").lower()).strip()


def _tokens_significativos(texto: str, min_len: int = 4) -> List[str]:
    norm = _norm(texto)
    tokens = re.findall(r"[a-z0-9]+", norm)
    return [t for t in tokens if len(t) >= min_len and t not in _STOPWORDS_MODELO]


def _extrair_constante_str(node: Optional[ast.AST]) -> Optional[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _extrair_strings_ast(node: ast.AST) -> List[str]:
    encontrados: List[str] = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            valor = sub.value.strip()
            if len(valor) >= 2:
                encontrados.append(valor)
    return encontrados


def _extrair_acoes_ast(node: ast.AST) -> List[str]:
    acoes: List[str] = []
    vistos = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name):
            nome = sub.id
            if nome.startswith("ato_") or nome in {
                "checar_habilitacao",
                "agravo_peticao",
                "def_quesitos",
                "contesta_calc",
                "pet_apagar",
            }:
                if nome not in vistos:
                    vistos.add(nome)
                    acoes.append(nome)
        elif isinstance(sub, ast.Call):
            if isinstance(sub.func, ast.Name) and sub.func.id == "_gigs":
                obs = _extrair_constante_str(sub.args[2]) if len(sub.args) >= 3 else None
                rot = f"gigs({obs})" if obs else "gigs"
                if rot not in vistos:
                    vistos.add(rot)
                    acoes.append(rot)
    return acoes


def mapear_cobertura_peticao(caminho_regras: Optional[Path] = None) -> Dict[str, Any]:
    """Extrai dinamicamente wrappers e termos de Peticao/regras_execucao.py via AST."""
    caminho = Path(caminho_regras) if caminho_regras else (
        Path(__file__).resolve().parents[1] / "regras_execucao.py"
    )
    resultado: Dict[str, Any] = {
        "caminho": str(caminho),
        "wrappers": [],
        "regras_tabela": [],
        "regras_analise": [],
        "registry_patterns": [],
        "termos_cobertos": [],
    }

    if not caminho.exists():
        logger.warning("[COBERTURA] Arquivo de regras nao encontrado: %s", caminho)
        return resultado

    try:
        fonte = caminho.read_text(encoding="utf-8")
        arvore = ast.parse(fonte, filename=str(caminho))
    except Exception as exc:
        logger.warning("[COBERTURA] Falha ao parsear %s via AST: %s", caminho, exc)
        return resultado

    termos_set = set()

    for node in arvore.body:
        # 1) Wrappers ato_* = make_ato_wrapper(...)
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            func = node.value.func
            func_name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            if func_name == "make_ato_wrapper":
                alvos = [t.id for t in node.targets if isinstance(t, ast.Name)]
                if not alvos:
                    continue
                kwargs = {kw.arg: kw.value for kw in node.value.keywords if kw.arg}
                modelo_nome = _extrair_constante_str(kwargs.get("modelo_nome"))
                conclusao_tipo = _extrair_constante_str(kwargs.get("conclusao_tipo"))
                descricao = _extrair_constante_str(kwargs.get("descricao"))
                for alvo in alvos:
                    resultado["wrappers"].append(
                        {
                            "nome": alvo,
                            "modelo_nome": modelo_nome or "",
                            "modelo_nome_norm": _norm(modelo_nome or ""),
                            "conclusao_tipo": conclusao_tipo or "",
                            "descricao": descricao or "",
                            "descricao_norm": _norm(descricao or ""),
                        }
                    )

        # 2) peticao_registry.register(pattern, bucket, ...)
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call = node.value
            if (
                isinstance(call.func, ast.Attribute)
                and call.func.attr == "register"
                and isinstance(call.func.value, ast.Name)
                and call.func.value.id == "peticao_registry"
                and len(call.args) >= 2
            ):
                padrao = _extrair_constante_str(call.args[0])
                bucket = _extrair_constante_str(call.args[1]) or ""
                if padrao:
                    resultado["registry_patterns"].append(
                        {"bucket": bucket, "pattern": padrao, "pattern_norm": _norm(padrao)}
                    )

        # 3) _regras e _detectar_acao_analise
        elif isinstance(node, ast.FunctionDef) and node.name == "_regras":
            for sub in ast.walk(node):
                if isinstance(sub, ast.Return) and isinstance(sub.value, ast.List):
                    for elt in sub.value.elts:
                        if not isinstance(elt, ast.Tuple) or len(elt.elts) < 3:
                            continue
                        bucket = _extrair_constante_str(elt.elts[0]) or ""
                        cond_node = elt.elts[1]
                        acao_node = elt.elts[2]
                        brutos = _extrair_strings_ast(cond_node)
                        termos_norm: List[str] = []
                        for s in brutos:
                            sn = _norm(s)
                            if not sn or sn in _TERMOS_GENERICOS_COBERTURA or sn in _FASES_IGNORAR:
                                continue
                            if sn not in termos_norm:
                                termos_norm.append(sn)
                                termos_set.add(sn)
                        acoes = _extrair_acoes_ast(acao_node)
                        if termos_norm or acoes:
                            desc_acoes = "+".join(acoes) if acoes else "sem_acao"
                            desc_termos = ", ".join(termos_norm[:4]) if termos_norm else "condicao_dinamica"
                            resultado["regras_tabela"].append(
                                {
                                    "origem": "_regras",
                                    "bucket": bucket,
                                    "termos": brutos,
                                    "termos_norm": termos_norm,
                                    "acoes": acoes,
                                    "rotulo": f"_regras[{bucket}]: {desc_acoes} ({desc_termos})",
                                }
                            )

        elif isinstance(node, ast.FunctionDef) and node.name == "_detectar_acao_analise":
            for stmt in node.body:
                if not isinstance(stmt, ast.If):
                    continue
                brutos = _extrair_strings_ast(stmt.test)
                termos_norm = []
                for s in brutos:
                    sn = _norm(s)
                    if not sn or sn in _TERMOS_GENERICOS_COBERTURA or sn in _FASES_IGNORAR:
                        continue
                    if sn not in termos_norm:
                        termos_norm.append(sn)
                        termos_set.add(sn)
                acoes = _extrair_acoes_ast(ast.Module(body=stmt.body, type_ignores=[]))
                if not acoes:
                    for s_body in _extrair_strings_ast(ast.Module(body=stmt.body, type_ignores=[])):
                        if s_body == "flag_apagar":
                            acoes.append("flag_apagar")
                if termos_norm:
                    desc_acoes = "+".join(acoes) if acoes else "acao_analise"
                    desc_termos = ", ".join(termos_norm[:4])
                    resultado["regras_analise"].append(
                        {
                            "origem": "_detectar_acao_analise",
                            "bucket": "analise",
                            "termos": brutos,
                            "termos_norm": termos_norm,
                            "acoes": acoes,
                            "rotulo": f"_detectar_acao_analise: {desc_acoes} ({desc_termos})",
                        }
                    )

    resultado["termos_cobertos"] = sorted(termos_set)
    return resultado


def _termo_casa_texto(termo_norm: str, texto_norm: str) -> bool:
    if not termo_norm or not texto_norm:
        return False
    # Suporta padroes regex simples presentes em _regras (ex: 'comprovante|deposito|pagamento|guia')
    if "|" in termo_norm:
        partes = [p.strip() for p in termo_norm.split("|") if len(p.strip()) >= 4]
        return any(_termo_casa_texto(p, texto_norm) for p in partes)
    if len(termo_norm) < 3:
        return False
    padrao = rf"(?<!\w){re.escape(termo_norm)}(?!\w)"
    return bool(re.search(padrao, texto_norm))


def verificar_cobertura(
    modelo_titulo: str,
    nucleo_id: str,
    termos: List[str],
    mapa_regras: Dict[str, Any],
) -> Tuple[bool, List[str]]:
    """Verifica se o par (modelo, nucleo/termos) ja tem cobertura em Peticao/regras_execucao.py."""
    relacionadas: List[str] = []
    vistos = set()

    def _add(item: str) -> None:
        if item and item not in vistos:
            vistos.add(item)
            relacionadas.append(item)

    modelo_norm = _norm(modelo_titulo)
    modelo_tokens = set(_tokens_significativos(modelo_titulo))
    nucleo_norm = _norm((nucleo_id or "").replace("_", " "))
    termos_norm = [_norm(t) for t in (termos or []) if t]
    alvo_nucleo = " ".join(p for p in [nucleo_norm, *termos_norm] if p)

    # 1) Comparacao por modelo_nome dos wrappers ato_*
    for w in mapa_regras.get("wrappers", []):
        mn = w.get("modelo_nome_norm") or ""
        if not mn:
            continue
        casou_modelo = False
        if len(mn) >= 4 and (mn in modelo_norm or (len(modelo_norm) >= 6 and modelo_norm in mn)):
            casou_modelo = True
        else:
            w_tokens = set(_tokens_significativos(mn))
            if len(w_tokens) >= 2 and w_tokens.issubset(modelo_tokens):
                casou_modelo = True
        if casou_modelo:
            _add(f"wrapper:{w['nome']} (modelo='{w['modelo_nome']}')")

    # 2) Comparacao por termos de _regras e _detectar_acao_analise
    for lista_chave in ("regras_tabela", "regras_analise"):
        for regra in mapa_regras.get(lista_chave, []):
            termos_regra = regra.get("termos_norm") or []
            if not termos_regra:
                continue
            for tr in termos_regra:
                if tr in _TERMOS_GENERICOS_COBERTURA:
                    continue
                if _termo_casa_texto(tr, alvo_nucleo):
                    _add(regra.get("rotulo") or f"{lista_chave}:{tr}")
                    break

    # 3) Registry patterns (se nada ainda casou, checa padroes registrados)
    if not relacionadas:
        for reg in mapa_regras.get("registry_patterns", []):
            pat = reg.get("pattern") or ""
            pat_norm = reg.get("pattern_norm") or ""
            if not pat or pat_norm in _TERMOS_GENERICOS_COBERTURA:
                continue
            try:
                if re.search(pat, alvo_nucleo, flags=re.IGNORECASE):
                    _add(f"registry[{reg.get('bucket', '')}]: /{pat}/")
            except re.error:
                continue

    return (len(relacionadas) > 0, relacionadas)


def _slug_identificador(texto: str, max_len: int = 24) -> str:
    norm = _norm(texto)
    slug = re.sub(r"[^a-z0-9]+", "_", norm).strip("_")
    if not slug:
        slug = "padrao"
    if slug[0].isdigit():
        slug = f"p_{slug}"
    return slug[:max_len].rstrip("_") or "padrao"


def _truncar(texto: str, limite: int = 240) -> str:
    limpo = re.sub(r"\s+", " ", (texto or "")).strip()
    if len(limpo) <= limite:
        return limpo
    return limpo[: max(0, limite - 3)].rstrip() + "..."


def _gerar_snippet_python(
    modelo_titulo: str,
    nucleo_id: str,
    nucleo_rotulo: str,
    tipo_ato_predominante: str,
    tipos_peticao: Dict[str, int],
    regex_sugerida: str,
) -> str:
    wrapper_nome = f"ato_{_slug_identificador(nucleo_id, 20)}"
    tipo_norm = _norm(tipo_ato_predominante)
    if "decis" in tipo_norm:
        conclusao = "Decisao"
    elif "senten" in tipo_norm:
        conclusao = "Sentenca"
    else:
        conclusao = "Despacho"

    modelo_sub = modelo_titulo.strip()
    if len(modelo_sub) > 48:
        modelo_sub = modelo_sub[:48].strip()
    modelo_esc = modelo_sub.replace("'", "\\'")
    desc_esc = (nucleo_rotulo or nucleo_id).replace("'", "\\'")
    regex_esc = (regex_sugerida or re.escape(nucleo_id.replace("_", " "))).replace('"""', '\\"\\"\\"')

    tipo_top = ""
    if tipos_peticao:
        tipo_top = max(tipos_peticao.items(), key=lambda kv: kv[1])[0]

    linhas = [
        f"# Wrapper sugerido para Peticao/regras_execucao.py ({nucleo_id})",
        f"{wrapper_nome} = make_ato_wrapper(",
        f"    conclusao_tipo='{conclusao}',",
        f"    modelo_nome='{modelo_esc}',",
        "    prazo=5,",
        "    marcar_pec=False,",
        "    movimento=None,",
        "    gigs=None,",
        "    marcar_primeiro_destinatario=False,",
        f"    descricao='{desc_esc}',",
        ")",
        "",
        "# Condicao sugerida em _detectar_acao_analise(texto, dados):",
        f"if re.search(r\"\"\"{regex_esc}\"\"\", texto, re.IGNORECASE):",
        f"    return (_w({wrapper_nome}),)",
    ]
    if tipo_top:
        linhas.append(f"# Tipo de peticao predominante observado: {tipo_top}")
    return "\n".join(linhas)


def _gerar_snippet_js(
    modelo_titulo: str,
    nucleo_id: str,
    nucleo_rotulo: str,
    tipos_peticao: Dict[str, int],
    regex_sugerida: str,
    pureza: float,
    repeticoes: int,
) -> str:
    tipo_top = ""
    if tipos_peticao:
        tipo_top = max(tipos_peticao.items(), key=lambda kv: kv[1])[0]
    regex_js = (regex_sugerida or re.escape(nucleo_id.replace("_", " "))).replace("\\", "\\\\").replace('"', '\\"')
    modelo_js = modelo_titulo.replace("\\", "\\\\").replace('"', '\\"')
    rotulo_js = (nucleo_rotulo or nucleo_id).replace("\\", "\\\\").replace('"', '\\"')
    tipo_js = tipo_top.replace("\\", "\\\\").replace('"', '\\"')

    return "\n".join(
        [
            "// Regra sugerida para Script/pjeactions/robo_peticao_regras.js",
            "{",
            f'  id: "{nucleo_id}",',
            f'  rotulo: "{rotulo_js}",',
            f'  tipoPeticao: "{tipo_js}",',
            f'  regexTexto: new RegExp("{regex_js}", "i"),',
            f'  modeloNome: "{modelo_js}",',
            f'  estatisticasDescoberta: {{ repeticoes: {repeticoes}, pureza: {round(pureza, 4)} }},',
            "},",
        ]
    )


def _selecionar_exemplos(grupo: Sequence[OcorrenciaAnalisada], limite: int = 8) -> List[Dict[str, Any]]:
    ordenados = sorted(
        grupo,
        key=lambda o: (
            -(o.match_modelo.score_final if o.match_modelo else 0.0),
            -(o.nucleo.score if o.nucleo else 0.0),
            o.ato.data_juntada or "",
        ),
    )
    escolhidos: List[OcorrenciaAnalisada] = []
    processos_vistos = set()
    sobra: List[OcorrenciaAnalisada] = []

    for oc in ordenados:
        cnj = oc.ato.numero_processo
        if cnj and cnj not in processos_vistos:
            processos_vistos.add(cnj)
            escolhidos.append(oc)
        else:
            sobra.append(oc)
        if len(escolhidos) >= limite:
            break

    if len(escolhidos) < limite:
        for oc in sobra:
            escolhidos.append(oc)
            if len(escolhidos) >= limite:
                break

    exemplos: List[Dict[str, Any]] = []
    for oc in escolhidos:
        pet = oc.peticao
        nuc = oc.nucleo
        mm = oc.match_modelo
        exemplos.append(
            {
                "numero_processo": oc.ato.numero_processo,
                "id_processo": oc.ato.id_processo,
                "id_documento_ato": oc.ato.id_documento,
                "data": oc.ato.data_juntada,
                "tipo_ato": oc.ato.tipo_documento,
                "fase_processual": oc.ato.fase_processual,
                "score_modelo": round(mm.score_final, 4) if mm else 0.0,
                "classificacao_modelo": mm.classificacao if mm else "",
                "id_documento_peticao": pet.id_documento if pet else None,
                "tipo_peticao": pet.tipo if pet else "",
                "titulo_peticao": pet.titulo if pet else "",
                "data_peticao": pet.data if pet else "",
                "eh_perito": bool(pet.eh_perito) if pet else False,
                "score_nucleo": round(nuc.score, 4) if nuc else 0.0,
                "metodo_nucleo": nuc.metodo if nuc else "",
                "origem_match": nuc.origem_match if nuc else "",
                "termos_casados": list(nuc.termos_casados) if nuc else [],
                "trecho_evidencia": _truncar(nuc.trecho_evidencia if nuc else "", 260),
                "trecho_pos_vistos": _truncar(
                    (mm.trecho_ato_pos_vistos if mm else "") or oc.ato.texto_pos_vistos,
                    260,
                ),
            }
        )
    return exemplos


def _chamar_sintetizar_regex_cluster(
    grupo: Sequence[OcorrenciaAnalisada],
    nucleo_id: str,
    regex_base: str,
) -> Tuple[str, List[str], float]:
    """Invoca sintetizar_regex_cluster garantindo compatibilidade com assinatura do modulo irmao."""
    peticoes_obj = [o.peticao for o in grupo if o.peticao is not None]
    try:
        res = sintetizar_regex_cluster(
            peticoes_obj,
            nucleo_id=nucleo_id,
            regex_base=regex_base,
        )
        if isinstance(res, tuple) and len(res) == 3:
            regex_sug, termos_freq, recall = res
            return str(regex_sug or ""), list(termos_freq or []), float(recall or 0.0)
    except TypeError:
        # Fallback caso o irmao espere lista de textos puros
        textos = [
            (p.secao_requerimentos or p.texto_limpo or p.texto_bruto or "")
            for p in peticoes_obj
        ]
        try:
            res = sintetizar_regex_cluster(textos, nucleo_id=nucleo_id, regex_base=regex_base)
            if isinstance(res, tuple) and len(res) == 3:
                regex_sug, termos_freq, recall = res
                return str(regex_sug or ""), list(termos_freq or []), float(recall or 0.0)
        except Exception as exc:
            logger.warning("[PRIORIZADOR] Fallback sintetizar_regex_cluster falhou (%s): %s", nucleo_id, exc)
    except Exception as exc:
        logger.warning("[PRIORIZADOR] Erro ao sintetizar regex para %s: %s", nucleo_id, exc)

    # Fallback deterministico local caso a chamada externa falhe
    termos_counter: Counter = Counter()
    for oc in grupo:
        if oc.nucleo:
            for t in oc.nucleo.termos_casados:
                if t:
                    termos_counter[t] += 1
    termos_top = [t for t, _ in termos_counter.most_common(10)]
    return regex_base, termos_top, 0.0


def _mapear_wrappers_ato_externos(raiz: Path) -> List[Dict[str, str]]:
    """Extrai wrappers make_ato_wrapper de atos/wrappers_ato.py via AST."""
    caminho = raiz / "atos" / "wrappers_ato.py"
    wrappers: List[Dict[str, str]] = []
    if not caminho.is_file():
        return wrappers
    try:
        arvore = ast.parse(caminho.read_text(encoding="utf-8"), filename=str(caminho))
    except Exception:
        return wrappers
    for node in arvore.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            func = node.value.func
            fn = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            if fn != "make_ato_wrapper":
                continue
            kwargs = {kw.arg: kw.value for kw in node.value.keywords if kw.arg}
            mn = _extrair_constante_str(kwargs.get("modelo_nome")) or ""
            desc = _extrair_constante_str(kwargs.get("descricao")) or ""
            conc = _extrair_constante_str(kwargs.get("conclusao_tipo")) or ""
            for t in node.targets:
                if isinstance(t, ast.Name):
                    wrappers.append(
                        {
                            "nome": t.id,
                            "modelo_nome": mn,
                            "modelo_nome_norm": _norm(mn),
                            "descricao": desc,
                            "conclusao_tipo": conc,
                        }
                    )
    return wrappers


def _mapear_acoes_robopje(raiz: Path) -> List[Dict[str, str]]:
    """Extrai acoes de despacho/decisao/sentenca do catalogo padrao do RoboPJE."""
    caminho = raiz / "RoboPJE" / "src" / "core" / "config" / "catalogo-padrao.ts"
    acoes: List[Dict[str, str]] = []
    if not caminho.is_file():
        return acoes
    try:
        texto = caminho.read_text(encoding="utf-8")
    except Exception:
        return acoes
    # Captura blocos { ... "tipo": "acao", "id": "...", "categoria": "...", "nome": "...", ... "modelo": "..." }
    for m in re.finditer(
        r'"tipo"\s*:\s*"acao"\s*,\s*"id"\s*:\s*"([^"]+)"\s*,\s*"categoria"\s*:\s*"([^"]+)"\s*,\s*"nome"\s*:\s*"([^"]+)"[\s\S]{0,900}?"modelo"\s*:\s*"([^"]*)"',
        texto,
    ):
        aid, cat, nome, modelo = m.group(1), m.group(2), m.group(3), m.group(4)
        if modelo.strip():
            acoes.append(
                {
                    "id": aid,
                    "categoria": cat,
                    "nome": nome,
                    "modelo": modelo.strip(),
                    "modelo_norm": _norm(modelo),
                }
            )
    return acoes


def _modelo_bate_lista(modelo_titulo: str, itens: Sequence[Dict[str, str]], chave_norm: str) -> List[str]:
    mn_alvo = _norm(modelo_titulo)
    toks_alvo = set(_tokens_significativos(modelo_titulo))
    achados: List[str] = []
    vistos = set()
    for it in itens:
        cand = it.get(chave_norm) or ""
        if not cand or len(cand) < 3:
            continue
        bate = False
        if len(cand) >= 4 and (cand in mn_alvo or (len(mn_alvo) >= 6 and mn_alvo in cand)):
            bate = True
        else:
            ct = set(_tokens_significativos(cand))
            if len(ct) >= 2 and ct.issubset(toks_alvo):
                bate = True
        if bate:
            rot = f"{it.get('nome', '')} ({it.get('modelo_nome') or it.get('modelo') or ''})"
            if rot not in vistos:
                vistos.add(rot)
                achados.append(rot)
    return achados


def priorizar_padroes(
    ocorrencias: List[OcorrenciaAnalisada],
    parametros: Dict[str, Any],
    min_repeticoes: int = 2,
    caminho_regras: Optional[Path] = None,
) -> RelatorioPadroes:
    """Agrupa, prioriza por repeticoes/pureza, ranqueia modelos (exato+alterado) e clusteriza sem_modelo."""
    min_rep = max(1, int(min_repeticoes))
    raiz = _raiz_projeto()
    mapa_regras = mapear_cobertura_peticao(caminho_regras)
    wrappers_ato = _mapear_wrappers_ato_externos(raiz)
    acoes_robopje = _mapear_acoes_robopje(raiz)

    grupos_pares: Dict[Tuple[int, str], List[OcorrenciaAnalisada]] = defaultdict(list)
    por_modelo: Dict[int, List[OcorrenciaAnalisada]] = defaultdict(list)
    sem_peticao_por_modelo: Dict[int, List[OcorrenciaAnalisada]] = defaultdict(list)
    atos_sem_modelo: List[Dict[str, Any]] = []
    erros: List[Dict[str, Any]] = []

    dist_tipos_ato: Counter = Counter()
    dist_classif_modelo: Counter = Counter()
    dist_vinculos_pet: Counter = Counter()
    total_com_vistos = 0
    total_com_modelo = 0
    total_com_peticao = 0
    total_com_peticao_global = 0
    total_sem_peticao_global = 0

    for oc in ocorrencias:
        dist_tipos_ato[oc.ato.tipo_documento or "(desconhecido)"] += 1
        if oc.ato.tem_vistos:
            total_com_vistos += 1

        if oc.match_modelo:
            dist_classif_modelo[oc.match_modelo.classificacao or "sem_modelo"] += 1
        else:
            dist_classif_modelo["sem_modelo"] += 1

        if oc.peticao and oc.peticao.encontrada:
            total_com_peticao_global += 1
            dist_vinculos_pet[oc.peticao.vinculo or "direto"] += 1
        elif oc.peticao is not None:
            total_sem_peticao_global += 1
            dist_vinculos_pet[f"ausente:{oc.peticao.motivo_ausencia or 'desconhecido'}"] += 1

        if oc.erro:
            erros.append(
                {
                    "numero_processo": oc.ato.numero_processo,
                    "id_processo": oc.ato.id_processo,
                    "id_documento": oc.ato.id_documento,
                    "erro": oc.erro,
                }
            )
            if not oc.match_modelo or not oc.match_modelo.corresponde:
                continue

        if oc.match_modelo and oc.match_modelo.corresponde:
            total_com_modelo += 1
            modelo_id_ef = int(
                oc.match_modelo.modelo_id_efetivo
                if oc.match_modelo.modelo_id_efetivo is not None
                else (oc.match_modelo.modelo_id or 0)
            )
            por_modelo[modelo_id_ef].append(oc)
            if oc.peticao and oc.peticao.encontrada and oc.nucleo:
                total_com_peticao += 1
                grupos_pares[(modelo_id_ef, oc.nucleo.nucleo_id)].append(oc)
            else:
                sem_peticao_por_modelo[modelo_id_ef].append(oc)
        else:
            mm = oc.match_modelo
            top_cand = (mm.candidatos_top[0] if mm and mm.candidatos_top else {}) or {}
            melhor_titulo = (
                top_cand.get("titulo")
                or top_cand.get("modelo_titulo")
                or (mm.modelo_titulo if mm else "")
                or ""
            )
            melhor_pasta = (
                top_cand.get("pasta")
                or top_cand.get("caminho_pasta")
                or (mm.modelo_pasta if mm else "")
                or ""
            )
            melhor_score = (
                top_cand.get("score")
                if top_cand.get("score") is not None
                else (mm.score_final if mm else 0.0)
            )
            atos_sem_modelo.append(
                {
                    "numero_processo": oc.ato.numero_processo,
                    "id_processo": oc.ato.id_processo,
                    "id_documento": oc.ato.id_documento,
                    "tipo_documento": oc.ato.tipo_documento,
                    "data_juntada": oc.ato.data_juntada,
                    "fase_processual": oc.ato.fase_processual,
                    "classificacao": mm.classificacao if mm else "sem_modelo",
                    "melhor_candidato": melhor_titulo,
                    "melhor_pasta": melhor_pasta,
                    "melhor_score": round(float(melhor_score or 0.0), 4),
                    "tem_vistos": oc.ato.tem_vistos,
                    "peticao_encontrada": bool(oc.peticao and oc.peticao.encontrada),
                    "peticao_tipo": oc.peticao.tipo if oc.peticao else "",
                    "peticao_titulo": oc.peticao.titulo if oc.peticao else "",
                    "peticao_vinculo": oc.peticao.vinculo if oc.peticao else "",
                    "nucleo_id": oc.nucleo.nucleo_id if oc.nucleo else "",
                    "nucleo_rotulo": oc.nucleo.rotulo if oc.nucleo else "",
                    "trecho_pos_vistos": _truncar(
                        (mm.trecho_ato_pos_vistos if mm else "")
                        or oc.ato.texto_pos_vistos
                        or oc.ato.texto_completo,
                        240,
                    ),
                }
            )

    atos_sem_modelo.sort(key=lambda x: (-x["melhor_score"], x["numero_processo"]))

    # Ranking de modelos mais usados (exato + alto + parcial) cruzado com wrappers_ato e RoboPJE
    ranking_modelos_usados: List[Dict[str, Any]] = []
    for mod_id, itens in por_modelo.items():
        titulos = Counter(i.match_modelo.modelo_titulo for i in itens if i.match_modelo.modelo_titulo)
        pastas = Counter(i.match_modelo.modelo_pasta for i in itens if i.match_modelo.modelo_pasta)
        classifs = Counter(i.match_modelo.classificacao for i in itens)
        tipos_ato = Counter(i.ato.tipo_documento for i in itens if i.ato.tipo_documento)
        fases = Counter(i.ato.fase_processual or "(nao informada)" for i in itens)
        nucleos = Counter(i.nucleo.nucleo_id for i in itens if i.nucleo)
        vinculos = Counter((i.peticao.vinculo if i.peticao and i.peticao.encontrada else "ausente") for i in itens)
        titulo_top = titulos.most_common(1)[0][0] if titulos else f"Modelo #{mod_id}"
        pasta_top = pastas.most_common(1)[0][0] if pastas else ""
        em_wrappers = _modelo_bate_lista(titulo_top, wrappers_ato, "modelo_nome_norm")
        em_pet_wrappers = _modelo_bate_lista(titulo_top, mapa_regras.get("wrappers", []), "modelo_nome_norm")
        em_robopje = _modelo_bate_lista(titulo_top, acoes_robopje, "modelo_norm")
        ranking_modelos_usados.append(
            {
                "modelo_id_efetivo": mod_id,
                "modelo_titulo": titulo_top,
                "modelo_pasta": pasta_top,
                "total": len(itens),
                "processos_unicos": len({i.ato.numero_processo for i in itens if i.ato.numero_processo}),
                "exato": classifs.get("exato", 0),
                "alto": classifs.get("alto", 0),
                "parcial": classifs.get("parcial", 0),
                "alterados": classifs.get("alto", 0) + classifs.get("parcial", 0),
                "score_medio": round(sum(i.match_modelo.score_final for i in itens) / len(itens), 4),
                "tipos_ato": dict(tipos_ato.most_common()),
                "fases": dict(fases.most_common()),
                "nucleos_top": dict(nucleos.most_common(5)),
                "vinculos_peticao": dict(vinculos.most_common()),
                "em_wrappers_ato": em_wrappers,
                "em_peticao_wrappers": em_pet_wrappers,
                "em_robopje_acoes": em_robopje,
            }
        )
    ranking_modelos_usados.sort(key=lambda x: (-x["total"], -x["processos_unicos"], x["modelo_titulo"]))

    # Clusters de atos sem modelo na arvore do PJe (candidatos a novos modelos!)
    clusters_sem_modelo = clusterizar_atos_sem_modelo(
        ocorrencias,
        limiar_cluster=0.52,
        min_repeticoes=min_rep,
    )

    # Resumo de modelos sem peticao anterior
    modelos_sem_peticao: List[Dict[str, Any]] = []
    for mod_id, itens in sem_peticao_por_modelo.items():
        amostra = itens[0]
        motivos = Counter(
            (i.peticao.motivo_ausencia if i.peticao and i.peticao.motivo_ausencia else "sem_peticao_anterior")
            for i in itens
        )
        processos = sorted({i.ato.numero_processo for i in itens if i.ato.numero_processo})
        modelos_sem_peticao.append(
            {
                "modelo_id_efetivo": mod_id,
                "modelo_titulo": amostra.match_modelo.modelo_titulo,
                "modelo_pasta": amostra.match_modelo.modelo_pasta,
                "ocorrencias": len(itens),
                "processos_unicos": len(processos),
                "motivos": dict(motivos.most_common()),
                "processos": processos[:15],
            }
        )
    modelos_sem_peticao.sort(key=lambda x: (-x["ocorrencias"], x["modelo_titulo"]))

    # Total de ocorrencias por nucleo entre atos que casaram modelo (para pureza_modelo)
    total_por_nucleo: Counter = Counter()
    for (_, nuc_id), grupo in grupos_pares.items():
        total_por_nucleo[nuc_id] += len(grupo)

    padroes_recorrentes: List[PadraoPriorizado] = []
    padroes_unicos: List[PadraoPriorizado] = []

    for (modelo_id_ef, nucleo_id), grupo in grupos_pares.items():
        repeticoes = len(grupo)
        processos_unicos = len({o.ato.numero_processo for o in grupo if o.ato.numero_processo}) or repeticoes
        score_medio_modelo = round(
            sum(o.match_modelo.score_final for o in grupo) / repeticoes, 4
        )
        score_medio_nucleo = round(
            sum((o.nucleo.score if o.nucleo else 0.0) for o in grupo) / repeticoes, 4
        )
        pureza_modelo = round(repeticoes / max(1, total_por_nucleo[nucleo_id]), 4)

        titulos_modelo = Counter(o.match_modelo.modelo_titulo for o in grupo if o.match_modelo.modelo_titulo)
        pastas_modelo = Counter(o.match_modelo.modelo_pasta for o in grupo if o.match_modelo.modelo_pasta)
        rotulos_nucleo = Counter(o.nucleo.rotulo for o in grupo if o.nucleo and o.nucleo.rotulo)
        regexes_nucleo = Counter(
            o.nucleo.regex_utilizada for o in grupo if o.nucleo and o.nucleo.regex_utilizada
        )
        tipos_ato_grupo = Counter(o.ato.tipo_documento for o in grupo if o.ato.tipo_documento)

        modelo_titulo = titulos_modelo.most_common(1)[0][0] if titulos_modelo else f"Modelo #{modelo_id_ef}"
        modelo_pasta = pastas_modelo.most_common(1)[0][0] if pastas_modelo else ""
        nucleo_rotulo = rotulos_nucleo.most_common(1)[0][0] if rotulos_nucleo else nucleo_id
        regex_mais_comum = regexes_nucleo.most_common(1)[0][0] if regexes_nucleo else ""
        tipo_ato_predom = tipos_ato_grupo.most_common(1)[0][0] if tipos_ato_grupo else "Despacho"

        tipos_peticao = dict(
            Counter(
                (o.peticao.tipo or "(sem tipo)") for o in grupo if o.peticao
            ).most_common()
        )
        fases_proc = dict(
            Counter(
                (o.ato.fase_processual or "(nao informada)") for o in grupo
            ).most_common()
        )

        regex_sug, termos_freq, recall_cluster = _chamar_sintetizar_regex_cluster(
            grupo,
            nucleo_id=nucleo_id,
            regex_base=regex_mais_comum,
        )
        if not termos_freq:
            termos_c = Counter(
                t for o in grupo if o.nucleo for t in o.nucleo.termos_casados if t
            )
            termos_freq = [t for t, _ in termos_c.most_common(10)]

        termos_para_cobertura = list(termos_freq) + list(tipos_peticao.keys())
        ja_coberto, regras_rel = verificar_cobertura(
            modelo_titulo=modelo_titulo,
            nucleo_id=nucleo_id,
            termos=termos_para_cobertura,
            mapa_regras=mapa_regras,
        )

        prioridade_score = round(
            repeticoes
            * (0.45 + 0.55 * pureza_modelo)
            * max(0.5, score_medio_modelo)
            * (1.15 if not ja_coberto else 1.0),
            3,
        )

        if repeticoes < min_rep:
            faixa = "UNICA"
        elif repeticoes >= 5 and pureza_modelo >= 0.70:
            faixa = "CRITICA"
        elif repeticoes >= 3:
            faixa = "ALTA"
        else:
            faixa = "MEDIA"

        snippet_py = _gerar_snippet_python(
            modelo_titulo=modelo_titulo,
            nucleo_id=nucleo_id,
            nucleo_rotulo=nucleo_rotulo,
            tipo_ato_predominante=tipo_ato_predom,
            tipos_peticao=tipos_peticao,
            regex_sugerida=regex_sug,
        )
        snippet_js = _gerar_snippet_js(
            modelo_titulo=modelo_titulo,
            nucleo_id=nucleo_id,
            nucleo_rotulo=nucleo_rotulo,
            tipos_peticao=tipos_peticao,
            regex_sugerida=regex_sug,
            pureza=pureza_modelo,
            repeticoes=repeticoes,
        )

        exemplos = _selecionar_exemplos(grupo, limite=8)

        padrao = PadraoPriorizado(
            rank=0,
            prioridade_score=prioridade_score,
            faixa_prioridade=faixa,
            modelo_id_efetivo=modelo_id_ef,
            modelo_titulo=modelo_titulo,
            modelo_pasta=modelo_pasta,
            nucleo_id=nucleo_id,
            nucleo_rotulo=nucleo_rotulo,
            repeticoes=repeticoes,
            processos_unicos=processos_unicos,
            score_medio_modelo=score_medio_modelo,
            score_medio_nucleo=score_medio_nucleo,
            pureza_modelo=pureza_modelo,
            tipos_peticao=tipos_peticao,
            fases_processuais=fases_proc,
            termos_frequentes=termos_freq,
            regex_fuzzy_sugerida=regex_sug,
            recall_regex_cluster=round(float(recall_cluster), 4),
            ja_coberto_em_peticao=ja_coberto,
            regras_existentes_relacionadas=regras_rel,
            snippet_regra_python=snippet_py,
            snippet_regra_js=snippet_js,
            exemplos=exemplos,
        )

        if repeticoes >= min_rep:
            padroes_recorrentes.append(padrao)
        else:
            padroes_unicos.append(padrao)

    # Ordenacao estrita: prioriza repeticoes antes de desempates
    padroes_recorrentes.sort(
        key=lambda p: (
            -p.repeticoes,
            -p.prioridade_score,
            -p.pureza_modelo,
            -p.score_medio_modelo,
        )
    )
    for idx, p in enumerate(padroes_recorrentes, start=1):
        p.rank = idx

    padroes_unicos.sort(
        key=lambda p: (
            -p.score_medio_modelo,
            -p.score_medio_nucleo,
            p.modelo_titulo,
        )
    )
    for idx, p in enumerate(padroes_unicos, start=1):
        p.rank = idx

    total_atos = len(ocorrencias)
    total_casos_recorrentes = sum(p.repeticoes for p in padroes_recorrentes)
    total_oportunidades_novas = sum(1 for p in padroes_recorrentes if not p.ja_coberto_em_peticao)
    total_casos_oportunidades = sum(
        p.repeticoes for p in padroes_recorrentes if not p.ja_coberto_em_peticao
    )

    estatisticas: Dict[str, Any] = {
        "total_atos": total_atos,
        "total_com_vistos": total_com_vistos,
        "total_com_modelo": total_com_modelo,
        "taxa_match_modelo": round(total_com_modelo / total_atos, 4) if total_atos else 0.0,
        "total_com_peticao_anterior": total_com_peticao,
        "total_com_peticao_global": total_com_peticao_global,
        "taxa_peticao_global": round(total_com_peticao_global / total_atos, 4) if total_atos else 0.0,
        "total_sem_peticao_anterior": sum(m["ocorrencias"] for m in modelos_sem_peticao),
        "total_sem_peticao_global": total_sem_peticao_global,
        "total_sem_modelo": len(atos_sem_modelo),
        "total_clusters_sem_modelo": len(clusters_sem_modelo),
        "total_modelos_distintos_usados": len(ranking_modelos_usados),
        "total_pares_recorrentes": len(padroes_recorrentes),
        "total_pares_unicos": len(padroes_unicos),
        "total_casos_em_recorrentes": total_casos_recorrentes,
        "total_oportunidades_novas": total_oportunidades_novas,
        "total_casos_oportunidades_novas": total_casos_oportunidades,
        "distribuicao_tipos_ato": dict(dist_tipos_ato.most_common()),
        "distribuicao_classificacao_modelo": dict(dist_classif_modelo.most_common()),
        "distribuicao_vinculos_peticao": dict(dist_vinculos_pet.most_common()),
        "total_erros": len(erros),
        "erros": erros[:50],
    }

    return RelatorioPadroes(
        gerado_em=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        parametros=dict(parametros),
        estatisticas=estatisticas,
        padroes_recorrentes=padroes_recorrentes,
        padroes_unicos=padroes_unicos,
        ranking_modelos_usados=ranking_modelos_usados,
        clusters_sem_modelo=clusters_sem_modelo,
        modelos_sem_peticao_anterior=modelos_sem_peticao,
        atos_sem_modelo_correspondente=atos_sem_modelo,
        ocorrencias=list(ocorrencias),
    )


def _md_cell(texto: Any, limite: int = 120) -> str:
    s = str(texto if texto is not None else "")
    s = re.sub(r"\s+", " ", s).strip()
    if limite and len(s) > limite:
        s = s[: max(0, limite - 3)].rstrip() + "..."
    return s.replace("|", "\\|")


def _fmt_pct(valor: float) -> str:
    return f"{valor * 100:.1f}%"


def _fmt_dict_contagem(dados: Dict[str, int], limite: int = 6) -> str:
    if not dados:
        return "-"
    itens = sorted(dados.items(), key=lambda kv: (-kv[1], kv[0]))[:limite]
    return ", ".join(f"{k} ({v})" for k, v in itens)


def renderizar_relatorio_markdown(relatorio: RelatorioPadroes) -> str:
    """Renderiza o relatorio completo de padroes em Markdown estruturado (PT-BR)."""
    est = relatorio.estatisticas or {}
    par = relatorio.parametros or {}
    linhas: List[str] = []

    linhas.append("# Buscador Automatico de Padroes de Peticoes -> Modelos PJe")
    linhas.append("")
    linhas.append(f"- **Gerado em:** `{relatorio.gerado_em}`")
    if par:
        resumo_params = [
            f"`{k}={v}`"
            for k, v in par.items()
            if v is not None and k not in {"reanalisar_json"}
        ]
        if par.get("reanalisar_json"):
            resumo_params.append(f"`reanalisar_json={par['reanalisar_json']}`")
        linhas.append(f"- **Parametros:** {', '.join(resumo_params)}")
    linhas.append("")

    # Metricas Globais
    linhas.append("## Metricas Globais")
    linhas.append("")
    linhas.append("| Metrica | Valor |")
    linhas.append("|---|---|")
    linhas.append(f"| Total de atos analisados | {est.get('total_atos', 0)} |")
    linhas.append(f"| Atos com marcador 'Vistos' | {est.get('total_com_vistos', 0)} |")
    linhas.append(
        f"| Atos com modelo correspondente | {est.get('total_com_modelo', 0)} "
        f"({_fmt_pct(float(est.get('taxa_match_modelo', 0.0)))}) |"
    )
    linhas.append(
        f"| Peticao anterior localizada (todos os atos) | {est.get('total_com_peticao_global', est.get('total_com_peticao_anterior', 0))} "
        f"({_fmt_pct(float(est.get('taxa_peticao_global', 0.0)))}) |"
    )
    linhas.append(f"| Atos com modelo + peticao anterior | {est.get('total_com_peticao_anterior', 0)} |")
    linhas.append(f"| Atos com modelo sem peticao anterior | {est.get('total_sem_peticao_anterior', 0)} |")
    linhas.append(f"| Atos sem correspondencia de modelo | {est.get('total_sem_modelo', 0)} ({est.get('total_clusters_sem_modelo', 0)} clusters recorrentes) |")
    linhas.append(
        f"| Padroes recorrentes (clusters) | {est.get('total_pares_recorrentes', 0)} "
        f"({est.get('total_casos_em_recorrentes', 0)} ocorrencias) |"
    )
    linhas.append(
        f"| Oportunidades novas (nao cobertas em Peticao/) | {est.get('total_oportunidades_novas', 0)} "
        f"({est.get('total_casos_oportunidades_novas', 0)} ocorrencias) |"
    )
    linhas.append(f"| Padroes unicos (abaixo do minimo) | {est.get('total_pares_unicos', 0)} |")
    linhas.append(f"| Erros de coleta/analise | {est.get('total_erros', 0)} |")
    linhas.append("")

    dist_tipos = est.get("distribuicao_tipos_ato") or {}
    dist_classif = est.get("distribuicao_classificacao_modelo") or {}
    dist_vinc = est.get("distribuicao_vinculos_peticao") or {}
    if dist_tipos:
        linhas.append(f"- **Distribuicao por tipo de ato:** {_fmt_dict_contagem(dist_tipos, 10)}")
    if dist_classif:
        linhas.append(f"- **Classificacao dos matches de modelo:** {_fmt_dict_contagem(dist_classif, 10)}")
    if dist_vinc:
        linhas.append(f"- **Vinculo da peticao anterior:** {_fmt_dict_contagem(dist_vinc, 10)}")
    linhas.append("")

    # Ranking de Modelos Mais Usados (exato + alto + parcial) vs RoboPJE e wrappers_ato
    if relatorio.ranking_modelos_usados:
        linhas.append("## Modelos Mais Usados (Exato + Alterados) vs RoboPJE e `wrappers_ato.py`")
        linhas.append("")
        linhas.append("| # | Total (Proc.) | Exato / Alt. | Score | Modelo PJe | wrappers_ato | RoboPJE | Top Nucleos |")
        linhas.append("|---:|---:|---|---:|---|---|---|---|")
        for idx_m, m in enumerate(relatorio.ranking_modelos_usados[:50], start=1):
            w_txt = ", ".join((m.get("em_wrappers_ato") or [])[:2]) or "NAO"
            r_txt = ", ".join((m.get("em_robopje_acoes") or [])[:2]) or "NAO"
            linhas.append(
                f"| {idx_m} | {m['total']} ({m['processos_unicos']}) | "
                f"{m['exato']} / {m['alterados']} | {m['score_medio']:.2f} | "
                f"{_md_cell(m['modelo_titulo'], 65)} | {_md_cell(w_txt, 35)} | {_md_cell(r_txt, 35)} | "
                f"{_md_cell(_fmt_dict_contagem(m.get('nucleos_top') or {}, 3), 50)} |"
            )
        linhas.append("")

    # Clusters de atos recorrentes sem modelo na arvore do PJe
    if relatorio.clusters_sem_modelo:
        linhas.append("## Clusters de Atos Recorrentes SEM Modelo na Arvore do PJe (Candidatos a Novos Modelos)")
        linhas.append("")
        linhas.append("| Cluster | Rep. (Proc.) | Tipo | Peticao Top | Melhor Candidato Arvore (Score) | Trecho Representativo |")
        linhas.append("|---:|---:|---|---|---|---|")
        for cl in relatorio.clusters_sem_modelo[:35]:
            cand_txt = f"{cl.get('melhor_candidato_arvore') or '-'} ({float(cl.get('score_medio_arvore', 0.0)):.2f})"
            linhas.append(
                f"| #{cl.get('cluster_id', 0)} | {cl.get('repeticoes', 0)} ({cl.get('processos_unicos', 0)}) | "
                f"{_md_cell(cl.get('tipo_ato_predominante', ''), 16)} | "
                f"{_md_cell(cl.get('nucleo_peticao_top', '-'), 38)} | "
                f"{_md_cell(cand_txt, 45)} | "
                f"{_md_cell(cl.get('texto_representativo', ''), 130)} |"
            )
        linhas.append("")

    # Ranking Prioritario — Casos de Repeticao
    linhas.append("## Ranking Prioritario — Casos de Repeticao (Modelo X diante do Padrao Y da Peticao)")
    linhas.append("")
    if not relatorio.padroes_recorrentes:
        linhas.append("Nenhum padrao recorrente atingiu o minimo de repeticoes configurado.")
        linhas.append("")
    else:
        linhas.append(
            "| Rank | Faixa | Rep. (Proc.) | Pureza | Score Mod. | Prioridade | Coberto Peticao/ | Padrao da Peticao (Nucleo) | Modelo PJe |"
        )
        linhas.append("|---:|---|---:|---:|---:|---:|---|---|---|")
        for p in relatorio.padroes_recorrentes:
            cob_txt = "Sim" if p.ja_coberto_em_peticao else "NAO (oportunidade)"
            linhas.append(
                f"| {p.rank} | {p.faixa_prioridade} | {p.repeticoes} ({p.processos_unicos}) | "
                f"{_fmt_pct(p.pureza_modelo)} | {p.score_medio_modelo:.2f} | {p.prioridade_score:.2f} | "
                f"{cob_txt} | {_md_cell(f'{p.nucleo_rotulo} [{p.nucleo_id}]', 65)} | "
                f"{_md_cell(p.modelo_titulo, 75)} |"
            )
        linhas.append("")

        # Fichas detalhadas
        for p in relatorio.padroes_recorrentes:
            status_cob = (
                f"JA COBERTO ({'; '.join(p.regras_existentes_relacionadas[:4])})"
                if p.ja_coberto_em_peticao
                else "NAO COBERTO — oportunidade de nova regra"
            )
            linhas.append(
                f"### #{p.rank} [{p.faixa_prioridade}] {p.modelo_titulo} <- {p.nucleo_rotulo} (`{p.nucleo_id}`)"
            )
            linhas.append("")
            linhas.append(f"- **Modelo PJe:** `{p.modelo_titulo}` (ID efetivo: `{p.modelo_id_efetivo}`)")
            if p.modelo_pasta:
                linhas.append(f"- **Pasta do Modelo:** `{p.modelo_pasta}`")
            linhas.append(
                f"- **Repeticoes:** `{p.repeticoes}` ocorrencias em `{p.processos_unicos}` processos unicos | "
                f"**Pureza do modelo:** `{_fmt_pct(p.pureza_modelo)}` | "
                f"**Score prioridade:** `{p.prioridade_score}`"
            )
            linhas.append(
                f"- **Scores medios:** modelo `{p.score_medio_modelo:.3f}` | nucleo `{p.score_medio_nucleo:.3f}`"
            )
            linhas.append(f"- **Cobertura em `Peticao/regras_execucao.py`:** {status_cob}")
            linhas.append(f"- **Tipos de peticao:** {_fmt_dict_contagem(p.tipos_peticao)}")
            linhas.append(f"- **Fases processuais:** {_fmt_dict_contagem(p.fases_processuais)}")
            if p.termos_frequentes:
                linhas.append(
                    f"- **Termos frequentes:** {', '.join(f'`{t}`' for t in p.termos_frequentes[:12])}"
                )
            if p.regex_fuzzy_sugerida:
                linhas.append(
                    f"- **Regex fuzzy sugerida (recall no cluster: {_fmt_pct(p.recall_regex_cluster)}):** "
                    f"`{p.regex_fuzzy_sugerida}`"
                )
            linhas.append("")

            if p.exemplos:
                linhas.append("**Processos de evidencia:**")
                linhas.append("")
                linhas.append("| Processo | Data Ato | Tipo Peticao | Score Mod. | Evidencia da Peticao |")
                linhas.append("|---|---|---|---:|---|")
                for ex in p.exemplos:
                    tipo_pet = ex.get("tipo_peticao") or ex.get("titulo_peticao") or "-"
                    if ex.get("eh_perito"):
                        tipo_pet = f"[Perito] {tipo_pet}"
                    evid = ex.get("trecho_evidencia") or ex.get("titulo_peticao") or "-"
                    linhas.append(
                        f"| `{_md_cell(ex.get('numero_processo', ''), 30)}` | "
                        f"{_md_cell(ex.get('data', ''), 20)} | "
                        f"{_md_cell(tipo_pet, 42)} | "
                        f"{float(ex.get('score_modelo', 0.0)):.2f} | "
                        f"{_md_cell(evid, 130)} |"
                    )
                linhas.append("")

            if p.snippet_regra_python:
                linhas.append("<details>")
                linhas.append("<summary>Snippet sugerido Python (Peticao/regras_execucao.py)</summary>")
                linhas.append("")
                linhas.append("```python")
                linhas.append(p.snippet_regra_python)
                linhas.append("```")
                linhas.append("</details>")
                linhas.append("")

            if p.snippet_regra_js:
                linhas.append("<details>")
                linhas.append("<summary>Snippet sugerido JS (Script/pjeactions/robo_peticao_regras.js)</summary>")
                linhas.append("")
                linhas.append("```javascript")
                linhas.append(p.snippet_regra_js)
                linhas.append("```")
                linhas.append("</details>")
                linhas.append("")

    # Ocorrencias Unicas
    linhas.append("## Ocorrencias Unicas (abaixo do minimo de repeticoes)")
    linhas.append("")
    if not relatorio.padroes_unicos:
        linhas.append("Nenhuma ocorrencia unica registrada.")
        linhas.append("")
    else:
        linhas.append(
            "| # | Pureza | Score Mod. | Coberto | Padrao (Nucleo) | Modelo PJe | Processo Exemplo |"
        )
        linhas.append("|---:|---:|---:|---|---|---|---|")
        for p in relatorio.padroes_unicos[:60]:
            proc_ex = p.exemplos[0].get("numero_processo", "-") if p.exemplos else "-"
            cob = "Sim" if p.ja_coberto_em_peticao else "Nao"
            linhas.append(
                f"| {p.rank} | {_fmt_pct(p.pureza_modelo)} | {p.score_medio_modelo:.2f} | {cob} | "
                f"{_md_cell(f'{p.nucleo_rotulo} [{p.nucleo_id}]', 55)} | "
                f"{_md_cell(p.modelo_titulo, 65)} | `{_md_cell(proc_ex, 30)}` |"
            )
        if len(relatorio.padroes_unicos) > 60:
            linhas.append("")
            linhas.append(
                f"_Exibidos 60 de {len(relatorio.padroes_unicos)} padroes unicos. "
                "Consulte o arquivo JSON para a lista completa._"
            )
        linhas.append("")

    # Modelos sem peticao anterior
    linhas.append("## Modelos Utilizados sem Peticao Anterior")
    linhas.append("")
    if not relatorio.modelos_sem_peticao_anterior:
        linhas.append("Nenhum ato com modelo correspondente ficou sem peticao anterior.")
        linhas.append("")
    else:
        linhas.append("| Modelo PJe | Pasta | Ocorrencias | Proc. Unicos | Motivos | Processos Amostra |")
        linhas.append("|---|---|---:|---:|---|---|")
        for m in relatorio.modelos_sem_peticao_anterior[:40]:
            procs = ", ".join(m.get("processos", [])[:4])
            linhas.append(
                f"| {_md_cell(m.get('modelo_titulo', ''), 60)} | "
                f"{_md_cell(m.get('modelo_pasta', ''), 40)} | "
                f"{m.get('ocorrencias', 0)} | "
                f"{m.get('processos_unicos', 0)} | "
                f"{_md_cell(_fmt_dict_contagem(m.get('motivos') or {}), 60)} | "
                f"{_md_cell(procs, 70)} |"
            )
        linhas.append("")

    # Atos sem modelo correspondente
    linhas.append("## Atos sem Correspondencia na Arvore de Modelos (Amostra)")
    linhas.append("")
    if not relatorio.atos_sem_modelo_correspondente:
        linhas.append("Todos os atos analisados encontraram correspondencia na arvore de modelos.")
        linhas.append("")
    else:
        linhas.append("| Processo | Tipo | Data | Melhor Candidato | Score | Trecho pos-Vistos |")
        linhas.append("|---|---|---|---|---:|---|")
        for item in relatorio.atos_sem_modelo_correspondente[:40]:
            linhas.append(
                f"| `{_md_cell(item.get('numero_processo', ''), 30)}` | "
                f"{_md_cell(item.get('tipo_documento', ''), 20)} | "
                f"{_md_cell(item.get('data_juntada', ''), 20)} | "
                f"{_md_cell(item.get('melhor_candidato', '-'), 50)} | "
                f"{float(item.get('melhor_score', 0.0)):.2f} | "
                f"{_md_cell(item.get('trecho_pos_vistos', ''), 120)} |"
            )
        if len(relatorio.atos_sem_modelo_correspondente) > 40:
            linhas.append("")
            linhas.append(
                f"_Exibidos 40 de {len(relatorio.atos_sem_modelo_correspondente)} atos sem modelo. "
                "Consulte o arquivo JSON para a lista completa._"
            )
        linhas.append("")

    erros = est.get("erros") or []
    if erros:
        linhas.append("## Erros de Coleta/Analise (Amostra)")
        linhas.append("")
        linhas.append("| Processo | ID Doc | Erro |")
        linhas.append("|---|---:|---|")
        for e in erros[:20]:
            linhas.append(
                f"| `{_md_cell(e.get('numero_processo', ''), 30)}` | "
                f"{e.get('id_documento', '')} | "
                f"{_md_cell(e.get('erro', ''), 140)} |"
            )
        linhas.append("")

    return "\n".join(linhas)


def salvar_relatorios(
    relatorio: RelatorioPadroes,
    diretorio_saida: Path,
    prefixo: str,
) -> Tuple[Path, Path]:
    """Grava os relatorios em Markdown e JSON (UTF-8) no diretorio de saida."""
    out_dir = Path(diretorio_saida)
    out_dir.mkdir(parents=True, exist_ok=True)

    path_md = out_dir / f"{prefixo}.md"
    path_json = out_dir / f"{prefixo}.json"

    markdown = renderizar_relatorio_markdown(relatorio)
    path_md.write_text(markdown, encoding="utf-8")
    path_json.write_text(
        json.dumps(relatorio.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    logger.info("[RELATORIO] Salvo Markdown: %s", path_md)
    logger.info("[RELATORIO] Salvo JSON: %s", path_json)
    return path_md, path_json
