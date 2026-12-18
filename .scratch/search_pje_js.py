import importlib.util
import re
import time
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "insp", Path(".agents/skills/refinar-peticao/scripts/inspecionar_peticao.py")
)
insp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(insp)
client, _ = insp._obter_cliente()

base = "https://pje.trt2.jus.br/pjekz/"
assets = [
    "main.02898584c68bdebc.js",
    "scripts.2ea78ffb0ee05744.js",
]
terms = [
    "Solicitar Esclarecimentos",
    "Solicitar esclarecimentos",
    "minuta/S/template",
    "documentos/minuta/S",
    "prazoDias",
    "PARAMETRO_ID_TIPODOCUMENTO_SOLICITAR_ESCLARECIMENTOS",
]
for asset in assets:
    r = client.sess.get(base + asset, timeout=60)
    txt = r.text or ""
    print("\nASSET", asset, r.status_code, len(txt))
    for term in terms:
        idx = txt.find(term)
        print("TERM", term, "IDX", idx)
        if idx >= 0:
            print(txt[max(0, idx - 900): idx + 1600])
            print("---")
