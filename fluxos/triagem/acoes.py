# -*- coding: utf-8 -*-
"""bianca/triagem/acoes.py -- Acoes pos-triagem."""

import os
import re
import time as _t
import traceback
from datetime import datetime as _dt
from pprint import pformat
from typing import Any, Dict, List, Optional, Tuple, Union

_t_monotonic = _t.monotonic
_t_sleep = _t.sleep

from Fix import espera
from Play.pjeplay.locators import By
from Fix.abas import trocar_para_nova_aba
from Fix.browser_suporte import abrir_url_nova_aba, _sub_elemento, click_headless_safe
from Fix.core import esperar_elemento, preencher_campo, safe_click
from Fix.headless_helpers import limpar_overlays_headless
from Fix.extracao import criar_comentario, criar_gigs
from fluxos.triagem.citacao import def_citacao
from Fix.core import _executar_js

def _print_saida_funcao(rotulo: str, valor: Any) -> None:
    if isinstance(valor, str):
        texto = valor
    else:
        texto = pformat(valor, width=120, sort_dicts=False)
    print(f"[TRIAGEM/TRACE] {rotulo} => {texto}")


_RE_BUCKET_PRE = re.compile(
    r'domicilio do reclamante como referencia subsidiaria', re.IGNORECASE)
_RE_BUCKET_B2 = re.compile(
    r'zona sul nao detectado|incompetencia territorial', re.IGNORECASE)
_RE_BUCKET_E = re.compile(r'reclamante menor de idade', re.IGNORECASE)
_RE_BUCKET_C = re.compile(r'B8_PEDIDOS:\s*ALERTA', re.IGNORECASE)
_RE_BUCKET_D = re.compile(r'B1_DOCS:\s*ALERTA', re.IGNORECASE)


def _tem_alerta_incompetencia(triagem_txt: str) -> bool:
    """Incompetencia aparece na secao [COMPETENCIA] como 'Zona Sul nao detectado'"""
    if not isinstance(triagem_txt, str):
        return False
    t = triagem_txt.lower()
    return (
        "zona sul nao detectado" in t
        or "incompetencia territorial" in t
        or "fora dos intervalos" in t
    )


def _tem_alerta_pedidos_nao_liquidados(triagem_txt: str) -> bool:
    """Verifica alerta de pedidos nao liquidados na secao [Alertas]."""
    if not isinstance(triagem_txt, str):
        return False
    in_alertas = False
    for linha in triagem_txt.splitlines():
        s = linha.strip()
        if s == "[Alertas]":
            in_alertas = True
            continue
        if s.startswith("[") and s.endswith("]") and s != "[Alertas]":
            in_alertas = False
        if in_alertas and "pedidos liquidados" in s.lower():
            return True
    return False


def _tem_alerta_docs_pessoais(triagem_txt: str) -> bool:
    """Verifica alerta de documentos essenciais faltando na secao [Alertas]."""
    if not isinstance(triagem_txt, str):
        return False
    in_alertas = False
    for linha in triagem_txt.splitlines():
        s = linha.strip()
        if s == "[Alertas]":
            in_alertas = True
            continue
        if s.startswith("[") and s.endswith("]") and s != "[Alertas]":
            in_alertas = False
        if in_alertas and "documentos essenciais" in s.lower():
            return True
    return False


def _tem_alerta_menor_idade(triagem_txt: str) -> bool:
    """Verifica alerta de reclamante menor de idade na secao [Alertas]."""
    if not isinstance(triagem_txt, str):
        return False
    in_alertas = False
    for linha in triagem_txt.splitlines():
        s = linha.strip()
        if s == "[Alertas]":
            in_alertas = True
            continue
        if s.startswith("[") and s.endswith("]") and s != "[Alertas]":
            in_alertas = False
        if in_alertas and "menor de idade" in s.lower():
            return True
    return False


def _tem_alerta_domicilio_autor(triagem_txt: str) -> bool:
    """Verifica se competencia foi definida pelo domicilio do reclamante."""
    if not isinstance(triagem_txt, str):
        return False
    return 'domicilio do reclamante como referencia subsidiaria' in triagem_txt.lower()


def _determinar_acao_pos_triagem(triagem_txt: str) -> Tuple[str, None]:
    """Determina o bucket e acao a partir do texto da triagem."""
    if not triagem_txt:
        return 'b1_normal', None
    if _RE_BUCKET_PRE.search(triagem_txt):
        return 'pre_bucket', None
    if _RE_BUCKET_B2.search(triagem_txt):
        return 'b2_incompetencia', None
    if _RE_BUCKET_E.search(triagem_txt):
        return 'e_menor', None
    if _RE_BUCKET_C.search(triagem_txt):
        return 'c_pedidos', None
    if _RE_BUCKET_D.search(triagem_txt):
        return 'd_docs', None
    return 'b1_normal', None


def _aplicar_acao_pos_triagem(
    driver: Any,
    numero: str,
    processo_info: Dict,
    triagem_txt: str,
) -> Tuple[bool, Optional[str]]:
    """Decide e executa a acao pos-triagem com base nos alertas identificados."""
    if not triagem_txt or (isinstance(triagem_txt, str) and triagem_txt.startswith("ERRO")):
        print(f"[TRIAGEM/ACOES][{numero}] triagem com erro -- sem acao")
        return False, None

    bucket, _ = _determinar_acao_pos_triagem(triagem_txt)

    if bucket == 'pre_bucket':
        if _RE_BUCKET_B2.search(triagem_txt):
            bucket = 'b2_incompetencia'
        elif _RE_BUCKET_C.search(triagem_txt):
            bucket = 'c_pedidos'
        elif _RE_BUCKET_D.search(triagem_txt):
            bucket = 'd_docs'
        else:
            bucket = 'b1_normal'

    if bucket == 'b2_incompetencia':
        print(f"[TRIAGEM/ACOES][{numero}] b2 -- incompetencia territorial -> processo nao processado")
        return True, None
    if bucket == 'e_menor':
        print(f"[TRIAGEM/ACOES][{numero}] e_menor -- reclamante menor de idade -> intimar MPT, processo nao processado")
        return True, None
    if bucket == 'c_pedidos':
        print(f"[TRIAGEM/ACOES][{numero}] c -- pedidos nao liquidados -> placeholder despacho liquidar")
        return True, None
    if bucket == 'd_docs':
        print(f"[TRIAGEM/ACOES][{numero}] d -- falta de documentos pessoais -> placeholder apresentar doc")
        return True, None

    bucket_proc = processo_info.get("bucket", "C")
    print(f"[TRIAGEM/ACOES][{numero}] b1 -- sem alertas -> bucket {bucket_proc} (execucao normal)")
    if bucket_proc == "A":
        ok, status = acao_bucket_a(driver, numero, processo_info)
        return ok, status
    if bucket_proc == "B":
        ok, status = acao_bucket_b(driver, numero, processo_info)
        return ok, status
    if bucket_proc == "C":
        ok, status = acao_bucket_c(driver, numero, processo_info)
        return ok, status
    if bucket_proc == "D":
        ok, status = acao_bucket_d(driver, numero, processo_info)
        return ok, status
    if bucket_proc == "CP":
        print(f"[TRIAGEM/ACOES][{numero}] CP -- Carta Precatória (comentario ja registrado)")
        return True, None

    print(f"[TRIAGEM/ACOES][{numero}] bucket desconhecido '{bucket_proc}'")
    return False, None


def _abrir_nova_aba(
    driver: Any,
    url: str,
    aba_origem: str,
    url_fragmento: Optional[str] = None,
    timeout: int = 10,
) -> Optional[str]:
    """Abre nova aba e aguarda carregamento."""
    try:
        nova = abrir_url_nova_aba(driver, url, timeout=timeout)
        if nova:
            if url_fragmento:
                espera.ate_url(driver, url_fragmento, teto=timeout)
            return nova
        return trocar_para_nova_aba(driver, aba_origem)
    except Exception as e:
        print(f"[TRIAGEM/ACOES] ❌ _abrir_nova_aba: {type(e).__name__}: {e}")
        return None


_SEL_TOGGLE_100 = "mat-slide-toggle[formcontrolname='juizoDigital']"

_JS_TOGGLE_100 = """(function(sel){
    var t = document.querySelector(sel);
    if (!t) return 'ausente';
    return t.classList.contains('mat-checked') ? 'marcado' : 'desmarcado';
})"""

def _estado_toggle_100(driver: Any) -> str:
    try:
        res = _executar_js(driver, _JS_TOGGLE_100, _SEL_TOGGLE_100)
        return str(res or 'ausente')
    except Exception:
        return 'ausente'


def _gatilho_toggle_100(driver: Any) -> bool:
    """Clica o label do toggle (não o input). Retorna True se achou e clicou."""
    try:
        res = _executar_js(
            driver,
            """(function(sel){
                var t = document.querySelector(sel);
                if (!t) return false;
                t.scrollIntoView({block: 'center'});
                var label = t.querySelector('label.mat-slide-toggle-label') || t;
                label.click();
                return true;
            })""",
            _SEL_TOGGLE_100,
        )
        return bool(res)
    except Exception:
        return False


def _clicar_botao_em_painel(driver: Any, titulo_painel: str, texto_botao: str,
                            timeout: float = 10.0) -> bool:
    """Acha o mat-expansion-panel cujo título contém `titulo_painel` e clica no"""
    js = """(function(titulo, alvo){
        var xp = "//mat-expansion-panel//mat-panel-title[contains(normalize-space(.),'" + titulo + "')]";
        var res = document.evaluate(xp, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null);
        var title = res.singleNodeValue;
        if (!title) return {ok: false, erro: 'painel_ausente'};
        var panel = title.closest('mat-expansion-panel');
        if (!panel) return {ok: false, erro: 'panel_ausente'};
        var btns = Array.prototype.slice.call(panel.querySelectorAll('button'));
        var b = btns.filter(function(x){
            return (x.textContent || '').trim().indexOf(alvo) === 0;
        })[0];
        if (!b) return {ok: false, erro: 'botao_ausente'};
        b.click();
        var w = b.querySelector('span.mat-button-wrapper');
        if (w) w.click();
        return {ok: true};
    })"""

    t0 = _t_monotonic()
    while _t_monotonic() - t0 < timeout:
        try:
            res = _executar_js(driver, js, titulo_painel, texto_botao)
            if isinstance(res, dict) and res.get('ok'):
                return True
        except Exception:
            pass
        _t_sleep(0.3)
    return False


def _clicar_sim_confirmacao(driver: Any, timeout: float = 10.0) -> bool:
    """Clica "Sim" na confirmação do toggle, procurando nos containers usuais."""
    js = """(function(){
        var containers = Array.prototype.slice.call(document.querySelectorAll(
            'pje-modal-juizo-digital, mat-dialog-container, mat-expansion-panel, .cdk-overlay-pane'));
        for (var i = 0; i < containers.length; i++) {
            var c = containers[i];
            var btns = Array.prototype.slice.call(c.querySelectorAll('button'));
            var sim = btns.filter(function(b){
                var t = (b.textContent || '').trim();
                return t === 'Sim' || t.indexOf('Sim') === 0;
            }).filter(function(b){ return b.offsetParent !== null; })[0];
            if (sim) {
                sim.click();
                var w = sim.querySelector('span.mat-button-wrapper');
                if (w) w.click();
                return {ok: true, tipo: c.tagName.toLowerCase()};
            }
        }
        return {ok: false};
    })()"""

    t0 = _t_monotonic()
    while _t_monotonic() - t0 < timeout:
        try:
            res = _executar_js(driver, js)
            if isinstance(res, dict) and res.get('ok'):
                return True
        except Exception:
            pass
        _t_sleep(0.3)
    return False


def _ir_para_step_caracteristicas(driver: Any, timeout: float = 15.0) -> bool:
    """Garante que a aba Características (step 4) está aberta."""
    if _estado_toggle_100(driver) != 'ausente':
        return True
    js = """(function(){
        var step4 = document.querySelector("mat-step-header[aria-posinset='4']");
        if (!step4) return false;
        step4.scrollIntoView({block: 'center'});
        step4.click();
        return true;
    })()"""
    t0 = _t_monotonic()
    while _t_monotonic() - t0 < timeout:
        try:
            if _executar_js(driver, js):
                break
        except Exception:
            pass
        _t_sleep(0.3)
        if _estado_toggle_100(driver) != 'ausente':
            return True
    return _estado_toggle_100(driver) != 'ausente'


_SENTINEL_API_100 = "API_100_DIGITAL"


def _alterar_juizo_digital_via_driver(
    driver: Any,
    id_processo: Optional[Union[str, int]],
    valor: bool,
) -> bool:
    """Altera juizoDigital via API REST a partir da sessao do driver (espelho de RoboPJE alterarJuizoDigitalAud)."""
    try:
        pid_str = str(id_processo or "").strip()
        if not pid_str.isdigit():
            m = re.search(r"/processo/(\d+)", getattr(driver, "current_url", "") or "")
            if m:
                pid_str = m.group(1)
        if not pid_str.isdigit():
            return False

        from Fix.variaveis import PjeApiClient, session_from_driver

        sess, host = session_from_driver(driver)
        if not sess or not host:
            return False
        client = PjeApiClient(sess, host)
        return _alterar_juizo_digital_api(client, int(pid_str), valor)
    except Exception as e:
        print(f"[TRIAGEM/ACOES] ⚠ Alteracao 100% digital via API falhou: {type(e).__name__}: {e}")
        return False


def desmarcar_100(driver: Any, id_processo: str) -> Optional[str]:
    """Desmarca o Juízo 100% digital (API-first espelhando RoboPJE, com fallback DOM em /retificar)."""
    if _alterar_juizo_digital_via_driver(driver, id_processo, False):
        print(f"[TRIAGEM/ACOES] ✅ 100% digital desmarcado via API (pid={id_processo})")
        return _SENTINEL_API_100

    print("[TRIAGEM/ACOES] Fallback DOM: desmarcar_100 via /retificar...")
    aba_detalhe = driver.current_window_handle
    url_retificar = f"https://pje.trt2.jus.br/pjekz/processo/{id_processo}/retificar"

    nova_aba = _abrir_nova_aba(driver, url_retificar, aba_detalhe, url_fragmento="/retificar")
    if not nova_aba:
        return None

    try:
        url_atual = driver.current_url or ""
        if "acesso-negado" in url_atual.lower():
            print(f"[TRIAGEM/ACOES] ⚠ desmarcar_100: acesso negado ({url_atual}) — fechando aba")
            driver.close()
            driver.switch_to.window(aba_detalhe)
            return None
    except Exception:
        pass

    try:
        if not _ir_para_step_caracteristicas(driver):
            raise Exception("Step 'Caracteristicas' (ou toggle) nao encontrado")

        estado = _estado_toggle_100(driver)
        if estado == 'ausente':
            raise Exception("Toggle Juizo 100% digital nao encontrado")
        if estado == 'desmarcado':
            print("[TRIAGEM/ACOES] ✅ 100% digital já estava desmarcado")
            return nova_aba

        if not _gatilho_toggle_100(driver):
            raise Exception("Nao foi possivel clicar no toggle")

        espera.assentar(driver, 0.6)

        if not _clicar_botao_em_painel(
            driver, 'Tem certeza de que deseja retirar', 'Sim', timeout=10.0
        ):
            raise Exception("Primeiro painel ou botao 'Sim' nao encontrado")
        espera.assentar(driver, 0.6)

        if not _clicar_botao_em_painel(
            driver, 'Confirma a inclusão do movimento', 'Não', timeout=10.0
        ):
            raise Exception("Segundo painel ou botao 'Nao' nao encontrado")
        espera.assentar(driver, 0.6)

        if not espera.ate_js(
            driver,
            """(function(sel){var t=document.querySelector(sel);
               return !!t && !t.classList.contains('mat-checked');})""",
            _SEL_TOGGLE_100,
            teto=10,
        ):
            print("[TRIAGEM/ACOES] ⚠️ desmarcar_100: toggle nao confirmou estado desmarcado")

        espera.assentar(driver, 0.8)
        print("[TRIAGEM/ACOES] ✅ 100% digital desmarcado")
        return nova_aba
    except Exception as e:
        print(f"[TRIAGEM/ACOES] ❌ desmarcar_100: {type(e).__name__}: {e}")
        return nova_aba


def remarcar_100_pos_aud(driver: Any, id_processo: Optional[Union[str, int]] = None) -> bool:
    """Remarca o Juízo 100% digital depois de marcar a audiência (API-first com fallback DOM)."""
    print("[TRIAGEM/ACOES] Executando remarcar_100_pos_aud...")
    if _alterar_juizo_digital_via_driver(driver, id_processo, True):
        print("[TRIAGEM/ACOES] ✅ 100% digital remarcado via API")
        return True

    print("[TRIAGEM/ACOES] Fallback DOM: remarcar_100_pos_aud via /retificar...")
    try:
        if not _ir_para_step_caracteristicas(driver):
            print("[TRIAGEM/ACOES] ⚠ remarcar_100: toggle nao encontrado")
            return False

        estado = _estado_toggle_100(driver)
        if estado == 'ausente':
            print("[TRIAGEM/ACOES] ⚠ remarcar_100: toggle nao encontrado")
            return False
        if estado == 'marcado':
            print("[TRIAGEM/ACOES] ✅ 100% digital já estava marcado")
            return True

        if not _gatilho_toggle_100(driver):
            print("[TRIAGEM/ACOES] ⚠ remarcar_100: nao foi possivel clicar no toggle")
            return False

        espera.assentar(driver, 0.6)

        if not _clicar_sim_confirmacao(driver, timeout=10.0):
            print("[TRIAGEM/ACOES] ⚠️ Nenhuma confirmacao com 'Sim' apareceu em 10s")

        espera.assentar(driver, 0.6)

        marcado = espera.ate_js(
            driver,
            """(function(sel){var t=document.querySelector(sel);
               return !!t && t.classList.contains('mat-checked');})""",
            _SEL_TOGGLE_100,
            teto=10,
        )
        if marcado:
            print("[TRIAGEM/ACOES] ✅ 100% digital remarcado com sucesso (.mat-checked ativo)")
            return True

        print("[TRIAGEM/ACOES] ⚠️ Toggle nao confirmou classe .mat-checked apos remarcar")
        return False
    except Exception as e:
        print(f"[TRIAGEM/ACOES] ❌ remarcar_100_pos_aud: {type(e).__name__}: {e}")
        return False

_MESES_PT = [
    'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
    'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro',
]


def _extrair_data_hora_pauta(linha) -> tuple:
    """Extrai data e horário da linha da Tabela de Horários Vagos."""
    try:
        data_span = _sub_elemento(
            linha,
            "td.centralizado.td-class:nth-child(2) span.ng-star-inserted"
        )
        hora_span = _sub_elemento(
            linha,
            "td.centralizado.td-class:nth-child(3) span.ng-star-inserted"
        )
        data_str = ((getattr(data_span, 'text_content', None) and data_span.text_content()) or getattr(data_span, 'text', '') or '').strip()
        hora_str = ((getattr(hora_span, 'text_content', None) and hora_span.text_content()) or getattr(hora_span, 'text', '') or '').strip()
        if not data_str or not hora_str:
            raise ValueError(f"Data='{data_str}' ou hora='{hora_str}' vazias")
        return data_str, hora_str
    except Exception as e:
        raise ValueError(f"Falha ao extrair data/hora da linha: {e}")


def _navegar_calendario_para_data(driver: Any, data_str: str) -> None:
    """Navega o calendario mensal ate a data alvo e clica no dia."""
    alvo = _dt.strptime(data_str, "%d/%m/%Y")

    heading_el = esperar_elemento(driver, "div.filtros h2, h2[role='status'], .cal-header h2", by=By.CSS_SELECTOR, timeout=10)
    if not heading_el:
        raise Exception("Nao foi possivel ler o heading inicial do calendario.")
    current_heading = heading_el.text.strip()

    import re
    match = re.search(r'([a-zA-ZçÇ]+)[^\d]+(\d{4})', current_heading)
    if not match:
        raise Exception(f"Formato de heading desconhecido: {current_heading}")

    mes_str = match.group(1).capitalize()
    ano_atual = int(match.group(2))

    try:
        mes_atual = _MESES_PT.index(mes_str) + 1
    except ValueError:
        raise Exception(f"Mes desconhecido no heading: {mes_str}")

    delta = (alvo.year - ano_atual) * 12 + (alvo.month - mes_atual)
    print(f"[CALENDARIO] Navegando para {data_str}. Calendario exibe: {mes_str}/{ano_atual}. Delta meses: {delta}")

    if delta > 0:
        btn_selector = "button#next, div.filtros button#next"
    elif delta < 0:
        btn_selector = "button#previous, div.filtros button#previous"
    else:
        btn_selector = None

    if btn_selector:
        for i in range(abs(delta)):
            btn = esperar_elemento(driver, btn_selector, timeout=10)
            if not btn:
                if delta > 0:
                    btn = espera.elemento(driver, "//button[.//i[contains(@class, 'fa-arrow-right')]]", teto=2)
                else:
                    btn = espera.elemento(driver, "//button[.//i[contains(@class, 'fa-arrow-left')]]", teto=2)

                if not btn:
                    raise Exception(f"Botao mudanca de mes nao encontrado")
            safe_click(driver, btn)
            espera.assentar(driver, 0.3)
            try:
                el_h2 = espera.elemento(driver, "div.filtros h2, h2[role='status']", teto=2)
                h2 = ((getattr(el_h2, 'text_content', None) and el_h2.text_content()) or getattr(el_h2, 'text', '') or '') if el_h2 else ''
                print(f"[CALENDARIO] Após clique {i+1}: {h2}")
            except:
                pass

    mes_nome = _MESES_PT[alvo.month - 1]
    heading_xpath = f"//h2[contains(normalize-space(.), '{mes_nome}') and contains(normalize-space(.), '{alvo.year}')]"
    heading = esperar_elemento(driver, heading_xpath, timeout=10)
    if not heading:
        raise Exception(f"Heading do mes '{mes_nome}, {alvo.year}' nao encontrado")
    print(f"[CALENDARIO] Heading confirmado: {heading.text}")

    dia_str = str(alvo.day)
    dia_cell_xpath = (
        f"//mwl-calendar-month-cell[contains(@class, 'cal-in-month')]//"
        f"span[contains(@class,'cal-day-cell') and "
        f".//label[normalize-space(.)='{dia_str}']]"
    )
    dia_cell = esperar_elemento(driver, dia_cell_xpath, timeout=10)
    if not dia_cell:
        raise Exception(f"Celula do dia {dia_str} nao encontrada")

    print(f"[CALENDARIO] Clicando no dia {dia_str}. Atributos: class={dia_cell.get_attribute('class')}")
    _executar_js(driver, "arguments[0].scrollIntoView({block:'center'});", dia_cell)
    safe_click(driver, dia_cell)
    espera.assentar(driver, 0.8)

    dia_fmt = alvo.strftime("%d/%m/%Y")
    confirm_xpath = f"//h2[contains(normalize-space(.), '{dia_fmt}')]"
    confirm = esperar_elemento(driver, confirm_xpath, timeout=10)
    if not confirm:
        print("[CALENDARIO] Confirmação não encontrada pelo h2, verificando tabela...")
        linhas_data = espera.elementos(
            driver,
            f"//tr[.//td[@class='centralizado td-class'][2]//span[normalize-space(.)='{dia_fmt}']]",
            teto=2,
        )
        if len(linhas_data) == 0:
            raise Exception(f"Dia {dia_fmt} não refletido na tabela após clique")
        print(f"[CALENDARIO] Tabela agora contém {len(linhas_data)} linhas com data {dia_fmt}")
    else:
        print(f"[CALENDARIO] Confirmação visual encontrada: {confirm.text}")


def _encontrar_slot_dia(driver: Any, hora_str: str) -> None:
    """Clica no botao Designar Audiencia na linha com o horario especificado."""
    print(f"[SLOT] Procurando slot com horário '{hora_str}'")
    try:
        todas_linhas = espera.elementos(driver, "//tr[.//span[contains(@class,'ng-star-inserted')]]", teto=2)
    except:
        pass

    linha_xpath = f"//tr[td[position()<=2]//span[normalize-space(.)='{hora_str}']]"
    linha = esperar_elemento(driver, linha_xpath, timeout=15)
    if not linha:
        raise Exception(f"Linha com horario '{hora_str}' nao encontrada na pauta diaria")

    print(f"[SLOT] Linha encontrada: {linha.text[:200]}")
    btn_plus = _sub_elemento(linha, 'button[aria-label*="Designar"]')
    if not btn_plus:
        icone = _sub_elemento(linha, 'i.fa-plus-circle')
        if icone is not None:
            btn_plus = _closest_button(driver, icone)
    if not btn_plus:
        raise Exception(
            f"Botao 'Designar Audiencia' nao encontrado na linha do horario {hora_str}"
        )
    print(f"[SLOT] Clicando no botão designar")
    if not safe_click(driver, btn_plus):
        raise Exception("Clique em 'Designar Audiencia' falhou")
    espera.assentar(driver, 0.5)


def _tem_audiencia_marcada(driver: Any, processo_info: Optional[Dict] = None) -> bool:
    """Verifica se o processo tem audiência marcada com base na timeline de movimentos."""
    id_processo = None
    if processo_info:
        id_processo = processo_info.get('id_processo')
    if not id_processo and driver:
        url = getattr(driver, 'current_url', '') or ''
        m = re.search(r'/processo/(\d+)', url)
        if m:
            id_processo = m.group(1)

    if driver and id_processo:
        try:
            from Fix.variaveis import PjeApiClient, session_from_driver
            from fluxos.triagem.api import classificar_audiencia_movimentos
            sess, host = session_from_driver(driver)
            client = PjeApiClient(sess, host)
            itens_mov = client.timeline(
                str(id_processo), buscarDocumentos=False, buscarMovimentos=True
            ) or []

            if itens_mov:
                status, det = classificar_audiencia_movimentos(itens_mov)
                if status == 'TEM_AUDIENCIA':
                    if processo_info is not None:
                        processo_info['tem_audiencia'] = True
                        processo_info['pular_marcar_aud'] = False
                        processo_info['status_audiencia'] = 'TEM_AUDIENCIA'
                    print("[TRIAGEM] _tem_audiencia_marcada via Movimentos: True (caso b: audiencia da autuacao/distribuicao)")
                    return True
                elif status == 'AUDIENCIA_TARDIA':
                    if processo_info is not None:
                        processo_info['tem_audiencia'] = False
                        processo_info['pular_marcar_aud'] = True
                        processo_info['status_audiencia'] = 'AUDIENCIA_TARDIA'
                    print("[TRIAGEM] _tem_audiencia_marcada via Movimentos: False (caso c: audiencia tardia -> trata como SEM AUDIENCIA e pula marcacao)")
                    return False
                else:
                    if processo_info is not None:
                        processo_info['tem_audiencia'] = False
                        processo_info['pular_marcar_aud'] = False
                        processo_info['status_audiencia'] = 'SEM_AUDIENCIA'
                    print("[TRIAGEM] _tem_audiencia_marcada via Movimentos: False (caso a: sem movimento de audiencia)")
                    return False
        except Exception as e:
            print(f"[TRIAGEM] _tem_audiencia_marcada: falha ao consultar API de movimentos ({e}) -- usando fallback DOM")

    try:
        dt = espera.elemento(driver, "dt#audiencias", teto=2)
        if dt:
            is_displayed = getattr(dt, 'is_displayed', lambda: True)
            if (is_displayed() if callable(is_displayed) else True):
                parent_text = ""
                try:
                    parent = _sub_elemento(dt, "./ancestor::*[1]")
                    parent_text = (((getattr(parent, 'text_content', None) and parent.text_content()) or getattr(parent, 'text', '') or '')).strip()
                except Exception:
                    parent_text = (((getattr(dt, 'text_content', None) and dt.text_content()) or getattr(dt, 'text', '') or '')).strip()

                if parent_text:
                    re_data = re.search(r"\b\d{2}/\d{2}/\d{4}\b", parent_text)
                    re_hora = re.search(r"\b\d{2}:\d{2}\b", parent_text)
                    if re_data or re_hora:
                        print("[TRIAGEM] _tem_audiencia_marcada via DOM: True")
                        if processo_info is not None:
                            processo_info['tem_audiencia'] = True
                        return True

            print("[TRIAGEM] _tem_audiencia_marcada via DOM: False (dt#audiencias encontrado mas sem data/hora)")
            if processo_info is not None:
                processo_info['tem_audiencia'] = False
            return False

    except Exception:
        print("[TRIAGEM] _tem_audiencia_marcada via DOM: False (dt#audiencias nao encontrado)")
        if processo_info is not None:
            processo_info['tem_audiencia'] = False
        return False


def _closest_button(driver: Any, elemento: Any) -> Any:
    if elemento is None:
        return None
    closest = getattr(elemento, "closest", None)
    if callable(closest):
        try:
            pai = closest("button")
            if pai is not None:
                return pai
        except Exception:
            pass
    for metodo in ("find_element", "query_selector"):
        fn = getattr(elemento, metodo, None)
        if not callable(fn):
            continue
        try:
            pai = (
                fn("xpath", "./ancestor::button[1]")
                if metodo == "find_element"
                else fn("xpath=./ancestor::button[1]")
            )
            if pai is not None:
                return pai
        except Exception:
            pass
    try:
        return _executar_js(driver, "return arguments[0].closest('button');", elemento)
    except Exception:
        return None


_HOOK_DIAG = None


_JS_VALOR_PROCESSO = """
(function(){
  var el = document.querySelector('mat-dialog-container input#inputNumeroProcesso');
  return el ? (el.value || '').trim() : null;
})()
"""

# Por que 'insertFromPaste' e nao 'insertText': e o tipo de evento que o
# formatado faz o dialog aceitar -- e o Angular do PJe trata esse inputType
_JS_COLAR_PROCESSO = """
  var el = document.querySelector('mat-dialog-container input#inputNumeroProcesso');
  if (!el) return {ok:false, erro:'campo inputNumeroProcesso nao encontrado'};

  var txt = String((typeof arg !== 'undefined' ? arg : (typeof arguments !== 'undefined' ? arguments[0] : '')) || '').trim();

  try { if (window.focus) window.focus(); } catch (e) {}
  try { el.focus(); } catch (e) {}

  // 1) Dispara evento paste (colagem) antes de inserir o valor
  try {
    var pasteEv = new ClipboardEvent('paste', { bubbles: true, cancelable: true });
    el.dispatchEvent(pasteEv);
  } catch (ePaste) {
    try {
      var ce = new CustomEvent('paste', { bubbles: true, cancelable: true });
      el.dispatchEvent(ce);
    } catch (ePaste2) {}
  }

  // 2) Setter nativo de value (HTMLInputElement.prototype - padrão +pje/gigs-plugin.js)
  var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value');
  if (setter && setter.set) {
    setter.set.call(el, txt);
  } else {
    el.value = txt;
  }

  // Helper triggerEvent idêntico ao gigs-plugin / mini-selenium
  function triggerEvent(target, type, keycode) {
    if (keycode) {
      try {
        var ke = new KeyboardEvent(type, { bubbles: true, cancelable: true, key: 'Enter', code: 'Enter' });
        try { Object.defineProperty(ke, 'keyCode', { get: function() { return keycode; } }); } catch (err) {}
        try { Object.defineProperty(ke, 'which', { get: function() { return keycode; } }); } catch (err) {}
        target.dispatchEvent(ke);
      } catch (e1) {}
    } else {
      if ('createEvent' in document) {
        try {
          var ev = document.createEvent('HTMLEvents');
          ev.initEvent(type, false, true);
          target.dispatchEvent(ev);
        } catch (e2) {}
      }
      try {
        target.dispatchEvent(new Event(type, { bubbles: true, cancelable: true }));
      } catch (e3) {}
      if (type === 'input') {
        try {
          target.dispatchEvent(new InputEvent('input', { bubbles: true, cancelable: true, inputType: 'insertFromPaste', data: txt }));
        } catch (e4) {}
      }
    }
  }

  // 3) Disparo de eventos idêntico ao gigs-plugin.js
  triggerEvent(el, 'input');
  triggerEvent(el, 'change');
  triggerEvent(el, 'dateChange');
  triggerEvent(el, 'keyup');

  // 4) Simular tecla Enter (keyCode 13) idêntica ao gigs-plugin.js (simularTecla)
  function simularTecla(target, letra, codigo) {
    var ev0 = new KeyboardEvent('keydown', { key: letra, code: letra, keyCode: codigo, which: codigo, bubbles: true, cancelable: true });
    var ev1 = new KeyboardEvent('keypress', { key: letra, code: letra, keyCode: codigo, which: codigo, bubbles: true, cancelable: true });
    var ev2 = new KeyboardEvent('keyup', { key: letra, code: letra, keyCode: codigo, which: codigo, bubbles: true, cancelable: true });
    target.dispatchEvent(ev0);
    target.dispatchEvent(ev1);
    target.dispatchEvent(ev2);
  }
  simularTecla(el, 'Enter', 13);

  // 5) Blur no input (gigs-plugin: el.blur())
  try { el.blur(); } catch (e) {}
  triggerEvent(el, 'blur');
  triggerEvent(el, 'focusout');

  return {ok:true, valor:(el.value || '')};
"""


def _tirar_foco_body_dialog(driver: Any) -> None:
    """Tira o foco do campo do processo clicando no body/content da dialog (mat-dialog-container)."""
    try:
        _executar_js(driver, """
            if (document.activeElement && document.activeElement.blur) {
                try { document.activeElement.blur(); } catch(e) {}
            }
            var dlgBody = document.querySelector('mat-dialog-container .mat-dialog-content')
                       || document.querySelector('mat-dialog-container mat-dialog-content')
                       || document.querySelector('mat-dialog-container .mat-dialog-title')
                       || document.querySelector('mat-dialog-container');
            if (dlgBody) {
                try { dlgBody.click(); } catch(e) {}
                try { dlgBody.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, view: window })); } catch(e) {}
            }
        """)
    except Exception:
        pass

    page = getattr(driver, "page", None)
    if page is not None:
        try:
            loc = page.locator("mat-dialog-container .mat-dialog-content, mat-dialog-container mat-dialog-content, mat-dialog-container").first
            if loc.count() > 0 and loc.is_visible():
                loc.click(position={"x": 10, "y": 10}, timeout=2000, force=True)
                print("[MARCAR_AUD] Clique no body da dialog executado (Playwright locator)")
        except Exception:
            pass


_JS_LIMPAR_CAMPO_PROCESSO = """
  var el = document.querySelector('mat-dialog-container input#inputNumeroProcesso');
  if (!el) return {ok:false};
  var setter = Object.getOwnPropertyDescriptor(
      window.HTMLInputElement.prototype, 'value').set;
  try { el.focus(); } catch (e) {}
  setter.call(el, '');
  try {
    el.dispatchEvent(new InputEvent('input', {
      bubbles: true, inputType: 'deleteContentBackward'
    }));
  } catch (e) {
    try {
      var e2 = document.createEvent('HTMLEvents');
      e2.initEvent('input', true, true);
      el.dispatchEvent(e2);
    } catch (e3) {}
  }
  return {ok:true, valor:''};
"""


def _clicar_confirmar(driver: Any, botao: Any = None) -> bool:
    """Clica em Confirmar no modal de audiencia simulando o ponteiro fisico (hover + click)."""
    page = getattr(driver, "page", None)
    if page is not None:
        try:
            loc = page.locator("mat-dialog-container button").filter(has_text="Confirmar").first
            loc.scroll_into_view_if_needed(timeout=2000)
            loc.hover(timeout=2000)
            loc.click(timeout=5000)
            print("[MARCAR_AUD] Confirmar: hover + click nativo locator")
            return True
        except Exception as e:
            print(f"[MARCAR_AUD] locator hover/click falhou: {e}")

    handle = getattr(botao, "_handle", None) if botao else None
    if handle is not None:
        try:
            handle.scroll_into_view_if_needed(timeout=2000)
            handle.hover(timeout=2000)
            handle.click(timeout=5000)
            print("[MARCAR_AUD] Confirmar: hover + click via handle")
            return True
        except Exception:
            pass

    seletor_xpath = "//mat-dialog-container//button[.//span[contains(normalize-space(.), 'Confirmar')] or normalize-space(.)='Confirmar']"
    if click_headless_safe(driver, seletor_xpath, by=By.XPATH, timeout=5):
        print("[MARCAR_AUD] Confirmar: click_headless_safe")
        return True

    if botao:
        try:
            safe_click(driver, botao)
            print("[MARCAR_AUD] Confirmar: safe_click")
            return True
        except Exception as e:
            print(f"[MARCAR_AUD] safe_click falhou: {type(e).__name__}: {e}")

    return False


def _botao_confirmar_modal(driver: Any) -> Any:
    """Elemento do botao Confirmar dentro do mat-dialog-container."""
    return esperar_elemento(
        driver,
        "//mat-dialog-container//button[.//span[contains(normalize-space(.), 'Confirmar')] or normalize-space(.)='Confirmar']",
        by=By.XPATH,
        timeout=8,
    )


def _audiencia_designada(driver: Any) -> Tuple[bool, str]:
    """Diz se a designacao foi ACEITA, pela reacao do PJe ao clicar Confirmar."""
    js = """
    (function(){
      function txt(e){ return e ? (e.textContent||'').replace(/\\s+/g,' ').trim() : ''; }

      // 1) snackbar de erro
      var sn = document.querySelectorAll(
        'simple-snack-bar, .snack-bar-container, mat-snack-bar-container, ' +
        '.mat-snack-bar-container, [class*="snack"]');
      for (var i = 0; i < sn.length; i++) {
        var t = txt(sn[i]);
        if (t) return {estado:'erro', detalhe:t.slice(0,300)};
      }

      // 2) dialog substituida pela confirmacao
      var d = document.querySelector('mat-dialog-container');
      if (!d) return {estado:'fechou', detalhe:''};
      var corpo = txt(d);
      if (/designa[cç][aã]o\\s+confirmada/i.test(corpo)) {
        return {estado:'sucesso', detalhe:corpo.slice(0,300)};
      }
      // ainda na mesma tela de "Novo Horario"
      if (/novo\\s+hor[aá]rio/i.test(corpo)) {
        return {estado:'aberta', detalhe:corpo.slice(0,200)};
      }
      return {estado:'outra', detalhe:corpo.slice(0,200)};
    })()
    """
    res = None
    page = getattr(driver, "page", None)
    if page is not None:
        try:
            res = page.evaluate(js)
        except Exception:
            res = None
    if res is None:
        try:
            res = _executar_js(driver, js)
        except Exception:
            res = None
    if not isinstance(res, dict):
        return False, "estado desconhecido"

    estado = res.get("estado")
    detalhe = str(res.get("detalhe") or "")
    if estado == "sucesso":
        return True, detalhe
    return False, detalhe or str(estado)


def _tipo_audiencia_atual(driver: Any) -> str:
    """Texto do tipo de audiencia selecionado no modal ('' se indisponivel)."""
    js = """
    (function(){
      var s = document.querySelector('mat-dialog-container mat-select');
      if (!s) return '';
      var v = s.querySelector('span.mat-select-value-text')
           || s.querySelector('.mat-select-value');
      return v ? (v.textContent || '').replace(/\\s+/g,' ').trim() : '';
    })()
    """
    page = getattr(driver, "page", None)
    if page is not None:
        try:
            return page.evaluate(js) or ""
        except Exception:
            pass
    try:
        return _executar_js(driver, js) or ""
    except Exception:
        return ""


def _executar_js_com_arg(driver: Any, corpo: str, arg: Any) -> Any:
    """Executa um corpo JS (com `arg` e `arguments[0]`) em Playwright ou Selenium."""
    page = getattr(driver, "page", None)
    if page is not None:
        try:
            return page.evaluate("function(arg) { %s }" % corpo, arg)
        except Exception as e:
            print(f"[MARCAR_AUD] JS via page falhou: {type(e).__name__}: {e}")
    try:
        return _executar_js(driver, "return (function(arg){ %s })(arguments[0]);" % corpo, arg)
    except Exception as e:
        print(f"[MARCAR_AUD] JS via driver falhou: {type(e).__name__}: {e}")
    return None


def _limpar_campo_processo(driver: Any) -> None:
    """Limpa o campo de numero antes de digitar."""
    _executar_js_com_arg(driver, _JS_LIMPAR_CAMPO_PROCESSO, "")


def _colar_numero_processo(driver: Any, valor: str) -> str:
    """Cola o numero do processo no campo de uma vez (estrategia validada)."""
    texto = str(valor or "").strip()
    if not texto:
        return ""

    resultado = _executar_js_com_arg(driver, _JS_COLAR_PROCESSO, texto)
    if isinstance(resultado, dict) and resultado.get("ok"):
        return str(resultado.get("valor") or "")
    return _valor_processo_no_modal(driver) or ""


def _tipo_ok(atual: Optional[str], desejado: str) -> bool:
    """True se o tipo atual e exatamente o desejado."""
    a = " ".join(str(atual or "").split()).casefold()
    d = " ".join(str(desejado or "").split()).casefold()
    if not a:
        return False
    if "videoconfer" in a:
        return False
    return a == d


def _valor_processo_no_modal(driver: Any) -> Optional[str]:
    """Valor atual do campo de numero no modal (None se o campo nao existe)."""
    page = getattr(driver, "page", None)
    try:
        if page is not None:
            return page.evaluate(_JS_VALOR_PROCESSO)
    except Exception as e:
        print(f"[MARCAR_AUD] leitura do numero via page falhou: {e}")
    try:
        return _executar_js(driver, _JS_VALOR_PROCESSO)
    except Exception as e:
        print(f"[MARCAR_AUD] leitura do numero via driver falhou: {e}")
    return None


def _somente_digitos(texto: Optional[str]) -> str:
    """Normaliza numero de processo para comparacao (so digitos)."""
    return "".join(c for c in str(texto or "") if c.isdigit())


# O painel e renderizado no overlay do CDK, fora do mat-dialog-container.
_SEL_OPCAO_PROCESSO = ".mat-autocomplete-panel mat-option"

_JS_INDICE_OPCAO_PROCESSO = """
(function(alvo){
  var ops = Array.prototype.slice.call(
      document.querySelectorAll('.mat-autocomplete-panel mat-option'));
  for (var i = 0; i < ops.length; i++) {
    var d = (ops[i].textContent || '').replace(/\\D/g, '');
    if (d === alvo) return i;
  }
  return -1;
})
"""

_MIN_DIGITOS_BUSCA_PROCESSO = 10


def _indice_opcao_processo(driver: Any, alvo: str) -> int:
    """Indice da mat-option do autocomplete cujo numero (so digitos) e `alvo`; -1 se nao ha."""
    page = getattr(driver, "page", None)
    if page is None:
        return -1
    try:
        return int(page.evaluate(_JS_INDICE_OPCAO_PROCESSO + "(%r)" % alvo))
    except Exception:
        return -1


def _selecionar_processo_por_autocomplete(driver: Any, alvo: str) -> bool:
    """Digita o numero tecla a tecla e escolhe a opcao no autocomplete do PJe."""
    page = getattr(driver, "page", None)
    if page is None or not alvo:
        return False

    try:
        campo = page.locator(
            "mat-dialog-container input#inputNumeroProcesso"
        ).first
        if campo.count() == 0:
            print("[MARCAR_AUD] Campo do numero nao encontrado para digitar")
            return False
        campo.click(timeout=3000)
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.press("Backspace")
    except Exception as e:
        print(f"[MARCAR_AUD] Falha ao focar/limpar o campo do numero: {type(e).__name__}: {e}")
        return False

    expr_opcao = (
        "Array.from(document.querySelectorAll(%r)).some(o => "
        "(o.textContent || '').replace(/\\D/g, '') === %r)" % (_SEL_OPCAO_PROCESSO, alvo)
    )

    indice = -1
    for pos, digito in enumerate(alvo, start=1):
        try:
            page.keyboard.type(digito)
        except Exception as e:
            print(f"[MARCAR_AUD] Falha ao digitar '{digito}': {type(e).__name__}: {e}")
            return False
        if pos < _MIN_DIGITOS_BUSCA_PROCESSO:
            continue
        if espera.ate_js(driver, expr_opcao, teto=2.5 if pos == _MIN_DIGITOS_BUSCA_PROCESSO else 1.2):
            indice = _indice_opcao_processo(driver, alvo)
            if indice >= 0:
                print(f"[MARCAR_AUD] Opcao do processo apareceu com {pos} digitos digitados")
                break

    if indice < 0:
        print(f"[MARCAR_AUD] ❌ Autocomplete nao ofereceu o processo {alvo} apos digitar tudo")
        _hook_diag("autocomplete_sem_opcao", alvo=alvo)
        return False

    _hook_diag("autocomplete_antes_clicar", indice=indice)
    try:
        page.locator(_SEL_OPCAO_PROCESSO).nth(indice).click(timeout=3000)
    except Exception as e:
        print(f"[MARCAR_AUD] Falha ao clicar na opcao do autocomplete: {type(e).__name__}: {e}")
        _hook_diag("autocomplete_clique_falhou", erro=str(e))
        return False

    expr_valor = (
        "(function(){var i=document.querySelector('mat-dialog-container input#inputNumeroProcesso');"
        "return !!i && (i.value||'').replace(/\\D/g,'')===%r;})()" % alvo
    )
    if not espera.ate_js(driver, expr_valor, teto=3):
        print("[MARCAR_AUD] ⚠️ Input nao refletiu o numero apos clicar na opcao")
        _hook_diag("autocomplete_input_vazio")
        return False

    _hook_diag("autocomplete_selecionado")

    print(f"[MARCAR_AUD] Processo selecionado no autocomplete: {_valor_processo_no_modal(driver)!r}")
    return True


def _preencher_numero_por_colagem(driver: Any, texto: str, page: Any) -> None:
    """Fallback: cola o número no campo (clipboard + setter nativo + eventos do gigs-plugin)."""
    if page:
        try:
            page.evaluate("async (t) => { try { await navigator.clipboard.writeText(t); } catch(e){} }", texto)
            loc = page.locator("mat-dialog-container input#inputNumeroProcesso").first
            if loc.count() > 0:
                loc.click(timeout=3000)
                page.keyboard.press("ControlOrMeta+a")
                page.keyboard.press("ControlOrMeta+v")
                espera.assentar(driver, 0.4)
        except Exception as e:
            print(f"[MARCAR_AUD] Clipboard paste Playwright: {e}")

    _colar_numero_processo(driver, texto)

    if page:
        try:
            page.keyboard.press("Enter")
        except Exception:
            pass

    espera.assentar(driver, 1.0)

    if page:
        try:
            opt = page.locator("mat-autocomplete mat-option, div.mat-autocomplete-panel mat-option").first
            if opt.count() > 0 and opt.is_visible():
                print("[MARCAR_AUD] Opcao de autocomplete detectada -- clicando para selecionar")
                opt.click()
                espera.assentar(driver, 0.5)
        except Exception:
            pass


def _garantir_numero_processo(
    driver: Any, numero_processo: str, timeout: Union[int, float] = 25
) -> bool:
    """Preenche o numero do processo no padrão +pje/gigs-plugin e clica em Confirmar com espera correta."""
    alvo = _somente_digitos(numero_processo)
    if not alvo:
        print("[MARCAR_AUD] Numero de processo vazio -- nada a preencher")
        return False

    texto = str(numero_processo).strip()
    if len(alvo) == 20 and "-" not in texto:
        texto = (
            f"{alvo[:7]}-{alvo[7:9]}.{alvo[9:13]}."
            f"{alvo[13]}.{alvo[14:16]}.{alvo[16:20]}"
        )

    page = getattr(driver, "page", None)

    val_atual = _valor_processo_no_modal(driver) or ""
    if not (alvo in _somente_digitos(val_atual)):
        espera.assentar(driver, 0.8)
        val_atual = _valor_processo_no_modal(driver) or ""

    pre_preenchido = alvo in _somente_digitos(val_atual)
    if pre_preenchido:
        print(f"[MARCAR_AUD] Campo já pré-preenchido pelo PJe: {val_atual!r}")
    else:
        print(f"[MARCAR_AUD] Preenchendo numero do processo no padrão +pje/gigs-plugin: {texto}")

    selecionado = bool(page) and _selecionar_processo_por_autocomplete(driver, alvo)

    if selecionado:
        if not espera.ate_js(
            driver,
            "__pjeEls('mat-dialog-container button').some(b => "
            "/Confirmar/.test(b.textContent || '') && !b.disabled && "
            "!b.classList.contains('disabled'))",
            teto=5,
        ):
            print("[MARCAR_AUD] ⚠️ Confirmar continua desabilitado após selecionar o processo")
    else:
        print("[MARCAR_AUD] ⚠️ Seleção por autocomplete falhou -- tentando colagem (fallback)")
        _preencher_numero_por_colagem(driver, texto, page)

        print("[MARCAR_AUD] Clicando no body da dialog para retirar foco do campo...")
        _tirar_foco_body_dialog(driver)

    try:
        espera.ate_sumir(
            driver,
            "mat-dialog-container mat-progress-bar, mat-dialog-container mat-spinner, mat-progress-bar, .mat-progress-bar",
            teto=8
        )
    except Exception:
        pass

    # b) Assentamento para não clicar rápido demais (evita erro 'Consulte o processo')
    espera.assentar(driver, 0.6 if selecionado else 2.5)

    val_final = _valor_processo_no_modal(driver) or ""
    print(f"[MARCAR_AUD] Valor no modal antes de Confirmar: {val_final!r}")

    botao = _botao_confirmar_modal(driver)
    if not botao:
        print("[MARCAR_AUD] ❌ Botao Confirmar nao encontrado")
        return False

    print("[MARCAR_AUD] Clicando em Confirmar...")
    _hook_diag("pre_confirmar")

    if not _clicar_confirmar(driver, botao):
        print("[MARCAR_AUD] ❌ Nao consegui clicar em Confirmar")
        _hook_diag("falha_dialog_aberta", estado="clique em Confirmar falhou")
        return False

    limite = _t_monotonic() + float(timeout)
    ultimo = None

    while _t_monotonic() < limite:
        ok, detalhe = _audiencia_designada(driver)
        if ok:
            print(f"[MARCAR_AUD] ✅ Audiencia designada (dialog={detalhe[:120]!r})")
            _hook_diag("apos_confirmar")
            return True

        if detalhe != ultimo:
            ultimo = detalhe
            print(f"[MARCAR_AUD]   aguardando reacao... {detalhe[:120]!r}")

            if "consulte o processo" in detalhe.casefold():
                print("[MARCAR_AUD] ⚠️ PJe indicou 'Consulte o processo' -- aplicando retry com clique no body e espera extra...")
                _tirar_foco_body_dialog(driver)
                espera.assentar(driver, 2.0)
                botao_retry = _botao_confirmar_modal(driver)
                if botao_retry:
                    _clicar_confirmar(driver, botao_retry)

        _t_sleep(0.4)

    ok, detalhe = _audiencia_designada(driver)
    if ok:
        print(f"[MARCAR_AUD] ✅ Audiencia designada")
        _hook_diag("apos_confirmar")
        return True

    print(f"[MARCAR_AUD] ❌ Designacao nao confirmada: {detalhe[:200]!r}")
    if "consulte o processo" in detalhe.casefold():
        print("[MARCAR_AUD]    (o PJe nao reconheceu o processo colado)")
    print("[MARCAR_AUD] ⛔ Dialog MANTIDA ABERTA para inspecao")
    _hook_diag("recusa", detalhe=detalhe)
    return False


def _selecionar_tipo_audiencia(driver: Any, rito: str) -> bool:
    """Seleciona o Tipo da audiencia: 'Una' ou 'Una (rito sumaríssimo)'."""
    desejado = (
        "Una (rito sumaríssimo)" if str(rito).upper() == "ATSUM" else "Una"
    )
    print(f"[MARCAR_AUD] Tipo desejado: {desejado!r}")

    for tentativa in (1, 2):
        atual = _texto_select_tipo(driver)
        if atual and atual.strip().lower() == desejado.lower():
            print(f"[MARCAR_AUD] Tipo ja correto: {atual!r}")
            return True

        print(f"[MARCAR_AUD] Abrindo dropdown de tipo (tentativa {tentativa}); atual={atual!r}")
        try:
            sel = esperar_elemento(driver, "mat-dialog-container mat-select", timeout=8)
            if not sel:
                print("[MARCAR_AUD] mat-select de tipo nao encontrado")
                return False
            safe_click(driver, sel)
            espera.assentar(driver, 0.6)
            if not espera.ate_aparecer(driver, "div.mat-select-panel mat-option", teto=8):
                print("[MARCAR_AUD] Painel de opcoes nao abriu")
                continue

            seletor_alvo = (
                f"//div[@class and contains(@class,'mat-select-panel')]"
                f"//mat-option[@name={_xp_lit(desejado)}"
                f" or .//span[contains(@class,'mat-option-text')"
                f" and normalize-space(.)={_xp_lit(desejado)}]]"
            )
            opcao = esperar_elemento(driver, seletor_alvo, by=By.XPATH, timeout=4)

            if not opcao:
                try:
                    todas = espera.elementos(
                        driver, "div.mat-select-panel mat-option", teto=2) or []
                except Exception:
                    todas = []
                textos = []
                for t in todas:
                    try:
                        textos.append((t.text or "").strip())
                    except Exception:
                        textos.append("")
                relevantes = [x for x in textos if "una" in x.lower()]
                print(f"[MARCAR_AUD] Opcoes 'Una' disponiveis: {relevantes}")
                print(f"[MARCAR_AUD] ❌ Opcao exata {desejado!r} nao encontrada")
                continue

            txt = ""
            try:
                txt = (opcao.text or "").strip()
            except Exception:
                pass
            if "videoconfer" in txt.lower():
                print(f"[MARCAR_AUD] ❌ Opcao inesperada (videoconferencia): {txt!r}")
                continue

            print(f"[MARCAR_AUD] Selecionando tipo: {txt!r}")
            safe_click(driver, opcao)
            espera.assentar(driver, 0.6)

            novo = _texto_select_tipo(driver)
            print(f"[MARCAR_AUD] Tipo apos selecao: {novo!r}")
            if novo and novo.strip().lower() == desejado.lower():
                return True
        except Exception as e:
            print(f"[MARCAR_AUD] Falha ao selecionar tipo: {type(e).__name__}: {e}")

    return False


def _xp_lit(texto: str) -> str:
    """Monta um literal XPath seguro para textos com apostrofo/aspas."""
    if "'" not in texto:
        return f"'{texto}'"
    if '"' not in texto:
        return f'"{texto}"'
    partes = texto.split("'")
    return "concat(" + ", \"'\", ".join(f"'{p}'" for p in partes) + ")"


def _texto_select_tipo(driver: Any) -> str:
    """Alias historico de `_tipo_audiencia_atual` (mantido por compatibilidade)."""
    return _tipo_audiencia_atual(driver)


def _aud_estado_resumido(driver: Any) -> str:
    """Resumo de uma linha do estado do modal, para mensagens de erro."""
    valor = _valor_processo_no_modal(driver)
    tipo = _texto_select_tipo(driver)
    ok, detalhe = _audiencia_designada(driver)
    return (
        f"numero={valor!r} tipo={tipo!r} designada={ok} "
        f"reacao={detalhe[:80]!r}"
    )


def _hook_diag(etapa: str, **info: Any) -> None:
    """Dispara o hook de diagnostico, se instalado (nunca propaga excecao)."""
    if _HOOK_DIAG is None:
        return
    try:
        _HOOK_DIAG(etapa, info)
    except Exception as e:  # pragma: no cover - diagnostico nunca deve quebrar
        print(f"[MARCAR_AUD] hook de diagnostico falhou ({etapa}): {e}")


def _texto_modal_audiencia(driver: Any) -> str:
    """Texto (minusculo) do conteudo atual do modal de audiencia."""
    script = (
        "(function(){var d=document.querySelector('mat-dialog-container');"
        "return d ? (d.textContent || '') : '';})()"
    )
    try:
        bruto = _executar_js(driver, script) or ""
        return " ".join(str(bruto).split()).lower()
    except Exception as e:
        print(f"[MARCAR_AUD] Falha ao ler texto do modal: {e}")
        return ""


def _capturar_toast(driver: Any) -> str:
    """Texto do toast/snackbar de erro, se houver (aguarda ~2s)."""
    for seletor in ("simple-snack-bar", ".snack-bar-container", "mat-snack-bar-container"):
        try:
            el = espera.elemento(driver, seletor, teto=2)
            if el is None:
                continue
            txt = (
                (getattr(el, "text_content", None) and el.text_content())
                or getattr(el, "text", "")
                or ""
            )
            txt = " ".join(str(txt).split())
            if txt:
                print(f"[MARCAR_AUD] Toast capturado: '{txt}'")
                return txt
        except Exception:
            continue
    return ""


def _fechar_dialog_confirmacao(driver: Any) -> bool:
    """Fecha a dialog 'Designação Confirmada' clicando no botão Fechar."""
    page = getattr(driver, "page", None)
    espera.assentar(driver, 0.4)

    if page:
        try:
            loc = page.locator("mat-dialog-container button").filter(has_text="Fechar").first
            if loc.count() > 0:
                loc.scroll_into_view_if_needed(timeout=2000)
                loc.hover(timeout=1000)
                loc.click(timeout=3000)
                print("[MARCAR_AUD] Fechar clicado via page.locator(Fechar)")
        except Exception as e:
            print(f"[MARCAR_AUD] locator Fechar falhou: {e}")

        # Se ainda estiver aberta, envia Enter (pois o Fechar recebe cdk-focused)
        try:
            if not espera.ate_sumir(driver, "mat-dialog-container", teto=1):
                page.keyboard.press("Enter")
                print("[MARCAR_AUD] Tecla Enter enviada para o botao Fechar")
        except Exception:
            pass

    if not espera.ate_sumir(driver, "mat-dialog-container", teto=1):
        try:
            _executar_js(driver, """
                var dlg = document.querySelector('mat-dialog-container');
                if (dlg) {
                    var btns = Array.from(dlg.querySelectorAll('button'));
                    var b = btns.find(function(x) {
                        return (x.textContent || '').trim().toLowerCase().includes('fechar');
                    }) || dlg.querySelector('div.container-botoes button');
                    if (b) {
                        b.click();
                        var w = b.querySelector('span.mat-button-wrapper');
                        if (w) w.click();
                        b.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, view: window }));
                    }
                }
            """)
            print("[MARCAR_AUD] Fechar acionado via JS no mat-dialog-container")
        except Exception:
            pass

    if not espera.ate_sumir(driver, "mat-dialog-container", teto=1) and page:
        try:
            page.keyboard.press("Escape")
            print("[MARCAR_AUD] Escape enviado como fallback final")
        except Exception:
            pass

    sumiu = espera.ate_sumir(driver, "mat-dialog-container", teto=5)
    if sumiu:
        print("[MARCAR_AUD] Painel de confirmacao fechado com sucesso")
    else:
        print("[MARCAR_AUD] ⚠️ Painel de confirmacao ainda presente")
    return sumiu


def _normalizar_texto_aud(valor: Any) -> str:
    import unicodedata
    txt = str(valor or "").strip().lower()
    txt = unicodedata.normalize("NFD", txt)
    txt = "".join(ch for ch in txt if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", txt)


def _extrair_lista_api_aud(data: Any) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for chave in ("resultado", "content", "itens", "lista", "dados"):
            if isinstance(data.get(chave), list):
                return data[chave]
    return []


def _alterar_juizo_digital_api(client: Any, pid: int, valor: bool) -> bool:
    """Altera juizoDigital via API REST (espelho de RoboPJE alterarJuizoDigitalAud)."""
    res = client.request_gateway("GET", f"/pje-comum-api/api/processos/id/{pid}")
    proc = res.get("data") if res.get("ok") and isinstance(res.get("data"), dict) else None
    if not proc or not proc.get("id"):
        return False
    desejado = bool(valor)
    if bool(proc.get("juizoDigital")) == desejado:
        return True
    payload = dict(proc)
    payload["juizoDigital"] = desejado
    if isinstance(payload.get("processoJT"), dict):
        pjt = dict(payload["processoJT"])
        pjt["idProcesso"] = proc["id"]
        payload["processoJT"] = pjt
    res_put = client.request_gateway(
        "PUT",
        f"/pje-comum-api/api/processos/{proc['id']}",
        params={"alteracaoParcial": "true"},
        json_data=payload,
    )
    return bool(res_put.get("ok"))


def _marcar_aud_via_api(
    driver: Any,
    numero_processo: str,
    rito: str,
    id_processo: Optional[Union[str, int]] = None,
) -> Tuple[bool, Optional[Any]]:
    """Marca a próxima audiência Una via API REST (espelho de RoboPJE executarAudNova/marcarAudienciaApi)."""
    try:
        from Fix.variaveis import PjeApiClient, session_from_driver

        sess, host = session_from_driver(driver)
        if not sess or not host:
            return False, None
        client = PjeApiClient(sess, host)
    except Exception as e:
        print(f"[MARCAR_AUD][API] Sessao API indisponivel: {type(e).__name__}: {e}")
        return False, None

    pid_str = str(id_processo or "").strip()
    if not pid_str.isdigit():
        m = re.search(r"/processo/(\d+)", getattr(driver, "current_url", "") or "")
        if m:
            pid_str = m.group(1)
    if not pid_str.isdigit() and numero_processo:
        try:
            pid_api = client.id_processo_por_numero(numero_processo)
            if pid_api:
                pid_str = str(pid_api)
        except Exception:
            pass
    if not pid_str.isdigit():
        print("[MARCAR_AUD][API] id_processo indisponivel para marcacao via API")
        return False, None
    pid = int(pid_str)

    res_proc = client.request_gateway("GET", f"/pje-comum-api/api/processos/id/{pid}")
    proc = res_proc.get("data") if res_proc.get("ok") and isinstance(res_proc.get("data"), dict) else None
    if not proc or not proc.get("id"):
        print(f"[MARCAR_AUD][API] Processo {pid} nao encontrado na API: {res_proc.get('error')}")
        return False, None

    era_100_digital = bool(proc.get("juizoDigital"))
    try:
        if era_100_digital:
            print(f"[MARCAR_AUD][API] Desmarcando Juizo 100% Digital temporariamente (pid={pid})...")
            _alterar_juizo_digital_api(client, pid, False)

        classe = proc.get("classeJudicial")
        sigla_classe = (
            classe.get("sigla", "") if isinstance(classe, dict) else str(classe or "")
        ).upper().strip()
        is_atsum = (sigla_classe == "ATSUM") or (str(rito or "").upper().strip() == "ATSUM")

        oj = proc.get("orgaoJulgador")
        id_oj = int(
            (oj.get("id") if isinstance(oj, dict) else None)
            or proc.get("idOrgaoJulgador")
            or 187
        )

        res_salas = client.request_gateway(
            "GET", "/pje-comum-api/api/salasaudiencias", params={"idOrgaoJulgador": id_oj}
        )
        salas = _extrair_lista_api_aud(res_salas.get("data")) if res_salas.get("ok") else []
        if not salas or not isinstance(salas[0], dict) or not salas[0].get("id"):
            print(f"[MARCAR_AUD][API] Nenhuma sala encontrada para OJ {id_oj}")
            return False, None
        id_sala = int(salas[0]["id"])

        res_vagos = client.request_gateway(
            "GET", "/pje-comum-api/api/pautasaudiencias/horariosvagos", params={"idSalaFisica": id_sala}
        )
        vagos = _extrair_lista_api_aud(res_vagos.get("data")) if res_vagos.get("ok") else []
        slot = None
        for v in vagos:
            if not isinstance(v, dict):
                continue
            desc = _normalizar_texto_aud(v.get("descricaoTipoAudiencia"))
            if is_atsum:
                if "una" in desc and "sumar" in desc:
                    slot = v
                    break
            else:
                if desc == "una":
                    slot = v
                    break

        if not slot:
            print(f"[MARCAR_AUD][API] Sem horario vago de Una ({'ATSum' if is_atsum else 'ATOrd'}) na sala {id_sala}")
            return False, None

        dia_iso = str(slot.get("diaUtil") or slot.get("horarioInicial") or "")[:10]
        hora_ini = str(slot.get("horarioInicial") or "")[11:16]
        hora_fim = str(slot.get("horarioFinal") or "")[11:16]

        payload = {
            "idProcesso": pid,
            "idSalaFisica": id_sala,
            "idTipoAudiencia": int(slot["idTipoAudiencia"]),
            "data": f"{dia_iso}T00:00:00",
            "horarioInicial": hora_ini,
            "horarioFinal": hora_fim,
            "buscarProximoHorarioVago": False,
            "validarHorario": True,
        }
        res_des = client.request_gateway(
            "POST", "/pje-comum-api/api/pautasaudiencias/audiencias", json_data=payload
        )
        if not res_des.get("ok"):
            print(f"[MARCAR_AUD][API] POST audiencias falhou (status={res_des.get('status')}): {res_des.get('error')}")
            return False, None

        data_designada = _extrair_data_audiencia(dia_iso)
        print(
            f"[MARCAR_AUD][API] ✅ Audiencia designada via API: {dia_iso} {hora_ini}-{hora_fim} "
            f"(tipo={slot.get('descricaoTipoAudiencia')!r}, sala={id_sala})"
        )
        return True, data_designada
    except Exception as e:
        print(f"[MARCAR_AUD][API] ⚠️ Excecao na marcacao via API: {type(e).__name__}: {e}")
        return False, None
    finally:
        if era_100_digital:
            try:
                _alterar_juizo_digital_api(client, pid, True)
            except Exception as e_rest:
                print(f"[MARCAR_AUD][API] ⚠️ Falha ao restaurar Juizo 100% Digital: {e_rest}")


def _marcar_aud(
    driver: Any,
    numero_processo: str,
    rito: str,
    aba_retorno: str,
    id_processo: Optional[Union[str, int]] = None,
):
    """Marca audiencia no PJe (API-first espelhando RoboPJE Aud Nova, com fallback DOM)."""
    ok_api, data_api = _marcar_aud_via_api(
        driver, numero_processo, rito, id_processo=id_processo
    )
    if ok_api:
        try:
            if aba_retorno and aba_retorno in getattr(driver, "window_handles", []):
                driver.switch_to.window(aba_retorno)
        except Exception:
            pass
        return (True, data_api)

    print("[MARCAR_AUD] Fallback DOM: marcacao via API nao concluiu — tentando via pauta-audiencias...")
    aba_origem = driver.current_window_handle
    url_pauta = f"https://pje.trt2.jus.br/pjekz/pauta-audiencias?maisPje=true&numero={numero_processo}&rito={rito}&fase=Conhecimento"
    print(f"[MARCAR_AUD] 1/7 Abrindo pauta: rito={rito} numero={numero_processo}")
    print(f"[MARCAR_AUD]     url={url_pauta}")
    aba_aud = _abrir_nova_aba(driver, url_pauta, aba_origem, url_fragmento="/pauta-audiencias")
    if not aba_aud:
        print("[MARCAR_AUD] ❌ Aba de pauta nao abriu")
        return False
    print(f"[MARCAR_AUD] 2/7 Aba de pauta aberta: {aba_aud}")

    sucesso = False
    try:
        if not esperar_elemento(driver, "mat-card.card-pauta", by=By.CSS_SELECTOR, timeout=15):
            raise Exception("Tabela de pauta (mat-card.card-pauta) nao carregou")
        print("[MARCAR_AUD] 3/7 Tabela de pauta carregada")
        _hook_diag("tabela_carregada")

        rito_texto = "Una (rito sumaríssimo)" if rito.upper() == 'ATSUM' else "Una"

        linha_xpath = (
            f"//tr[.//td[1]//span[normalize-space(.)='{rito_texto}']]"
        )
        linha = esperar_elemento(driver, linha_xpath, by=By.XPATH, timeout=10)
        if not linha:
            fallback_texto = "Una"
            linha_xpath = f"//tr[.//td[1]//span[starts-with(normalize-space(.), '{fallback_texto}')]]"
            linha = esperar_elemento(driver, linha_xpath, by=By.XPATH, timeout=5)
        if not linha:
            raise Exception("Linha de pauta não encontrada para o rito especificado")

        print(f"[MARCAR_AUD] 4/7 Linha da pauta (rito '{rito_texto}'): {linha.text[:160].strip()}")

        data_str, hora_str = _extrair_data_hora_pauta(linha)
        print(f"[MARCAR_AUD]     data={data_str} hora={hora_str}")
        _navegar_calendario_para_data(driver, data_str)
        print(f"[MARCAR_AUD] 5/7 Calendario posicionado em {data_str}")
        _encontrar_slot_dia(driver, hora_str)
        print(f"[MARCAR_AUD] 6/7 Slot {hora_str} clicado")

        modal = esperar_elemento(driver, "mat-dialog-container", timeout=10)
        if not modal:
            raise Exception("Modal de audiencia nao encontrado")
        print("[MARCAR_AUD]     Modal aberto")

        modal_ok = esperar_elemento(
            driver, "mat-dialog-container input#inputNumeroProcesso", timeout=10
        )
        if not modal_ok:
            modal_ok = esperar_elemento(driver, "mat-dialog-container", timeout=5)
        if not modal_ok:
            raise Exception("Campo numero do processo nao apareceu no modal")

        if not _garantir_numero_processo(driver, numero_processo, timeout=15):
            estado = _aud_estado_resumido(driver)
            raise Exception(
                f"PJe nao aceitou a designacao ao colar o numero -- {estado}"
            )
        print("[MARCAR_AUD] 7/7 Numero do processo OK e designacao CONFIRMADA")

        tipo_atual = _tipo_audiencia_atual(driver)
        desejado = "Una (rito sumaríssimo)" if str(rito).upper() == "ATSUM" else "Una"
        print(f"[MARCAR_AUD] Tipo usado: {tipo_atual or '(vazio)'} | esperado: {desejado}")
        if _tipo_ok(tipo_atual, desejado):
            print("[MARCAR_AUD] Tipo da audiencia OK")
        else:
            print(
                f"[MARCAR_AUD] ⚠️ Tipo diferente do esperado "
                f"(atual={tipo_atual!r}, esperado={desejado!r}) -- "
                "a designacao ja foi aceita pelo PJe"
            )

        _fechar_dialog_confirmacao(driver)
        sucesso = True
        data_designada = _extrair_data_audiencia(data_str)
        if data_designada:
            print(f"[MARCAR_AUD] Data da audiencia confirmada: {data_designada.strftime('%d/%m/%Y')}")
    except Exception as e:
        print(f"[TRIAGEM/ACOES] ❌ _marcar_aud: {type(e).__name__}: {e}")
        try:
            if espera.ate_aparecer(driver, "mat-dialog-container", teto=1):
                estado = _aud_estado_resumido(driver)
                print(f"[MARCAR_AUD] ⛔ Dialog mantida aberta -- {estado}")
                _hook_diag("falha_dialog_aberta", estado=estado)
        except Exception:
            pass
    finally:
        if sucesso:
            try:
                driver.close()
            except Exception:
                pass
            try:
                if aba_retorno in getattr(driver, 'window_handles', []):
                    driver.switch_to.window(aba_retorno)
                    if "/retificar" in (getattr(driver, 'current_url', '') or ''):
                        print("[MARCAR_AUD] Retornou à aba retificar: recolocando 100% digital...")
                        remarcar_100_pos_aud(driver)
            except Exception as e:
                print(f"[MARCAR_AUD] ⚠ Erro ao retornar para aba_retorno/remarcar: {e}")
    return (sucesso, data_designada if sucesso else None)


def _extrair_data_audiencia(texto: str):
    """Extrai a data (dd/mm/aaaa ou aaaa-mm-dd) de um texto da pauta/modal."""
    if not texto:
        return None
    m = re.search(r'(\d{1,2})[/-](\d{1,2})[/-](\d{4})', texto)
    if m:
        d, mth, y = (int(g) for g in m.groups())
        try:
            return _dt(y, mth, d).date()
        except ValueError:
            return None
    m = re.search(r'(\d{4})-(\d{2})-(\d{2})', texto)
    if m:
        y, mth, d = (int(g) for g in m.groups())
        try:
            return _dt(y, mth, d).date()
        except ValueError:
            return None
    return None


def _dia_semana_audiencia(processo_info: Dict):
    """Dia da semana (0=segunda) da audiencia do processo, ou None."""
    data = processo_info.get('data_audiencia')
    if not hasattr(data, 'weekday'):
        bruto = data or processo_info.get('dataProximaAudiencia') or processo_info.get('data_proxima_audiencia')
        if isinstance(bruto, str) and bruto:
            data = _extrair_data_audiencia(bruto)
    return data.weekday() if hasattr(data, 'weekday') else None


_NOMES_DIA = ('segunda-feira', 'terça-feira', 'quarta-feira',
              'quinta-feira', 'sexta-feira', 'sábado', 'domingo')
_DIAS_DESPACHO_NOVO = (0, 1, 4)


def _usa_padrao_novo(processo_info: Dict, numero_processo: str) -> bool:
    """Decide se o despacho deste processo usa ato_v100/ato_vpp (seg/ter/sex)."""
    dia = _dia_semana_audiencia(processo_info)
    if dia is None:
        print(f"[TRIAGEM] {numero_processo}: dia da audiencia desconhecido — usando despacho padrao")
        return False
    nome = _NOMES_DIA[dia]
    novo = dia in _DIAS_DESPACHO_NOVO
    data_str = (
        processo_info['data_audiencia'].strftime('%d/%m/%Y')
        if hasattr(processo_info.get('data_audiencia'), 'strftime')
        else 'data da API'
    )
    despacho_tipo = 'ato_v100/ato_vpp (padrao novo seg/ter/sex)' if novo else 'ato_100/ato_unap (padrao qua/qui)'
    print(f"[TRIAGEM/DESPACHO] {numero_processo}: audiencia em {nome} ({data_str}) -> {despacho_tipo}")
    return novo


_COMENTARIO_CITACAO_PADRAO = "Bianca - Citação"


def _adiantar_pec_domicilio_triagem(
    driver: Any,
    citacao: Dict,
    tag: str,
    id_processo: Optional[Union[str, int]] = None,
) -> bool:
    """Adianta a minuta PEC de citação exclusivamente para réus com Domicílio Eletrônico (espelho RoboPJE)."""
    partes_dom = citacao.get('partes_domicilio') or []
    modelo_dom = citacao.get('pec_domicilio_modelo')
    if not partes_dom or not modelo_dom:
        return False

    try:
        from atos.api_fluxos import comunicacao_judicial_api

        res = comunicacao_judicial_api(
            driver,
            tipo_expediente='Notificação Inicial',
            subtipo='Notificação',
            modelo_nome=modelo_dom,
            prazo=5,
            polo='P',
            sigilo=False,
            todos_polo=True,
            trocar_modelo=False,
            destinatarios_alvo=partes_dom,
            id_processo=str(id_processo) if id_processo else None,
        )
        if res and res.get('ok'):
            print(
                f"[{tag}] ✅ PEC de citacao (Domicilio Eletronico) adiantada via API "
                f"(modelo={modelo_dom!r}, dest={len(partes_dom)})"
            )
            return True
        print(f"[{tag}] ⚠ PEC de citacao (Domicilio Eletronico) nao retornou ok: {res}")
        return False
    except Exception as e:
        print(f"[{tag}] ⚠ Erro ao adiantar PEC de citacao (Domicilio Eletronico): {type(e).__name__}: {e}")
        return False


def _registrar_citacao_triagem(
    driver: Any,
    citacao: Dict,
    tag: str,
    id_processo: Optional[Union[str, int]] = None,
) -> None:
    """Adianta PEC de Domicílio Eletrônico (se houver) e registra comentário GIGS ('Bianca - Citação').

    Segundo padrao (comentado — GIGS com prazo de 1 dia para Bianca usando gigs_obs de def_citacao):
    # for obs in citacao.get('gigs_obs') or []:
    #     try:
    #         criar_gigs(driver, "1", "Bianca", obs)
    #     except Exception as e:
    #         print(f"[{tag}] ❌ Erro ao criar GIGS ({obs}): {e}")
    """
    if citacao.get('com_domicilio', 0) > 0:
        _adiantar_pec_domicilio_triagem(driver, citacao, tag, id_processo=id_processo)

    if not (citacao.get('gigs_obs') or []):
        return
    try:
        criar_comentario(driver, _COMENTARIO_CITACAO_PADRAO)
    except Exception as e:
        print(f"[{tag}] ❌ Erro ao criar comentario ({_COMENTARIO_CITACAO_PADRAO}): {e}")


def acao_bucket_a(
    driver: Any,
    numero_processo: str,
    processo_info: Dict,
) -> Tuple[bool, Optional[str]]:
    """Bucket A: processo sem audiencia marcada e sem 100% digital."""
    if _tem_audiencia_marcada(driver, processo_info):
        print(f"[TRIAGEM/A] Processo {numero_processo} já possui audiência marcada. Pulando marcação.")
        return True, "Já possui audiência"

    try:
        tipo = (processo_info.get('tipo') or '').upper().strip()
        tem_100 = bool(processo_info.get('digital', processo_info.get('tem_100', False)))
        numero_formatado = processo_info.get('numero')
        id_processo = str(processo_info.get('id_processo') or '')
        if not numero_formatado or not id_processo:
            print(f"[TRIAGEM/A] ❌ Falha ao extrair numero/ID do processo {numero_processo}")
            return False, None

        rito = 'ATSUM' if tipo == 'ATSUM' else 'ATVARI'
        print(f"[TRIAGEM/A] rito do processo={tipo!r} -> rito de pauta={rito}")

        pular_marcacao = bool(processo_info.get('pular_marcar_aud'))

        if pular_marcacao:
            print(f"[TRIAGEM/A] ⏩ {numero_processo}: pulando marcacao de pauta (audiencia tardia). Prosseguindo diretamente para citacao e despacho devido.")

        if not tem_100:
            if not pular_marcacao:
                print(f"[TRIAGEM/A] Processo {numero_processo} sem 100% digital. Desmarcando 100% (se houver), marcando audiencia, ativando 100% e despachando.")

                limpar_overlays_headless(driver)

                aba_retificar = desmarcar_100(driver, id_processo)
                _print_saida_funcao(f"desmarcar_100[{numero_processo}]", aba_retificar)
                if not aba_retificar:
                    print(f"[TRIAGEM/A] ❌ Nao foi possivel abrir aba retificar")
                    return False, None

                res_aud = _marcar_aud(driver, numero_formatado, rito, aba_retificar, id_processo=id_processo)
                marcou_aud = res_aud[0] if isinstance(res_aud, tuple) else bool(res_aud)
                data_designada = res_aud[1] if isinstance(res_aud, tuple) else None
                _print_saida_funcao(f"_marcar_aud[{numero_processo}]", marcou_aud)
                if not marcou_aud:
                    print(f"[TRIAGEM/A] ❌ Marcacao de audiencia falhou para {numero_processo}. Despacho abortado.")
                    return False, None
                if data_designada:
                    processo_info['data_audiencia'] = data_designada

                try:
                    if aba_retificar == _SENTINEL_API_100:
                        remarcar_100_pos_aud(driver, id_processo=id_processo)
                    elif aba_retificar in getattr(driver, 'window_handles', []):
                        driver.switch_to.window(aba_retificar)
                        remarcar_100_pos_aud(driver, id_processo=id_processo)
                        driver.close()
                except Exception as e:
                    print(f"[TRIAGEM/A] ⚠ Falha ao remarcar 100%: {e}")

                try:
                    for handle in getattr(driver, 'window_handles', []):
                        driver.switch_to.window(handle)
                        if '/detalhe' in (driver.current_url or ''):
                            break
                except Exception:
                    pass

                limpar_overlays_headless(driver)

            citacao_a = def_citacao(driver, processo_info)
            _print_saida_funcao(f"def_citacao[{numero_processo}]", citacao_a)
            if not citacao_a.get('sucesso', True):
                print(f"[TRIAGEM/A] Polo passivo vazio -- abortando GIGS para {numero_processo}")
                return False, None

            _registrar_citacao_triagem(driver, citacao_a, "TRIAGEM/A", id_processo=id_processo)

            status_msg = "Sem aud (pula marcacao) - despachado (ato_vpp)?" if pular_marcacao else "Sem aud - marcado e despachado (ato_vpp)?"
            status_msg_padrao = "Sem aud (pula marcacao) - despachado (ato_unap)?" if pular_marcacao else "Sem aud - marcado e despachado (ato_unap)?"

            if _usa_padrao_novo(processo_info, numero_processo):
                try:
                    from atos.wrappers_ato import ato_vpp
                    print(f"[TRIAGEM/A] Executando ato_vpp (seg/ter/sex) para {numero_processo}")
                    resultado_ato = ato_vpp(driver, debug=True)
                    _print_saida_funcao(f"ato_vpp[{numero_processo}]", resultado_ato)
                    ok = bool(resultado_ato)
                    return ok, status_msg if ok else None
                except Exception as e:
                    print(f"[TRIAGEM/A] ⚠ Erro ao executar ato_vpp: {e}")
                    return False, None
            else:
                try:
                    from atos.wrappers_ato import ato_unap
                    print(f"[TRIAGEM/A] Executando ato_unap (qua/qui) para {numero_processo}")
                    resultado_ato = ato_unap(driver, debug=True)
                    _print_saida_funcao(f"ato_unap[{numero_processo}]", resultado_ato)
                    ok = bool(resultado_ato)
                    return ok, status_msg_padrao if ok else None
                except Exception as e:
                    print(f"[TRIAGEM/A] ⚠ Erro ao executar ato_unap: {e}")
                    return False, None

        if tipo not in ['ATORD', 'ATSUM', 'ACUM', 'ACCUM']:
            print(f"[TRIAGEM/A] Processo {numero_processo} nao atende criterios de rito. Pulando.")
            return True, "Sem aud - marcado e despachado?"

        if not pular_marcacao:
            aba_retificar = desmarcar_100(driver, id_processo)
            _print_saida_funcao(f"desmarcar_100[{numero_processo}]", aba_retificar)
            if not aba_retificar:
                print(f"[TRIAGEM/A] ❌ Nao foi possivel abrir/usar aba retificar")
                return False, None

            res_aud = _marcar_aud(driver, numero_formatado, rito, aba_retificar, id_processo=id_processo)
            marcou_aud = res_aud[0] if isinstance(res_aud, tuple) else bool(res_aud)
            data_designada = res_aud[1] if isinstance(res_aud, tuple) else None
            _print_saida_funcao(f"_marcar_aud[{numero_processo}]", marcou_aud)
            if not marcou_aud:
                print(f"[TRIAGEM/A] ❌ Marcacao de audiencia falhou para {numero_processo}. Despacho abortado.")
                return False, None
            if data_designada:
                processo_info['data_audiencia'] = data_designada

            try:
                if aba_retificar == _SENTINEL_API_100:
                    remarcar_100_pos_aud(driver, id_processo=id_processo)
                elif aba_retificar in getattr(driver, 'window_handles', []):
                    driver.switch_to.window(aba_retificar)
                    remarcar_100_pos_aud(driver, id_processo=id_processo)
                    driver.close()
            except Exception as e:
                print(f"[TRIAGEM/A] ⚠ Erro ao finalizar retificar: {e}")

            try:
                for handle in getattr(driver, 'window_handles', []):
                    driver.switch_to.window(handle)
                    if '/detalhe' in (driver.current_url or ''):
                        break
            except Exception:
                pass

            limpar_overlays_headless(driver)

        citacao_a2 = def_citacao(driver, processo_info)
        _print_saida_funcao(f"def_citacao_pos_aud[{numero_processo}]", citacao_a2)
        if not citacao_a2.get('sucesso', True):
            print(f"[TRIAGEM/A] Polo passivo vazio apos triagem -- abortando GIGS para {numero_processo}")
            return False, None

        _registrar_citacao_triagem(driver, citacao_a2, "TRIAGEM/A", id_processo=id_processo)

        ok_100 = False
        if _usa_padrao_novo(processo_info, numero_processo):
            try:
                from atos.wrappers_ato import ato_v100
                print(f"[TRIAGEM/A] Executando ato_v100 (seg/ter/sex) para {numero_processo}")
                resultado_ato = ato_v100(driver, debug=True)
                _print_saida_funcao(f"ato_v100[{numero_processo}]", resultado_ato)
                ok_100 = bool(resultado_ato)
            except Exception as e:
                print(f"[TRIAGEM/A] ⚠ Erro ao executar ato_v100: {e}")
                return False, None
        else:
            try:
                from atos.wrappers_ato import ato_100
                print(f"[TRIAGEM/A] Executando ato_100 (qua/qui) para {numero_processo}")
                resultado_ato = ato_100(driver, debug=True)
                _print_saida_funcao(f"ato_100[{numero_processo}]", resultado_ato)
                ok_100 = bool(resultado_ato)
            except Exception as e:
                print(f"[TRIAGEM/A] ⚠ Erro ao executar ato_100: {e}")
                return False, None

        msg_ret = "Sem aud (pula marcacao) - despachado?" if pular_marcacao else "Sem aud - marcado e despachado?"
        return ok_100, msg_ret
    except Exception as e:
        print(f"[TRIAGEM/A] ❌ Erro na acao: {e}")
        traceback.print_exc()
        return False, None


def acao_bucket_b(
    driver: Any,
    numero_processo: str,
    processo_info: Dict,
) -> Tuple[bool, Optional[str]]:
    """Bucket B: processo com audiencia e 100% digital."""
    if not _tem_audiencia_marcada(driver, processo_info):
        print(f"[TRIAGEM/B] Processo {numero_processo} não possui audiência (embora esperado). Forçando bucket A.")
        return acao_bucket_a(driver, numero_processo, processo_info)

    try:
        citacao_b = def_citacao(driver, processo_info)
        _print_saida_funcao(f"def_citacao[{numero_processo}]", citacao_b)
        if not citacao_b.get('sucesso', True):
            print(f"[TRIAGEM/B] Polo passivo vazio -- abortando GIGS para {numero_processo}")
            return False, None

        _registrar_citacao_triagem(driver, citacao_b, "TRIAGEM/B", id_processo=processo_info.get('id_processo'))

        if _usa_padrao_novo(processo_info, numero_processo):
            try:
                from atos.wrappers_ato import ato_v100
                print(f"[TRIAGEM/B] Executando ato_v100 (seg/ter/sex) para {numero_processo}")
                resultado_ato = ato_v100(driver, debug=True)
                _print_saida_funcao(f"ato_v100[{numero_processo}]", resultado_ato)
            except Exception as e:
                print(f"[TRIAGEM/B] ⚠ Erro ao executar ato_v100: {e}")
        else:
            try:
                from atos.wrappers_ato import ato_100
                print(f"[TRIAGEM/B] Executando ato_100 (qua/qui) para {numero_processo}")
                resultado_ato = ato_100(driver, debug=True)
                _print_saida_funcao(f"ato_100[{numero_processo}]", resultado_ato)
            except Exception as e:
                print(f"[TRIAGEM/B] ⚠ Erro ao executar ato_100: {e}")

        return True, "100% digital - despachado?"
    except Exception as e:
        print(f"[TRIAGEM/B] ❌ Erro na acao: {e}")
        traceback.print_exc()
        return False, None


def acao_bucket_c(
    driver: Any,
    numero_processo: str,
    processo_info: Dict,
) -> Tuple[bool, Optional[str]]:
    """Bucket C: processo com audiencia, sem 100% digital."""
    if not _tem_audiencia_marcada(driver, processo_info):
        print(f"[TRIAGEM/C] Processo {numero_processo} nao possui audiencia (classificado como C por engano). Forcando bucket A.")
        return acao_bucket_a(driver, numero_processo, processo_info)

    try:
        citacao_c = def_citacao(driver, processo_info)
        _print_saida_funcao(f"def_citacao[{numero_processo}]", citacao_c)
        if not citacao_c.get('sucesso', True):
            print(f"[TRIAGEM/C] Polo passivo vazio -- abortando acao para {numero_processo}")
            return False, None

        # Fluxo obrigatorio: despacho (ato_vpp) + funcao citacao (GIGS).
        if _usa_padrao_novo(processo_info, numero_processo):
            _registrar_citacao_triagem(driver, citacao_c, "TRIAGEM/C", id_processo=processo_info.get('id_processo'))
            try:
                from atos.wrappers_ato import ato_vpp
                print(f"[TRIAGEM/C] Executando ato_vpp (seg/ter/sex) para {numero_processo}")
                resultado_ato = ato_vpp(driver, debug=True)
                _print_saida_funcao(f"ato_vpp[{numero_processo}]", resultado_ato)
                ok = bool(resultado_ato)
                return ok, "Direto (seg/ter/sex) - despachado (ato_vpp)?" if ok else None
            except Exception as e:
                print(f"[TRIAGEM/C] ⚠ Erro ao executar ato_vpp: {e}")
                return False, None

        from atos.wrappers_pec import pec_ord, pec_sum, pec_ordc, pec_sumc
        from atos.wrappers_mov import mov_aud
        _PEC_MAP = {'pec_ord': pec_ord, 'pec_sum': pec_sum,
                    'pec_ordc': pec_ordc, 'pec_sumc': pec_sumc}

        ok = False
        for pec_nome in citacao_c['pec_wrappers']:
            pec_fn = _PEC_MAP.get(pec_nome)
            if pec_fn:
                print(f"[TRIAGEM/C] Executando {pec_nome} para {numero_processo}")
                try:
                    resultado_pec = pec_fn(driver, debug=True)
                    _print_saida_funcao(f"{pec_nome}[{numero_processo}]", resultado_pec)
                    ok = bool(resultado_pec) or ok
                except Exception as e:
                    print(f"[TRIAGEM/C] Erro em {pec_nome}: {e}")
            else:
                print(f"[TRIAGEM/C] PEC wrapper '{pec_nome}' nao encontrado no _PEC_MAP")

        if ok:
            print(f"[TRIAGEM/C] Executando mov_aud para {numero_processo}")
            resultado_mov = mov_aud(driver, debug=True)
            _print_saida_funcao(f"mov_aud[{numero_processo}]", resultado_mov)
            result = bool(resultado_mov)
            return result, "Direto - citado?" if result else None
        return False, None
    except Exception as e:
        print(f"[TRIAGEM/C] Erro na acao: {e}")
        traceback.print_exc()
        return False, None


def acao_bucket_d(
    driver: Any,
    numero_processo: str,
    processo_info: Dict,
) -> Tuple[bool, Optional[str]]:
    """Bucket D: processo HTE (habilitacao de credor)."""
    try:
        return True, None
    except Exception as e:
        print(f"[TRIAGEM/D] ❌ Erro na acao: {e}")
        traceback.print_exc()
        return False, None
