# -*- coding: utf-8 -*-
"""Infojud/core.py — Transposição Playwright nativa de Script/modules/infojud/infojud.js.

Permite consultar endereços CPF/CNPJ (com busca automática do sócio responsável em CNPJ)
no e-CAC / Decjuiz via HTTP direto usando a sessão ativa do Firefox (cookies HttpOnly
capturados por tools/probe_ecac_sessao.py), além de montar o relatório e a certidão
HTML/texto no mesmo formato do PJeTools/PJeActions.
"""
from __future__ import annotations

import html as _html_mod
import json
import logging
import re
import ssl
import sys
import unicodedata
from difflib import SequenceMatcher
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)

URL_BASE_CNPJ = "https://cav.receita.fazenda.gov.br/Servicos/ATSDR/Decjuiz/detalheNICNPJ.asp?NI="
URL_BASE_CPF = "https://cav.receita.fazenda.gov.br/Servicos/ATSDR/Decjuiz/detalheNICPF.asp?NI="
URL_DECJUIZ_APP = "https://cav.receita.fazenda.gov.br/ecac/Aplicacao.aspx?id=5032&origem=pesquisa"

_ALIASES_LOGR = {
    "JARDIM": "JD",
    "PARQUE": "PQ",
    "VILA": "VL",
    "AVENIDA": "AV",
    "RUA": "R",
    "DOUTOR": "DR",
    "PROFESSOR": "PROF",
    "ENGENHEIRO": "ENG",
    "SANTA": "STA",
    "SANTO": "STO",
    "SAO": "S",
    "PRESIDENTE": "PRES",
    "GENERAL": "GEN",
    "CORONEL": "CEL",
    "CONSELHEIRO": "CONS",
    "BRIGADEIRO": "BRIG",
}

_STOPWORDS_LOGR = {"DE", "DA", "DO", "DAS", "DOS", "E", "A", "O"}
_CACHE_CEP: dict[str, dict[str, str] | None] = {}

TAG_IGUAL_AUTUACAO = "[IGUAL DA AUTUAÇÃO]"
TAG_DIVERSO_AUTUACAO = "[DIVERSO DA AUTUAÇÃO]"
TAG_NAO_PARTE = "[ainda não é parte do processo]"


# ─────────────────────────────────────────────────────────────────────────────
# Helpers de texto, documento e endereço (paridade com infojud.js)
# ─────────────────────────────────────────────────────────────────────────────

def apenas_numeros(txt: Any) -> str:
    return re.sub(r"\D", "", str(txt or ""))


def normalizar(txt: Any) -> str:
    s = unicodedata.normalize("NFD", str(txt or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", s).strip().upper()


def formatar_documento(doc: Any) -> str:
    apenas = apenas_numeros(doc)
    if len(apenas) == 14:
        return f"{apenas[:2]}.{apenas[2:5]}.{apenas[5:8]}/{apenas[8:12]}-{apenas[12:]}"
    if len(apenas) == 11:
        return f"{apenas[:3]}.{apenas[3:6]}.{apenas[6:9]}-{apenas[9:]}"
    return str(doc or "")


def parse_endereco(end_raw: str) -> dict[str, str]:
    result = {"rua": "", "numero": "S/N", "complemento": "", "raw": end_raw or ""}
    if not end_raw:
        return result
    tokens = re.sub(r"\s+", " ", end_raw).strip().split(" ")
    numero_idx = next((i for i, t in enumerate(tokens) if re.fullmatch(r"\d+", t)), -1)
    if numero_idx > -1:
        result["rua"] = " ".join(tokens[:numero_idx])
        result["numero"] = tokens[numero_idx]
        resto = " ".join(tokens[numero_idx + 1 :])
        if resto.startswith("-"):
            resto = resto[1:].strip()
        result["complemento"] = resto
    else:
        result["rua"] = end_raw.strip()
    return result


def formatar_endereco_relatorio(end: dict[str, Any] | None) -> str:
    if not end:
        return ""
    parts: list[str] = []
    if end.get("rua"):
        parts.append(str(end["rua"]))
    num = end.get("numero")
    if num and num != "S/N":
        parts.append(str(num))
    elif num == "S/N":
        parts.append("S/N")
    if end.get("complemento"):
        parts.append(str(end["complemento"]))
    if end.get("bairro"):
        parts.append(str(end["bairro"]))

    txt = ", ".join(p for p in parts if p).strip()
    cid_uf = "/".join(p for p in (end.get("municipio"), end.get("uf")) if p)
    if cid_uf:
        txt += (" - " if txt else "") + cid_uf
    if end.get("cep"):
        num_cep = apenas_numeros(end["cep"])
        cep_fmt = f"{num_cep[:5]}-{num_cep[5:]}" if len(num_cep) == 8 else str(end["cep"])
        txt += (" - CEP: " if txt else "CEP: ") + cep_fmt
    return txt or str(end.get("raw") or "")


def formatar_endereco_padrao_aud(d: dict[str, Any], eh_empresa: bool = False) -> str:
    """Formata endereço no padrão AUD:
    AV MONTEIRO LOBATO 72 ITAGUA, CEP 11688628 - UBATUBA/SP
    """
    if eh_empresa:
        ee = d.get("empresaEndereco") or parse_endereco(d.get("empresaEnderecoRaw") or "")
        rua = ee.get("rua") or d.get("logradouro") or ""
        num = ee.get("numero") or ""
        comp = ee.get("complemento") or d.get("complemento") or ""
        bairro = d.get("bairro") or ""
        cep = apenas_numeros(d.get("empresaCep") or ee.get("cep") or "")
        municipio = d.get("municipio") or ""
        uf = d.get("uf") or ""
    else:
        rua = d.get("rua") or ""
        num = d.get("numero") or ""
        comp = d.get("complemento") or ""
        bairro = d.get("bairro") or ""
        cep = apenas_numeros(d.get("cep") or "")
        municipio = d.get("municipio") or ""
        uf = d.get("uf") or ""

    partes_end = [p for p in (rua, "" if num == "S/N" else num, comp) if p]
    if bairro and bairro.upper() not in " ".join(partes_end).upper():
        partes_end.append(bairro)
    endereco = " ".join(partes_end).strip() or str(d.get("empresaEnderecoRaw" if eh_empresa else "endRaw") or "").strip()
    local = "/".join(p for p in (municipio, uf) if p)

    txt = endereco
    if cep:
        txt += (", " if txt else "") + f"CEP {cep}"
    if local:
        txt += (" - " if txt else "") + local
    return txt or "Endereço não informado"


def buscar_endereco_por_cep(cep: Any, timeout_s: float = 6.0) -> dict[str, str] | None:
    """Consulta endereço oficial pelo CEP nas mesmas 3 fontes de Aud.core.js:
    ViaCEP -> BrasilAPI -> BrasilCEP, com cache em memória."""
    cep_num = apenas_numeros(cep)
    if len(cep_num) == 7:
        cep_num = "0" + cep_num
    if len(cep_num) != 8:
        return None
    if cep_num in _CACHE_CEP:
        return _CACHE_CEP[cep_num]

    fontes = (
        ("ViaCEP", f"https://viacep.com.br/ws/{cep_num}/json/"),
        ("BrasilAPI", f"https://brasilapi.com.br/api/cep/v2/{cep_num}"),
        ("BrasilCEP", f"https://brasilcep.dev/v1/{cep_num}.json"),
    )
    for nome, url in fontes:
        try:
            req = Request(url, headers={"Accept": "application/json", "User-Agent": "PJePlus/1.0"})
            with urlopen(req, timeout=timeout_s) as resp:
                if getattr(resp, "status", 200) != 200:
                    continue
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                if not isinstance(data, dict) or data.get("erro"):
                    continue
                res = {
                    "logradouro": str(data.get("logradouro") or data.get("street") or data.get("address") or "").strip(),
                    "bairro": str(data.get("bairro") or data.get("neighborhood") or data.get("district") or "").strip(),
                    "municipio": str(data.get("localidade") or data.get("city") or "").strip(),
                    "uf": str(data.get("uf") or data.get("state") or "").strip(),
                    "cep": apenas_numeros(data.get("cep") or cep_num) or cep_num,
                    "fonte": nome,
                }
                if res["logradouro"] or res["municipio"]:
                    _CACHE_CEP[cep_num] = res
                    return res
        except Exception:
            continue

    _CACHE_CEP[cep_num] = None
    return None


def _tokens_logradouro_semantico(txt: str) -> list[str]:
    limpo = _limpar_logradouro_comparacao(txt)
    tokens: list[str] = []
    for tok in limpo.split():
        if not tok or tok in _STOPWORDS_LOGR:
            continue
        tokens.append(_ALIASES_LOGR.get(tok, tok))
    return tokens


def _logradouros_semanticamente_iguais(rua1: str, rua2: str) -> bool:
    if not rua1 or not rua2:
        return False
    t1 = _tokens_logradouro_semantico(rua1)
    t2 = _tokens_logradouro_semantico(rua2)
    if not t1 or not t2:
        return False
    s1, s2 = " ".join(t1), " ".join(t2)
    if s1 == s2 or s1 in s2 or s2 in s1:
        return True
    if SequenceMatcher(None, s1, s2).ratio() >= 0.75:
        return True
    set1, set2 = set(t1), set(t2)
    inter = set1 & set2
    menor = min(len(set1), len(set2))
    if menor > 0 and (len(inter) / menor) >= 0.70:
        return True
    # Match fuzzy token a token (ex: abreviações/pequenos erros de digitação)
    hits = sum(1 for a in t1 if any(_similaridade(a, b) >= 0.82 for b in t2))
    return (hits / max(len(t1), 1)) >= 0.75


def _extrair_campos_endereco_obj(end_obj: Any) -> dict[str, str]:
    if isinstance(end_obj, str):
        parsed = parse_endereco(end_obj)
        m_cep = re.search(r"\b(\d{5}-?\d{3})\b", end_obj)
        return {
            "rua": parsed.get("rua") or "",
            "numero": "" if parsed.get("numero") == "S/N" else (parsed.get("numero") or ""),
            "cep": apenas_numeros(m_cep.group(1)) if m_cep else "",
            "texto": end_obj,
        }
    if not isinstance(end_obj, dict):
        return {"rua": "", "numero": "", "cep": "", "texto": ""}
    cep_obj = end_obj.get("cep")
    if isinstance(cep_obj, dict):
        cep_raw = cep_obj.get("numero") or cep_obj.get("cep") or ""
        rua = end_obj.get("nomeLogradouro") or end_obj.get("logradouro") or cep_obj.get("nomeLogradouro") or ""
    else:
        cep_raw = cep_obj or end_obj.get("numeroCep") or ""
        rua = end_obj.get("nomeLogradouro") or end_obj.get("logradouro") or end_obj.get("rua") or ""
    num = str(end_obj.get("numero") or end_obj.get("numeroEndereco") or "").strip()
    texto = " ".join(str(p) for p in (rua, num, end_obj.get("complemento") or "", end_obj.get("bairro") or "", cep_raw) if p)
    return {
        "rua": str(rua).strip(),
        "numero": "" if normalizar(num) in ("", "S/N", "SN", "0") else num,
        "cep": apenas_numeros(cep_raw),
        "texto": texto,
    }


def comparar_endereco_semantico(
    end_autuacao: Any,
    end_infojud: dict[str, str],
    *,
    confirmar_cep: bool = True,
) -> bool:
    """Compara endereço da autuação com o do Infojud priorizando proximidade semântica
    de logradouro e número; quando o CEP difere, confirma o logradouro via APIs de CEP (Aud.js)."""
    aut = _extrair_campos_endereco_obj(end_autuacao)
    rua_inf = str(end_infojud.get("rua") or "").strip()
    num_inf = _normalizar_numero_comparacao(end_infojud.get("numero") or "")
    cep_inf = apenas_numeros(end_infojud.get("cep") or "")

    rua_aut = aut["rua"]
    num_aut = _normalizar_numero_comparacao(aut["numero"])
    cep_aut = aut["cep"]

    # Se ambos têm número explícito e são diferentes, os endereços divergem
    if num_inf and num_aut and num_inf != num_aut:
        return False

    # 1. Comparação direta por proximidade semântica do nome da rua (+ número compatível)
    if _logradouros_semanticamente_iguais(rua_aut, rua_inf):
        return True

    # 2. Mesmo CEP + número compatível
    if cep_inf and cep_aut and cep_inf == cep_aut:
        return True

    # 3. CEP diferente ou rua abreviada: confirma o logradouro real dos CEPs via Aud.js (ViaCEP/BrasilAPI/BrasilCEP)
    if confirmar_cep and (cep_inf or cep_aut):
        info_cep_inf = buscar_endereco_por_cep(cep_inf) if cep_inf else None
        info_cep_aut = buscar_endereco_por_cep(cep_aut) if cep_aut else None
        rua_cep_inf = (info_cep_inf or {}).get("logradouro") or rua_inf
        rua_cep_aut = (info_cep_aut or {}).get("logradouro") or rua_aut
        if _logradouros_semanticamente_iguais(rua_cep_aut, rua_cep_inf):
            return True
        if info_cep_aut and _logradouros_semanticamente_iguais(info_cep_aut.get("logradouro", ""), rua_inf):
            return True
        if info_cep_inf and _logradouros_semanticamente_iguais(rua_aut, info_cep_inf.get("logradouro", "")):
            return True

    return False


def carregar_mapa_partes_processo(driver: Any, id_processo: str | int) -> dict[str, dict[str, Any]]:
    """Consulta API de partes do processo (como em bianca/triagem) e indexa por CPF/CNPJ
    com os endereços cadastrados na autuação."""
    from Fix.variaveis import cliente_para

    client = cliente_para(driver)
    partes_raw = client.partes(str(id_processo))
    lista_partes: list[dict[str, Any]] = []
    if isinstance(partes_raw, dict):
        for valor in partes_raw.values():
            if isinstance(valor, list):
                lista_partes.extend(valor)
    elif isinstance(partes_raw, list):
        lista_partes = partes_raw

    mapa: dict[str, dict[str, Any]] = {}
    for parte in lista_partes:
        if not isinstance(parte, dict):
            continue
        doc = apenas_numeros(
            parte.get("documento")
            or parte.get("numeroDocumentoPrincipal")
            or parte.get("cpf")
            or parte.get("cnpj")
            or ""
        )
        if len(doc) not in (11, 14):
            continue

        enderecos: list[Any] = []
        if parte.get("endereco"):
            enderecos.append(parte["endereco"])
        if isinstance(parte.get("enderecos"), list):
            enderecos.extend(parte["enderecos"])

        # Se não veio endereço inline, tenta buscar via /pje-comum-api/api/pessoas/id/{idPessoa}/enderecos
        id_pessoa = parte.get("idPessoa") or (parte.get("pessoa") or {}).get("id")
        if not enderecos and id_pessoa:
            try:
                r_end = client.sess.get(
                    client._url(f"/pje-comum-api/api/pessoas/id/{id_pessoa}/enderecos"),
                    params={"tamanhoPagina": 20},
                    timeout=10,
                )
                if r_end.ok:
                    payload = r_end.json()
                    if isinstance(payload, dict) and isinstance(payload.get("resultado"), list):
                        enderecos.extend(payload["resultado"])
                    elif isinstance(payload, list):
                        enderecos.extend(payload)
            except Exception:
                pass

        atual = mapa.get(doc)
        if atual:
            atual["enderecos"].extend(enderecos)
        else:
            mapa[doc] = {
                "nome": parte.get("nome") or "",
                "documento": doc,
                "idPessoa": id_pessoa,
                "enderecos": enderecos,
            }
    return mapa


def classificar_endereco_autuacao(
    documento: Any,
    end_infojud: dict[str, str],
    mapa_partes: dict[str, dict[str, Any]] | None,
    *,
    confirmar_cep: bool = True,
) -> str:
    """Retorna a tag de status em relação à autuação:
    - [ainda não é parte do processo] se o CPF/CNPJ não constar em mapa_partes
    - [IGUAL DA AUTUAÇÃO] se algum endereço cadastrado bater semanticamente (+ confirmação de CEP)
    - [DIVERSO DA AUTUAÇÃO] caso contrário
    """
    if mapa_partes is None:
        return ""
    doc = apenas_numeros(documento)
    parte = mapa_partes.get(doc)
    if not parte:
        return TAG_NAO_PARTE
    for end_aut in parte.get("enderecos") or []:
        if comparar_endereco_semantico(end_aut, end_infojud, confirmar_cep=confirmar_cep):
            return TAG_IGUAL_AUTUACAO
    return TAG_DIVERSO_AUTUACAO


def _extrair_end_infojud(d: dict[str, Any], eh_empresa: bool = False) -> dict[str, str]:
    if eh_empresa:
        ee = d.get("empresaEndereco") or parse_endereco(d.get("empresaEnderecoRaw") or "")
        return {
            "rua": str(ee.get("rua") or d.get("logradouro") or ""),
            "numero": str(ee.get("numero") or ""),
            "cep": apenas_numeros(d.get("empresaCep") or ee.get("cep") or ""),
        }
    return {
        "rua": str(d.get("rua") or ""),
        "numero": str(d.get("numero") or ""),
        "cep": apenas_numeros(d.get("cep") or ""),
    }


def formatar_saida_infojud(
    resultados: list[dict[str, Any]],
    mapa_partes: dict[str, dict[str, Any]] | None = None,
    *,
    confirmar_cep: bool = True,
) -> str:
    """Gera o texto de saída padronizado para todas as consultas Infojud:

    1) CNPJ + CPF responsável:
       Empresa pesquisada 1: Nome (CNPJ)
       Endereço Infojud: AV MONTEIRO LOBATO 72 ITAGUA, CEP 11688628 - UBATUBA/SP [IGUAL DA AUTUAÇÃO/DIVERSO DA AUTUAÇÃO]
       Responsável no infojud: (CPF)
       Dados do responsável da empresa 01 no infojud: NOME, CPF nº XXX.XXX.XXX-XX, residente no endereço: ... . [IGUAL DA AUTUAÇÃO/DIVERSO DA AUTUAÇÃO]

    2) Apenas CPF:
       Nome - CPF
       Endereço completo infojud: AV MONTEIRO LOBATO 72 ITAGUA, CEP 11688628 - UBATUBA/SP [IGUAL DA AUTUAÇÃO/DIVERSO DA AUTUAÇÃO]
    """
    blocos: list[str] = []
    idx_empresa = 0

    for item in resultados or []:
        d = item.get("dados") if isinstance(item, dict) and "dados" in item else item
        if not isinstance(d, dict):
            continue

        if d.get("empresaNome") or d.get("cnpj"):
            idx_empresa += 1
            num_emp_2d = f"{idx_empresa:02d}"
            cnpj_fmt = formatar_documento(d.get("cnpj") or "")
            nome_emp = str(d.get("empresaNome") or "Empresa").strip()
            end_emp_txt = formatar_endereco_padrao_aud(d, eh_empresa=True)
            tag_emp = classificar_endereco_autuacao(
                d.get("cnpj"),
                _extrair_end_infojud(d, eh_empresa=True),
                mapa_partes,
                confirmar_cep=confirmar_cep,
            )
            sufixo_emp = f" {tag_emp}" if tag_emp else ""

            linhas = [
                f"Empresa pesquisada {idx_empresa}: {nome_emp} ({cnpj_fmt})",
                f"Endereço Infojud: {end_emp_txt}{sufixo_emp}",
            ]

            cpf_resp = d.get("cpf") or d.get("cpfResponsavel") or ""
            if cpf_resp:
                cpf_fmt = formatar_documento(cpf_resp)
                linhas.append(f"Responsável no infojud: ({cpf_fmt})")
                if d.get("nome") or d.get("rua") or d.get("endRaw"):
                    aud_resp = texto_minuta_aud(d, forcar_pf=True)
                    tag_resp = classificar_endereco_autuacao(
                        cpf_resp,
                        _extrair_end_infojud(d, eh_empresa=False),
                        mapa_partes,
                        confirmar_cep=confirmar_cep,
                    )
                    sufixo_resp = f" {tag_resp}" if tag_resp else ""
                    linhas.append(f"Dados do responsável da empresa {num_emp_2d} no infojud: {aud_resp}{sufixo_resp}")

            blocos.append("\n".join(linhas))
        else:
            nome_pf = str(d.get("nome") or "Parte").strip()
            cpf_fmt = formatar_documento(d.get("cpf") or "")
            end_pf_txt = formatar_endereco_padrao_aud(d, eh_empresa=False)
            tag_pf = classificar_endereco_autuacao(
                d.get("cpf"),
                _extrair_end_infojud(d, eh_empresa=False),
                mapa_partes,
                confirmar_cep=confirmar_cep,
            )
            sufixo_pf = f" {tag_pf}" if tag_pf else ""
            blocos.append(
                f"{nome_pf} - {cpf_fmt}\n"
                f"Endereço completo infojud: {end_pf_txt}{sufixo_pf}"
            )

    return "\n\n".join(blocos)


def montar_relatorio(
    d: dict[str, Any],
    *,
    mapa_partes: dict[str, dict[str, Any]] | None = None,
    confirmar_cep: bool = True,
) -> str:
    return formatar_saida_infojud([d], mapa_partes=mapa_partes, confirmar_cep=confirmar_cep)


def texto_minuta_aud(d: dict[str, Any], *, forcar_pf: bool = False) -> str:
    if d.get("empresaNome") and not forcar_pf:
        return montar_relatorio(d)
    endereco = " ".join(p for p in (d.get("rua"), "" if d.get("numero") == "S/N" else d.get("numero"), d.get("complemento")) if p).strip()
    local = "/".join(p for p in (d.get("municipio"), d.get("uf")) if p)
    partes = [
        d.get("nome") or "",
        f"CPF nº {formatar_documento(d.get('cpf'))}" if d.get("cpf") else "",
        f"residente no endereço: {endereco}" if endereco else "",
    ]
    texto = ", ".join(p for p in partes if p)
    if d.get("cep"):
        texto += f", CEP {apenas_numeros(d['cep'])}"
    if local:
        texto += f" - {local}"
    return texto + "."


def _similaridade(s1: str, s2: str) -> float:
    a, b = s1.upper(), s2.upper()
    if a == b:
        return 1.0
    for f, s in _ALIASES_LOGR.items():
        if (a == f and b == s) or (a == s and b == f):
            return 0.95
    return SequenceMatcher(None, a, b).ratio()


def _limpar_logradouro_comparacao(txt: str) -> str:
    n = normalizar(txt)
    n = re.sub(r"^(RUA|R\.?|AVENIDA|AV\.?|ALAMEDA|AL\.?|PRACA|PCA\.?|TRAVESSA|TV\.?|ESTRADA|EST\.?|RODOVIA|ROD\.?)\s+", "", n)
    return re.sub(r"[^A-Z0-9\s]", " ", n).strip()


def _normalizar_numero_comparacao(n: Any) -> str:
    s = normalizar(n)
    if not s or s in ("S/N", "SN", "0"):
        return ""
    return re.sub(r"^0+", "", apenas_numeros(s))


def enderecos_iguais_pje_infojud(end_pje_texto: str, d: dict[str, Any]) -> bool:
    """Compara texto de endereço do PJe com o retorno do Infojud (CEP + número + logradouro)."""
    if not end_pje_texto or not d:
        return False
    pje_norm = normalizar(end_pje_texto)
    pje_nums = set(re.findall(r"\b\d{1,6}\b", pje_norm))
    pje_ceps = {apenas_numeros(c) for c in re.findall(r"\b\d{5}-?\d{3}\b", end_pje_texto)}

    candidatos: list[dict[str, str]] = []
    if d.get("cep") or d.get("rua"):
        candidatos.append(
            {
                "cep": apenas_numeros(d.get("cep") or ""),
                "rua": str(d.get("rua") or ""),
                "numero": str(d.get("numero") or ""),
            }
        )
    if d.get("empresaCep") or d.get("empresaEndereco"):
        ee = d.get("empresaEndereco") or {}
        candidatos.append(
            {
                "cep": apenas_numeros(d.get("empresaCep") or ""),
                "rua": str(ee.get("rua") or d.get("logradouro") or ""),
                "numero": str(ee.get("numero") or ""),
            }
        )

    for cand in candidatos:
        cep = cand["cep"]
        num = _normalizar_numero_comparacao(cand["numero"])
        rua_limpa = _limpar_logradouro_comparacao(cand["rua"])
        if cep and cep in pje_ceps:
            if not num or num in pje_nums:
                return True
        if rua_limpa and num and num in pje_nums:
            if _similaridade(rua_limpa, _limpar_logradouro_comparacao(end_pje_texto)) >= 0.75:
                return True
    return False


# ─────────────────────────────────────────────────────────────────────────────
# Parser HTML das páginas Decjuiz (td.azulEsquerdaNeg + próximo <td>)
# ─────────────────────────────────────────────────────────────────────────────

class _DecjuizTableParser(HTMLParser):
    """Extrai pares (label, valor) onde o label está em <td class="...azulEsquerdaNeg...">
    e o valor está no próximo <td> da mesma linha (idêntico a querySelectorAll('td.azulEsquerdaNeg'))."""

    def __init__(self) -> None:
        super().__init__()
        self.pairs: list[tuple[str, str]] = []
        self._in_td = False
        self._td_is_label = False
        self._awaiting_value = False
        self._current_label = ""
        self._buf: list[str] = []
        self._all_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "tr":
            self._awaiting_value = False
            self._current_label = ""
        elif t == "td":
            attr_map = {k.lower(): (v or "") for k, v in attrs}
            cls = attr_map.get("class", "")
            self._in_td = True
            self._buf = []
            if "azulesquerdaneg" in cls.lower():
                self._td_is_label = True
                self._awaiting_value = False
            else:
                self._td_is_label = False

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "td" and self._in_td:
            text = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            self._in_td = False
            self._buf = []
            if self._td_is_label:
                self._current_label = text
                self._awaiting_value = True
                self._td_is_label = False
            elif self._awaiting_value:
                self.pairs.append((self._current_label, text))
                self._awaiting_value = False
                self._current_label = ""

    def handle_data(self, data: str) -> None:
        self._all_text.append(data)
        if self._in_td:
            self._buf.append(data)

    @property
    def full_text(self) -> str:
        return "".join(self._all_text)


def extrair_dados_cnpj_html(html: str) -> dict[str, Any]:
    parser = _DecjuizTableParser()
    parser.feed(html or "")
    d: dict[str, Any] = {
        "empresaNome": "",
        "empresaCep": "",
        "empresaEnderecoRaw": "",
        "empresaEndereco": None,
        "cpfResponsavel": "",
        "cnpj": "",
        "logradouro": "",
        "complemento": "",
        "bairro": "",
        "municipio": "",
        "uf": "",
    }
    for raw_label, valor in parser.pairs:
        label = normalizar(raw_label.replace(":", ""))
        if "CPF" in label and "RESP" in label:
            d["cpfResponsavel"] = apenas_numeros(valor)
        if label == "CNPJ" or "CNPJ" in label:
            d["cnpj"] = apenas_numeros(valor)
        if any(k in label for k in ("NOME EMPRESARIAL", "NOME FANTASIA", "RAZAO SOCIAL")):
            if not d["empresaNome"] or "EMPRESARIAL" in label or "RAZ" in label:
                d["empresaNome"] = valor
        if label == "CEP" or "CEP" in label:
            d["empresaCep"] = apenas_numeros(valor)
        if label == "ENDERECO" or any(k in label for k in ("ENDERE", "LOGRADOURO", "RUA", "AVENIDA", "AV")):
            d["empresaEnderecoRaw"] = valor
            d["empresaEndereco"] = parse_endereco(valor)
            d["logradouro"] = d["empresaEndereco"].get("rua") or ""
            d["complemento"] = d["empresaEndereco"].get("complemento") or ""
        if "COMPLEMENTO" in label:
            d["complemento"] = valor
        if "BAIRRO" in label:
            d["bairro"] = valor
        if "MUNICIP" in label or "MUNICI" in label:
            d["municipio"] = valor
        if label == "UF":
            d["uf"] = valor

    if not d["empresaEndereco"] and (d["logradouro"] or d["complemento"] or d["bairro"]):
        assembled = f"{d['logradouro']} {d['complemento']}".strip()
        d["empresaEnderecoRaw"] = assembled
        d["empresaEndereco"] = parse_endereco(assembled)
    return d


def extrair_dados_cpf_html(html: str) -> dict[str, Any]:
    parser = _DecjuizTableParser()
    parser.feed(html or "")
    d: dict[str, Any] = {
        "nome": "",
        "cpf": "",
        "cepRaw": "",
        "endRaw": "",
        "cep": "",
        "rua": "",
        "numero": "",
        "complemento": "",
        "bairro": "",
        "municipio": "",
        "uf": "",
    }
    for raw_label, valor in parser.pairs:
        label = normalizar(raw_label.replace(":", ""))
        if "NOME" in label and "COMPLETO" in label:
            d["nome"] = valor
        if label == "CPF" or "CPF" in label:
            d["cpf"] = apenas_numeros(valor)
        if label == "CEP" or "CEP" in label:
            d["cepRaw"] = valor
        if label == "ENDERECO" or any(k in label for k in ("ENDERE", "LOGRADOURO", "RUA", "AV")):
            d["endRaw"] = valor
        if "COMPLEMENTO" in label:
            d["complemento"] = valor
        if "BAIRRO" in label:
            d["bairro"] = valor
        if "MUNICIP" in label or "MUNICI" in label:
            d["municipio"] = valor
        if label == "UF":
            d["uf"] = valor

    if d["cepRaw"]:
        cep = apenas_numeros(d["cepRaw"])
        if len(cep) == 7:
            cep = "0" + cep
        d["cep"] = cep
    if d["endRaw"]:
        addr = parse_endereco(d["endRaw"])
        d["rua"] = addr["rua"]
        d["numero"] = addr["numero"]
        d["complemento"] = addr["complemento"] or d["complemento"]
    return d


# ─────────────────────────────────────────────────────────────────────────────
# Certidão HTML / Texto (paridade com construirHtmlCertidao / construirTextoCertidao)
# ─────────────────────────────────────────────────────────────────────────────

def formatar_endereco_certidao(d: dict[str, Any]) -> str:
    partes_logr: list[str] = []
    if d.get("rua"):
        partes_logr.append(normalizar(d["rua"]))
    num = d.get("numero")
    if num and num != "S/N":
        partes_logr.append(normalizar(num))
    elif num == "S/N":
        partes_logr.append("S/N")
    if d.get("complemento"):
        partes_logr.append(normalizar(d["complemento"]))
    if d.get("bairro"):
        partes_logr.append(normalizar(d["bairro"]))

    endereco = ", ".join(p for p in partes_logr if p)
    cidade_uf = "/".join(p for p in (normalizar(d.get("municipio")), normalizar(d.get("uf"))) if p)
    if cidade_uf:
        endereco += (" - " if endereco else "") + cidade_uf
    if d.get("cep"):
        num_cep = apenas_numeros(d["cep"])
        cep_fmt = f"{num_cep[:5]}-{num_cep[5:]}" if len(num_cep) == 8 else str(d["cep"])
        endereco += (" - CEP: " if endereco else "CEP: ") + cep_fmt
    return endereco.strip() or "Endereço não informado"


def formatar_endereco_certidao_empresa(d: dict[str, Any]) -> str:
    if d.get("empresaEnderecoRaw"):
        end = str(d["empresaEnderecoRaw"]).strip()
        if d.get("empresaCep"):
            num_cep = apenas_numeros(d["empresaCep"])
            cep_fmt = f"{num_cep[:5]}-{num_cep[5:]}" if len(num_cep) == 8 else str(d["empresaCep"])
            if cep_fmt not in end and num_cep not in end:
                end += f" - CEP: {cep_fmt}"
        return end
    return formatar_endereco_certidao(d)


def montar_item_certidao(d: dict[str, Any]) -> dict[str, Any]:
    if d.get("empresaNome"):
        socio = None
        if d.get("nome"):
            socio = {
                "nome": d.get("nome") or "",
                "cpf": formatar_documento(d.get("cpf") or ""),
                "endereco": formatar_endereco_certidao(d),
            }
        return {
            "tipo": "EMPRESA",
            "tipoDoc": "CNPJ",
            "nome": d.get("empresaNome") or "Empresa",
            "documento": formatar_documento(d.get("cnpj") or ""),
            "cnpj": formatar_documento(d.get("cnpj") or ""),
            "endereco": formatar_endereco_certidao_empresa(d),
            "socio": socio,
        }
    return {
        "tipo": "PF",
        "tipoDoc": "CPF",
        "nome": d.get("nome") or "Parte",
        "documento": formatar_documento(d.get("cpf") or ""),
        "cpf": formatar_documento(d.get("cpf") or ""),
        "endereco": formatar_endereco_certidao(d),
        "socio": None,
    }


def construir_html_certidao(itens: list[dict[str, Any]]) -> str:
    esc = _html_mod.escape
    style_titulo = "font-size:12pt;line-height:1.5;margin-left:0 !important;text-align:center;text-indent:4.5cm;"
    style_corpo = "font-size:12pt;line-height:1.5;margin-left:0 !important;text-align:justify;text-indent:4.5cm;"
    style_socio = "font-size:12pt;line-height:1.5;margin-left:1cm;text-align:justify;text-indent:4.5cm;"

    inner = f'<p style="{style_titulo}" class="corpo"><strong>JUNTADA - pesquisa INFOJUD</strong></p>'
    inner += f'<p class="corpo" style="{style_corpo}">Nessa data, procedo à juntada de pesquisa INFOJUD de endereços:</p>'

    for idx, bloco in enumerate(itens or [], start=1):
        num = f"{idx}. "
        if bloco.get("tipo") == "EMPRESA" or bloco.get("tipoDoc") == "CNPJ":
            nome_emp = esc(str(bloco.get("nome") or "Empresa").strip())
            cnpj = esc(str(bloco.get("documento") or bloco.get("cnpj") or ""))
            end_emp = esc(str(bloco.get("endereco") or "Endereço não informado"))
            inner += f'<p class="corpo" style="{style_corpo}"><strong>{num}{nome_emp} - CNPJ {cnpj}</strong></p>'

            raw_socio = bloco.get("socio")
            socios = raw_socio if isinstance(raw_socio, list) else ([raw_socio] if raw_socio else [])
            if socios:
                inner += f'<p class="corpo" style="{style_corpo}">{end_emp}</p>'
                for s_idx, sc in enumerate(socios):
                    s_nome = esc(str(sc.get("nome") or "").strip())
                    s_cpf = esc(str(sc.get("cpf") or sc.get("documento") or ""))
                    s_end = esc(str(sc.get("endereco") or "Endereço não informado"))
                    filler = '<br><br><br><br data-cke-filler="true">' if s_idx == len(socios) - 1 else ""
                    inner += f'<p class="corpo" style="{style_socio}"><u>{s_nome} (sócio desta empresa) - CPF {s_cpf}</u></p>'
                    inner += f'<p class="corpo" style="{style_socio}">{s_end}{filler}</p>'
            else:
                inner += f'<p class="corpo" style="{style_corpo}">{end_emp}<br><br><br><br data-cke-filler="true"></p>'
        else:
            nome_pf = esc(str(bloco.get("nome") or "Parte").strip())
            cpf = esc(str(bloco.get("documento") or bloco.get("cpf") or ""))
            end_pf = esc(str(bloco.get("endereco") or "Endereço não informado"))
            inner += f'<p class="corpo" style="{style_corpo}"><strong>{num}{nome_pf} - CPF {cpf}</strong></p>'
            inner += f'<p class="corpo" style="{style_corpo}">{end_pf}<br><br><br><br data-cke-filler="true"></p>'

    inner += f'<p class="corpo" style="{style_corpo}"><br data-cke-filler="true"></p>'
    return inner


def construir_texto_certidao(itens: list[dict[str, Any]]) -> str:
    linhas = [
        "JUNTADA - pesquisa INFOJUD",
        "",
        "Nessa data, procedo à juntada de pesquisa INFOJUD de endereços:",
        "",
    ]
    for idx, bloco in enumerate(itens or [], start=1):
        num = f"{idx}. "
        if bloco.get("tipo") == "EMPRESA" or bloco.get("tipoDoc") == "CNPJ":
            nome_emp = str(bloco.get("nome") or "Empresa").strip()
            cnpj = str(bloco.get("documento") or bloco.get("cnpj") or "")
            end_emp = str(bloco.get("endereco") or "Endereço não informado")
            linhas.append(f"{num}{nome_emp} - CNPJ {cnpj}")
            linhas.append(end_emp)
            raw_socio = bloco.get("socio")
            socios = raw_socio if isinstance(raw_socio, list) else ([raw_socio] if raw_socio else [])
            for sc in socios:
                s_nome = str(sc.get("nome") or "").strip()
                s_cpf = str(sc.get("cpf") or sc.get("documento") or "")
                s_end = str(sc.get("endereco") or "Endereço não informado")
                linhas.append(f"    {s_nome} (sócio desta empresa) - CPF {s_cpf}")
                linhas.append(f"    {s_end}")
            linhas.append("")
        else:
            nome_pf = str(bloco.get("nome") or "Parte").strip()
            cpf = str(bloco.get("documento") or bloco.get("cpf") or "")
            end_pf = str(bloco.get("endereco") or "Endereço não informado")
            linhas.append(f"{num}{nome_pf} - CPF {cpf}")
            linhas.append(end_pf)
            linhas.append("")
    return "\n".join(linhas).strip()


# ─────────────────────────────────────────────────────────────────────────────
# Sessão e-CAC e Consulta HTTP via Playwright APIRequestContext (sem abrir aba)
# ─────────────────────────────────────────────────────────────────────────────

def _obter_page_e_context(driver: Any):
    if hasattr(driver, "context") and hasattr(driver, "goto"):
        return driver, driver.context
    page = getattr(driver, "page", None)
    if page is not None and hasattr(page, "context"):
        return page, page.context
    raise TypeError(
        f"Driver incompatível ({type(driver).__name__}): esperado PWDriver (pw.py) ou Playwright Page."
    )


def _importar_probe_ecac():
    tools_dir = str(Path(__file__).resolve().parent.parent / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import probe_ecac_sessao  # type: ignore

    return probe_ecac_sessao


def garantir_sessao_ecac(
    driver: Any,
    perfil: str | None = None,
    caminho_sessao: str | Path | None = None,
    aquecer_decjuiz: bool = True,
) -> dict[str, Any]:
    """Injeta cookies do e-CAC/Infojud (inclusive HttpOnly) no contexto Playwright do driver."""
    probe = _importar_probe_ecac()
    if caminho_sessao:
        pacote = probe.injetar_sessao_ecac(driver, caminho=caminho_sessao, navegar=False)
    else:
        pacote = probe.injetar_sessao_ecac_firefox_ativo(driver, perfil=perfil, navegar=False)

    if aquecer_decjuiz:
        _, ctx = _obter_page_e_context(driver)
        tem_asp = any(
            str(c.get("name", "")).upper().startswith("ASPSESSIONID")
            for c in (pacote.get("cookies") or [])
        )
        if not tem_asp:
            try:
                ctx.request.get(URL_DECJUIZ_APP, timeout=20_000)
            except Exception as exc:
                logger.warning("[Infojud] Falha ao aquecer Decjuiz: %s", exc)
    return pacote


def _decodificar_bytes_http(raw: bytes, content_type: str) -> str:
    ct = (content_type or "").lower()
    if "8859" in ct or "1252" in ct or "latin" in ct:
        return raw.decode("iso-8859-1", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("iso-8859-1", errors="replace")


def _decodificar_resposta_http(resp: Any) -> str:
    return _decodificar_bytes_http(resp.body(), resp.headers.get("content-type") or "")


def _eh_pagina_login_ecac(final_url: str, html: str) -> bool:
    u = str(final_url or "").lower()
    if "/autenticacao/" in u or "acesso.gov.br" in u:
        return True
    return bool(re.search(r"autenticacao/login|Formul[aá]rio de login\.", html or "", re.I))


def _http_get_decjuiz_urllib(ctx: Any, url: str, timeout_s: float = 20.0) -> dict[str, Any]:
    """Fallback para quando o BrowserContext do pw.py não foi criado com ignore_https_errors=True
    e rejeita a cadeia ICP-Brasil de cav.receita.fazenda.gov.br."""
    try:
        cookies = ctx.cookies(["https://cav.receita.fazenda.gov.br"])
    except Exception:
        cookies = []
    cookie_header = "; ".join(f"{c['name']}={c['value']}" for c in cookies if c.get("name"))
    req = Request(
        url,
        headers={
            "Cookie": cookie_header,
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
    )
    ssl_ctx = ssl._create_unverified_context()
    try:
        with urlopen(req, timeout=timeout_s, context=ssl_ctx) as resp:
            status = getattr(resp, "status", 200)
            final_url = resp.geturl()
            html = _decodificar_bytes_http(resp.read(), resp.headers.get("Content-Type") or "")
    except HTTPError as exc:
        status = exc.code
        final_url = exc.geturl()
        html = _decodificar_bytes_http(exc.read(), exc.headers.get("Content-Type") or "") if exc.fp else ""
    except (URLError, Exception) as exc:
        return {"ok": False, "motivo": "erro_rede", "erro": str(exc)}

    if status in (401, 403) or _eh_pagina_login_ecac(final_url, html):
        return {"ok": False, "motivo": "nao_autenticado", "status": status, "finalUrl": final_url}
    if status < 200 or status >= 300:
        return {"ok": False, "motivo": "http_erro", "status": status, "finalUrl": final_url}
    return {"ok": True, "status": status, "finalUrl": final_url, "html": html}


def _http_get_decjuiz(driver: Any, url: str, timeout_ms: int = 20_000) -> dict[str, Any]:
    _, ctx = _obter_page_e_context(driver)
    try:
        resp = ctx.request.get(url, timeout=timeout_ms)
    except Exception as exc:
        msg = str(exc)
        if any(k in msg.upper() for k in ("CERT", "SSL", "SEC_ERROR", "UNABLE_TO_VERIFY", "SELF_SIGNED")):
            return _http_get_decjuiz_urllib(ctx, url, timeout_s=timeout_ms / 1000.0)
        return {"ok": False, "motivo": "erro_rede", "erro": msg}

    status = resp.status
    final_url = resp.url
    html = _decodificar_resposta_http(resp)
    if status in (401, 403) or _eh_pagina_login_ecac(final_url, html):
        return {"ok": False, "motivo": "nao_autenticado", "status": status, "finalUrl": final_url}
    if status < 200 or status >= 300:
        return {"ok": False, "motivo": "http_erro", "status": status, "finalUrl": final_url}
    return {"ok": True, "status": status, "finalUrl": final_url, "html": html}


def consultar_infojud_http(
    driver: Any,
    documento: str,
    *,
    incluir_socio: bool = True,
    auto_injetar_sessao: bool = True,
    perfil_firefox: str | None = None,
) -> dict[str, Any]:
    """Consulta CPF (11 dígitos) ou CNPJ (14 dígitos) no Decjuiz via HTTP direto (Playwright).

    Espelho de `_consultarInfojudViaHttp` em Script/modules/infojud/infojud.js.
    """
    doc = apenas_numeros(documento)
    if len(doc) not in (11, 14):
        return {"ok": False, "motivo": "doc_invalido", "documento": doc}

    def _executar_uma_vez() -> dict[str, Any]:
        if len(doc) == 11:
            r_cpf = _http_get_decjuiz(driver, URL_BASE_CPF + quote(doc))
            if not r_cpf.get("ok"):
                return r_cpf
            html = r_cpf["html"]
            if "Nenhum registro" in html or "Erro" in html:
                return {"ok": False, "motivo": "nenhum_registro", "documento": doc}
            cpf_dados = extrair_dados_cpf_html(html)
            if cpf_dados.get("cep") or cpf_dados.get("rua") or cpf_dados.get("endRaw"):
                cpf_dados["tipoOrigem"] = "CPF_DIRETO"
                return {
                    "ok": True,
                    "via": "http",
                    "dados": cpf_dados,
                    "relatorio": montar_relatorio(cpf_dados),
                    "texto_aud": texto_minuta_aud(cpf_dados),
                    "item_certidao": montar_item_certidao(cpf_dados),
                }
            return {"ok": False, "motivo": "dados_incompletos", "documento": doc, "dados": cpf_dados}

        # CNPJ (14 dígitos) + busca automática do sócio responsável
        r_cnpj = _http_get_decjuiz(driver, URL_BASE_CNPJ + quote(doc))
        if not r_cnpj.get("ok"):
            return r_cnpj
        html_cnpj = r_cnpj["html"]
        if "Nenhum registro" in html_cnpj or "Erro" in html_cnpj:
            return {"ok": False, "motivo": "nenhum_registro", "documento": doc}
        cnpj_dados = extrair_dados_cnpj_html(html_cnpj)
        cpf_resp = cnpj_dados.get("cpfResponsavel") or ""

        if incluir_socio and len(cpf_resp) == 11:
            r_socio = _http_get_decjuiz(driver, URL_BASE_CPF + quote(cpf_resp))
            if r_socio.get("ok"):
                html_socio = r_socio["html"]
                if "Nenhum registro" not in html_socio and "Erro" not in html_socio:
                    cpf_dados = extrair_dados_cpf_html(html_socio)
                    if cpf_dados.get("cep") or cpf_dados.get("rua") or cpf_dados.get("endRaw"):
                        merged = {**cnpj_dados, **cpf_dados, "tipoOrigem": "CNPJ_NORMAL"}
                        return {
                            "ok": True,
                            "via": "http",
                            "dados": merged,
                            "relatorio": montar_relatorio(merged),
                            "texto_aud": texto_minuta_aud(merged),
                            "item_certidao": montar_item_certidao(merged),
                        }

        if cnpj_dados.get("empresaNome") and (cnpj_dados.get("empresaEnderecoRaw") or cnpj_dados.get("empresaCep")):
            cnpj_dados["tipoOrigem"] = "CNPJ_NORMAL"
            return {
                "ok": True,
                "via": "http",
                "dados": cnpj_dados,
                "relatorio": montar_relatorio(cnpj_dados),
                "texto_aud": texto_minuta_aud(cnpj_dados),
                "item_certidao": montar_item_certidao(cnpj_dados),
            }
        return {"ok": False, "motivo": "dados_incompletos", "documento": doc, "dados": cnpj_dados}

    res = _executar_uma_vez()
    if not res.get("ok") and res.get("motivo") == "nao_autenticado" and auto_injetar_sessao:
        logger.info("[Infojud] Sessão e-CAC ausente/expirada no contexto — injetando cookies do Firefox ativo.")
        garantir_sessao_ecac(driver, perfil=perfil_firefox, aquecer_decjuiz=True)
        res = _executar_uma_vez()
    return res


def consultar_partes_processo_infojud(
    driver: Any,
    id_processo: str | int | None = None,
    *,
    polos: Iterable[str] = ("PASSIVO",),
    documentos: Iterable[str] | None = None,
    perfil_firefox: str | None = None,
    confirmar_cep: bool = True,
) -> dict[str, Any]:
    """Consulta uma lista de documentos (ou partes de um processo via PjeApiClient),
    compara com os endereços da autuação (API de partes + confirmação de CEP)
    e retorna os dados individuais, o texto padronizado e a certidão (HTML/texto)."""
    garantir_sessao_ecac(driver, perfil=perfil_firefox, aquecer_decjuiz=True)

    mapa_partes: dict[str, dict[str, Any]] | None = None
    if id_processo is not None:
        try:
            mapa_partes = carregar_mapa_partes_processo(driver, id_processo)
        except Exception as exc:
            logger.warning("[Infojud] Falha ao carregar mapa de partes do processo %s: %s", id_processo, exc)

    alvos: list[str] = []
    if documentos is not None:
        alvos = [apenas_numeros(d) for d in documentos if len(apenas_numeros(d)) in (11, 14)]
    elif id_processo is not None:
        from Fix.variaveis import cliente_para

        client = cliente_para(driver)
        partes_raw = client.partes(str(id_processo))
        polos_norm = {p.upper() for p in polos}
        lista_partes: list[dict[str, Any]] = []
        if isinstance(partes_raw, dict):
            for chave, valor in partes_raw.items():
                if chave.upper() in polos_norm and isinstance(valor, list):
                    lista_partes.extend(valor)
        elif isinstance(partes_raw, list):
            lista_partes = partes_raw

        for parte in lista_partes:
            doc = apenas_numeros(
                parte.get("documento")
                or parte.get("numeroDocumentoPrincipal")
                or parte.get("cpf")
                or parte.get("cnpj")
                or ""
            )
            if len(doc) in (11, 14) and doc not in alvos:
                alvos.append(doc)

    resultados: list[dict[str, Any]] = []
    itens_certidao: list[dict[str, Any]] = []
    falhas: list[dict[str, Any]] = []

    for doc in alvos:
        r = consultar_infojud_http(driver, doc, auto_injetar_sessao=False)
        if r.get("ok"):
            if mapa_partes is not None:
                d = r["dados"]
                if d.get("empresaNome") or d.get("cnpj"):
                    r["status_autuacao_empresa"] = classificar_endereco_autuacao(
                        d.get("cnpj"), _extrair_end_infojud(d, eh_empresa=True), mapa_partes, confirmar_cep=confirmar_cep
                    )
                    if d.get("cpf") or d.get("cpfResponsavel"):
                        r["status_autuacao_responsavel"] = classificar_endereco_autuacao(
                            d.get("cpf") or d.get("cpfResponsavel"),
                            _extrair_end_infojud(d, eh_empresa=False),
                            mapa_partes,
                            confirmar_cep=confirmar_cep,
                        )
                else:
                    r["status_autuacao"] = classificar_endereco_autuacao(
                        d.get("cpf"), _extrair_end_infojud(d, eh_empresa=False), mapa_partes, confirmar_cep=confirmar_cep
                    )
                r["relatorio"] = formatar_saida_infojud([r], mapa_partes=mapa_partes, confirmar_cep=confirmar_cep)
            resultados.append(r)
            if r.get("item_certidao"):
                itens_certidao.append(r["item_certidao"])
        else:
            falhas.append({"documento": doc, **r})

    texto_saida = formatar_saida_infojud(resultados, mapa_partes=mapa_partes, confirmar_cep=confirmar_cep)

    return {
        "ok": bool(resultados) or not alvos,
        "total_consultados": len(alvos),
        "resultados": resultados,
        "falhas": falhas,
        "mapa_partes": mapa_partes,
        "texto_saida": texto_saida,
        "itens_certidao": itens_certidao,
        "html_certidao": construir_html_certidao(itens_certidao) if itens_certidao else "",
        "texto_certidao": texto_saida or (construir_texto_certidao(itens_certidao) if itens_certidao else ""),
    }
