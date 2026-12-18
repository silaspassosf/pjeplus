import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "insp", Path(".agents/skills/refinar-peticao/scripts/inspecionar_peticao.py")
)
insp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(insp)
client, _ = insp._obter_cliente()
base = "https://pje.trt2.jus.br/pjekz/"

for asset, terms in [
    ("5756.d0f7a02271d0bddc.js", ["solicitarEsclarecimentos(", "solicitarEsclarecimentos"]),
    ("main.02898584c68bdebc.js", ["recuperarTemplateMinutaCKEditor(", "recuperarTemplateMinutaCKEditor"]),
]:
    body = client.sess.get(base + asset, timeout=60).text or ""
    print("\nASSET", asset, len(body))
    for term in terms:
        idx = body.find(term)
        print("\nTERM", term, "IDX", idx)
        if idx >= 0:
            print(body[max(0, idx - 1300): idx + 2600])
