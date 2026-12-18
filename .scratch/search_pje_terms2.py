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
print("MAIN size", len(main))
for term in ["recuperarTemplateMinutaCKEditor", "documentos/minuta/"]:
    print("\nTERM", term)
    pos = 0
    for _ in range(10):
        idx = main.find(term, pos)
        if idx < 0:
            break
        print("\nIDX", idx)
        print(main[max(0, idx - 800): idx + 1600])
        pos = idx + len(term)

# service definitions across chunks
runtime = client.sess.get(base + "runtime.a9c08e60c24b7cce.js", timeout=30).text or ""
start = runtime.find('f.u=e=>')
end = runtime.find('},f.miniCssF', start)
pairs = re.findall(r'(\d+|4e3):"([a-f0-9]+)"', runtime[start:end])
for cid, h in pairs:
    name = "common" if cid == "8592" else cid
    body = client.sess.get(base + f"{name}.{h}.js", timeout=40).text or ""
    for term in ["solicitarEsclarecimentos", "minuta/S/template", "documentos/minuta/S"]:
        idx = body.find(term)
        if idx >= 0:
            print("\nCHUNK", cid, "TERM", term, "IDX", idx, f"https://pje.trt2.jus.br/pjekz/{name}.{h}.js")
            print(body[max(0, idx - 1200): idx + 2200])
