# -*- coding: utf-8 -*-
"""Ponto de entrada do PJePlus sobre Playwright nativo com medição."""
import os
import sys
from datetime import datetime
from typing import Optional

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = AQUI
PLAY = os.path.join(AQUI, "play")
MEDICOES = os.path.join(PLAY, "medicoes")
CODIGO_SAIR = 88  # pw.bat encerra o laço automático quando pw.py sai com este código
for caminho in (AQUI, PLAY):
    if caminho not in sys.path:
        sys.path.insert(0, caminho)


def _comparar(a, b):
    from pjeplay import medicao
    medicao.comparar(a, b)
    return 0


def _arg_valor(flag):
    argv = sys.argv
    if flag in argv:
        j = argv.index(flag)
        if j + 1 < len(argv):
            return argv[j + 1]
    return None


def _atalho_atualizacao_rapida():
    """Configura env vars para `--atualizacao-rapida <CNJ> [--calculo N] [--data dd/mm/aaaa]`."""
    cnj = _arg_valor("--atualizacao-rapida")
    if not cnj or cnj.startswith("--"):
        print("uso: py pw.py --atualizacao-rapida <CNJ> [--calculo N] [--data dd/mm/aaaa]")
        return 2
    os.environ["PJEPLUS_AR_PROCESSO"] = cnj
    for flag, env in (("--calculo", "PJEPLUS_AR_CALCULO"), ("--data", "PJEPLUS_AR_DATA")):
        val = _arg_valor(flag)
        if val:
            os.environ[env] = val
    os.environ["PJEPLUS_FLUXO"] = "K"
    os.environ.setdefault("PJEPLUS_DRIVER", "PC_HEADLESS")
    return 0


def _imprimir_fluxos() -> int:
    from fluxos.registry import listar_fluxos

    print("Fluxos disponiveis:")
    for f in listar_fluxos():
        print(f"  {f.chave}  {f.slug:<18} [{f.modo:<12}]  {f.nome}")
    return 0


def _parse_data_iso(valor: Optional[str]):
    if not valor:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(valor.strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Data invalida para --desde: {valor!r} (use YYYY-MM-DD ou dd/mm/aaaa)")


def _executar_api_only_direto(slug: str) -> int:
    from core.context import ExecutionContext
    from pje_api.session import obter_cliente_http_puro

    os.chdir(RAIZ)
    if slug == "conferir-esclarecimentos":
        import logging
        from fluxos.peticao.conferir_esclarecimentos import executar_conferir_esclarecimentos

        logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(message)s", datefmt="%H:%M:%S")
        dry_run = "--dry-run" in sys.argv
        desde = _parse_data_iso(_arg_valor("--desde"))
        client = None if dry_run else obter_cliente_http_puro(permitir_renovar_headless=True, validar=True)
        res = executar_conferir_esclarecimentos(client, desde=desde, dry_run=dry_run)
        print(
            f"[API-ONLY] conferir-esclarecimentos: status={res.get('status')} "
            f"logs={len(res.get('logs') or [])} total={res.get('total', 0)} "
            f"criados={res.get('criados', 0)} ja_existentes={res.get('ja_existentes', 0)} "
            f"erros={res.get('erros', 0)}"
        )
        return 0 if res.get("sucesso") else 1

    if slug == "conferir-habilitacao":
        import logging
        from fluxos.peticao.conferir_habilitacao import executar_conferir_habilitacao

        logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(message)s", datefmt="%H:%M:%S")
        dry_run = "--dry-run" in sys.argv
        desde = _parse_data_iso(_arg_valor("--desde"))
        client = None if "--sem-api" in sys.argv else None
        if not dry_run or "--com-api" in sys.argv:
            client = obter_cliente_http_puro(permitir_renovar_headless=True, validar=True)
        res = executar_conferir_habilitacao(client, desde=desde, dry_run=dry_run)
        print(
            f"[API-ONLY] conferir-habilitacao: status={res.get('status')} "
            f"logs={len(res.get('logs') or [])} total={res.get('total', 0)} "
            f"limpos={res.get('limpos', 0)} pendentes_sem_adv={res.get('pendentes_sem_adv', 0)} "
            f"nada_a_remover={res.get('nada_a_remover', 0)} erros={res.get('erros', 0)}"
        )
        return 0 if res.get("sucesso") else 1

    if slug == "limpar-gigs-peticao":
        import logging
        from fluxos.peticao.limpar_gigs_peticao import executar_limpar_gigs_peticao

        logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(message)s", datefmt="%H:%M:%S")
        dry_run = "--dry-run" in sys.argv
        client = obter_cliente_http_puro(permitir_renovar_headless=True, validar=True)
        res = executar_limpar_gigs_peticao(client, dry_run=dry_run)
        por_obs = res.get("por_observacao") or {}
        print(
            f"[API-ONLY] limpar-gigs-peticao: status={res.get('status')} dry_run={dry_run} "
            f"encontradas={res.get('encontradas', 0)} "
            f"(pet-apagar={por_obs.get('pet - apagar', 0)}, "
            f"analise-sem-filtro={por_obs.get('analise - sem filtro reconhecido', 0)}) "
            f"excluidas={res.get('excluidas', 0)} erros={res.get('erros', 0)}"
        )
        return 0 if res.get("sucesso") else 1

    client = obter_cliente_http_puro(permitir_renovar_headless=True, validar=True)
    ctx = ExecutionContext(api=client)
    if slug == "prazo":
        from fluxos.prazo import loop_prazo

        res = loop_prazo(ctx)
        print(f"[API-ONLY] prazo: sucesso={res.sucesso} status={res.status}")
        return 0 if res.sucesso else 1
    if slug == "peticao-dry":
        from fluxos.peticao.buscador_padroes import executar_busca_padroes

        res = executar_busca_padroes(client=client)
        print(f"[API-ONLY] peticao-dry: {res}")
        return 0
    return 2


def _configurar_subcomando_run() -> Optional[int]:
    """Trata `py pw.py run <fluxo> [--headless|--visible] [--api-only]`."""
    if len(sys.argv) < 2 or sys.argv[1] != "run":
        return None
    if len(sys.argv) < 3 or sys.argv[2].startswith("-"):
        print("uso: py pw.py run <fluxo|chave> [--headless|--visible] [--api-only]")
        return 2

    from fluxos.registry import resolver_fluxo

    alvo = sys.argv[2]
    fluxo_def = resolver_fluxo(alvo)
    if not fluxo_def:
        print(f"Fluxo desconhecido: {alvo!r}. Use `py pw.py --list-fluxos`.")
        return 2

    api_only = "--api-only" in sys.argv
    if fluxo_def.slug == "conferir-esclarecimentos" and (api_only or "--dry-run" in sys.argv or "--visible" not in sys.argv):
        return _executar_api_only_direto(fluxo_def.slug)
    if fluxo_def.slug == "limpar-gigs-peticao" and (api_only or "--dry-run" in sys.argv or "--visible" not in sys.argv):
        return _executar_api_only_direto(fluxo_def.slug)
    if fluxo_def.slug == "conferir-habilitacao":
        desde_arg = _arg_valor("--desde")
        if desde_arg:
            os.environ["PJEPLUS_CONF_DESDE"] = desde_arg
        if api_only or "--dry-run" in sys.argv:
            return _executar_api_only_direto(fluxo_def.slug)
    if api_only and fluxo_def.slug in ("prazo", "peticao-dry"):
        return _executar_api_only_direto(fluxo_def.slug)

    os.environ["PJEPLUS_FLUXO"] = fluxo_def.chave
    os.environ["PJEPLUS_DRIVER"] = "PC_VISIBLE" if "--visible" in sys.argv else "PC_HEADLESS"
    return -1


def main():
    if "--list-fluxos" in sys.argv:
        return _imprimir_fluxos()

    if "--comparar" in sys.argv:
        i = sys.argv.index("--comparar")
        return _comparar(sys.argv[i + 1], sys.argv[i + 2])

    if "--conferir-esclarecimentos" in sys.argv:
        return _executar_api_only_direto("conferir-esclarecimentos")

    if "--limpar-gigs-peticao" in sys.argv:
        return _executar_api_only_direto("limpar-gigs-peticao")

    if "--conferir-habilitacao" in sys.argv:
        desde_arg = _arg_valor("--desde")
        if desde_arg:
            os.environ["PJEPLUS_CONF_DESDE"] = desde_arg
        if "--dry-run" in sys.argv or "--api-only" in sys.argv:
            return _executar_api_only_direto("conferir-habilitacao")
        os.environ["PJEPLUS_FLUXO"] = "N"
        os.environ["PJEPLUS_DRIVER"] = "PC_VISIBLE" if "--visible" in sys.argv else "PC_HEADLESS"

    codigo_run = _configurar_subcomando_run()
    if codigo_run is not None and codigo_run >= 0:
        return codigo_run

    if "--atualizacao-rapida" in sys.argv:
        codigo = _atalho_atualizacao_rapida()
        if codigo:
            return codigo

    trace = "--trace" in sys.argv
    backend = "playwright"

    import pjeplay
    pjeplay.iniciar(raiz_projeto=RAIZ, nativo=True)

    # Purga após pjeplay.iniciar(): nenhum import de Fix/* pode preceder o bootstrap Playwright.
    try:
        from Fix.monitoramento_progresso_unificado import limpar_progresso_antigos
        resumo = limpar_progresso_antigos(dias=3)
        if resumo:
            det = ", ".join(f"{k}={v}" for k, v in sorted(resumo.items()))
            print(f"[progresso] purga: {sum(resumo.values())} entrada(s) removida(s) ({det})")
    except Exception as e:
        print(f"[progresso] aviso: purga falhou ({e})")

    os.chdir(RAIZ)

    from pjeplay import medicao
    import x

    os.makedirs(MEDICOES, exist_ok=True)
    rotulo = f"{backend}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"

    driver_visto = []
    if trace:
        import Fix.driver_factory as factory
        criar_original = factory.criar_driver_PC

        def criar_com_trace(*a, **kw):
            driver = criar_original(*a, **kw)
            if driver is not None:
                medicao.iniciar_trace(driver, rotulo)
                driver_visto.append(driver)
            return driver

        factory.criar_driver_PC = criar_com_trace

    monitor_sel = None
    if "--seletores" in sys.argv or "--monitor" in sys.argv:
        from pjeplay.monitor_seletores import MonitorSeletores
        monitor_sel = MonitorSeletores(raiz_projeto=RAIZ, verbose=True)
        monitor_sel.ativar()

    monitor_api = None
    probe_base = os.path.join(MEDICOES, f"probe-api-{rotulo}")
    probe_desligado = "--no-probe" in sys.argv or os.environ.get("PJEPLUS_PROBE") == "0"
    if not probe_desligado:
        import atexit
        from pjeplay.probe_api import MonitorAPI
        monitor_api = MonitorAPI(raiz_projeto=RAIZ, caminho_base=probe_base)
        monitor_api.ativar()
        atexit.register(lambda: monitor_api.salvar(probe_base))
        print(f"[probe-api] ativo (padrao; use --no-probe para desligar) — gravando em {probe_base}.md")

    cancelado = False
    try:
        with medicao.sessao(rotulo, backend=backend) as m:
            with m.etapa("execucao completa"):
                try:
                    cancelado = x.main() == "cancelado"
                except KeyboardInterrupt:
                    print("\ninterrompido - o relatorio parcial ainda vale")
    finally:
        if monitor_sel:
            monitor_sel.desativar()
        if monitor_api:
            monitor_api.desativar()
            monitor_api.imprimir_resumo()
            md_probe, json_probe = monitor_api.salvar(probe_base)
            print(f"probe api: {md_probe}")
            print(f"probe api json: {json_probe}")

    if trace and driver_visto:
        medicao.finalizar_trace(driver_visto[0], os.path.join(MEDICOES, f"{rotulo}.zip"))

    m.imprimir()
    destino = m.salvar(os.path.join(MEDICOES, f"{rotulo}.json"))
    print(f"\nrelatorio: {destino}")
    if monitor_sel:
        monitor_sel.imprimir_resumo()
        destino_sel = monitor_sel.salvar(os.path.join(MEDICOES, f"seletores-{rotulo}.json"))
        print(f"relatorio seletores: {destino_sel}")
    print(f"comparar:  py pw.py --comparar <baseline.json> {destino}")
    return CODIGO_SAIR if cancelado else 0


if __name__ == "__main__":
    sys.exit(main())
