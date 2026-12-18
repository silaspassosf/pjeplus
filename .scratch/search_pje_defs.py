import importlib.util
import re
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "insp", Path(".agents/skills/refinar-peticao/scripts/inspecionar_peticao.py")
)
insp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(insp)
client, _ = insp._obter_cliente()
base = "https://pje.trt2.jus.br/pjekz/"
main = client.sess.get(base + "main.02898584c68bdebc.js", timeout=60).text or ""
print("MAIN", len(main))
for term in ["solicitarEsclarecimentos", "recuperarTemplateMinutaCKEditor"]:
    print("\nTERM", term)
    for m in re.finditer(term + r"\(([^)]*)\)", main):
        print("SIG", m.group(0)[:300])
        print("CTX", main[max(0, m.start() - 500): m.start() + 1400])
        print("---")
