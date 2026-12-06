"""Gera Script/pjeactions/modulos_bundle.js concatenando PJeActions + PJeTools + HCalc + Probe.

Uso:
    py tools/build_pjeactions_bundle.py
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_FILE = ROOT / "Script" / "pjeactions" / "modulos_bundle.js"

# Ordem exata de carregamento (idêntica aos @require originais)
SOURCES: list[str] = [
    # ── PJe Actions (núcleo)
    "Script/pjeactions/config_default.js",
    "Script/pjeactions/api_engine.js",
    "Script/pjeactions/ui_dock.js",
    "Script/pjeactions/pesquisa_f1.js",
    "Script/pjeactions/retificar_autuacao.js",
    "Script/pjeactions/robo_peticao_regras.js",
    "Script/pjeactions/robo_pje.js",
    "Script/pjeactions/triagem_rotina.js",
    "Script/pjeactions/dom_regras.js",
    "Script/pjeactions/dom_rotina.js",
    # ── PJe Tools Pro
    "Script/core/utils.js",
    "Script/core/state.js",
    "Script/core/extrair.js",
    "Script/modules/lista/lista.check.js",
    "Script/modules/lista/lista.edital.js",
    "Script/modules/lista/lista.pgto.js",
    "Script/modules/atalhos/atalhos.js",
    "Script/modules/atalhos/atalhos.worker.js",
    "Script/modules/atalhos/trt.js",
    "Script/modules/atalhos/otp.js",
    "Script/ui/painel.js",
    "Script/modules/infojud/infojud.js",
    "Script/modules/sisbajud/core.js",
    "Script/modules/sisbajud/relatorios.js",
    "Script/modules/sisbajud/ordens.js",
    "Script/modules/sisbajud/detalhes.js",
    "Script/modules/sisbajud/minuta.js",
    "Script/modules/sisbajud/sisbajud.js",
    "Script/modules/sisbajud/sisbpje.js",
    "Script/modules/sisbajud/dados.js",
    "Script/modules/sisbajud/protocolos.js",
    "Script/modules/sisbajud/abrir_minutas.js",
    "Script/modules/sisbajud/extrair.js",
    "Script/modules/sisbajud/desbloquear.js",
    "Script/modules/sisbajud/series.js",
    "Script/modules/sisbajud/requisicao_dados.js",
    "Script/modules/gigs/atividades.js",
    "Script/alvara/utils.js",
    "Script/alvara/extracao.js",
    "Script/alvara/dados_processo.js",
    "Script/alvara/estado.js",
    "Script/alvara/estilos.js",
    "Script/alvara/overlay.js",
    "Script/alvara/siscon_consulta.js",
    "Script/alvara/extracao_siscondj.js",
    "Script/alvara/dock_siscondj.js",
    "Script/alvara/preenchimento_siscondj.js",
    "Script/alvara/preenchimento_sif.js",
    "Script/alvara/minuta.js",
    "Script/alvara/saldo_extracao.js",
    "Script/alvara/entry.js",
    "Script/modules/carta/carta.js",
    "Script/modules/simba/simba.js",
    "Script/modules/debito/registrar_debito.js",
    "Script/modules/argos/argos_poupa.js",
    "Script/modules/argos/argos.js",
    "Script/modules/Aud/Aud.data.js",
    "Script/modules/Aud/Aud.core.js",
    "Script/modules/Aud/marcar.js",
    "Script/modules/Aud/Aud.detalhe.js",
    "Script/modules/pdf/pdf.compress.js",
    # ── HCalc (Homologação de Cálculos)
    "Script/calc/BASE/hcalc-core.js",
    "Script/calc/BASE/hcalc-pdf.js",
    "Script/calc/BASE/hcalc-prep.js",
    "Script/calc/BASE/hcalc-overlay-draft.js",
    "Script/calc/BASE/hcalc-overlay-depositos.js",
    "Script/calc/BASE/hcalc-overlay-responsabilidades.js",
    "Script/calc/BASE/hcalc-overlay-partes.js",
    "Script/calc/BASE/hcalc-overlay-decisao.js",
    "Script/calc/BASE/hcalc-overlay.js",
    # ── PJe Probe
    "tools/pje_probe.user.js",
]

USERSCRIPT_HEADER_RE = re.compile(
    r"//\s*==UserScript==.*?//\s*==/UserScript==\s*",
    re.DOTALL,
)


def main() -> int:
    partes: list[str] = [
        "// ARQUIVO GERADO AUTOMATICAMENTE por tools/build_pjeactions_bundle.py\n"
        "// Nao edite este arquivo diretamente; edite os modulos fonte e rode o build.\n"
        f"// Total de modulos: {len(SOURCES)}\n"
    ]

    for rel in SOURCES:
        path = ROOT / rel
        if not path.is_file():
            print(f"[ERRO] Arquivo nao encontrado: {rel}", file=sys.stderr)
            return 1
        conteudo = path.read_text(encoding="utf-8-sig")
        conteudo = USERSCRIPT_HEADER_RE.sub("", conteudo)
        conteudo = conteudo.replace("\r\n", "\n").strip()
        partes.append(f"\n// ═══ [{rel}] ═══\n{conteudo}\n;\n")

    OUT_FILE.write_text("".join(partes), encoding="utf-8")
    size_kb = OUT_FILE.stat().st_size / 1024
    print(f"[OK] Bundle gerado: {OUT_FILE.relative_to(ROOT)} ({len(SOURCES)} modulos, {size_kb:.1f} KB)")

    res = subprocess.run(["node", "--check", str(OUT_FILE)], capture_output=True, text=True)
    if res.returncode != 0:
        print("[ERRO] node --check falhou no bundle:", file=sys.stderr)
        print(res.stderr, file=sys.stderr)
        return res.returncode
    print("[OK] node --check aprovado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
