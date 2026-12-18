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
runtime = client.sess.get(base + "runtime.a9c08e60c24b7cce.js", timeout=30).text or ""
start = runtime.find('f.u=e=>')
end = runtime.find('},f.miniCssF', start)
pairs = re.findall(r'(\d+|4e3):"([a-f0-9]+)"', runtime[start:end])
for cid, h in pairs:
    name = "common" if cid == "8592" else cid
    body = client.sess.get(base + f"{name}.{h}.js", timeout=40).text or ""
    for term in ["recuperarTemplateMinutaCKEditor"]:
        pos = 0
        while True:
            idx = body.find(term, pos)
            if idx < 0:
                break
            ctx = body[max(0, idx - 700): idx + 1700]
            if "nomePerito" in ctx or "prazoEntrega" in ctx or "JSON.stringify" in ctx:
                print("\nCHUNK", cid, "IDX", idx, f"https://pje.trt2.jus.br/pjekz/{name}.{h}.js")
                print(ctx)
            pos = idx + len(term)
