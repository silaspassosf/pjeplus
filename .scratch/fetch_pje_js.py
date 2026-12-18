import importlib.util
import re
from pathlib import Path
from urllib.parse import urljoin

spec = importlib.util.spec_from_file_location(
    "insp", Path(".agents/skills/refinar-peticao/scripts/inspecionar_peticao.py")
)
insp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(insp)
client, _ = insp._obter_cliente()

base = "https://pje.trt2.jus.br"
page = client.sess.get(base + "/pjekz/processo/8951388/pericias", timeout=30)
print("page", page.status_code, len(page.text))
srcs = re.findall(r'<script[^>]+src="([^"]+)"', page.text)
print("scripts", len(srcs))
for s in srcs[:50]:
    print(s)
