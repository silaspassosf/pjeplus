import concurrent.futures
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
r = client.sess.get(base + "runtime.a9c08e60c24b7cce.js", timeout=30)
txt = r.text or ""
start = txt.find('f.u=e=>')
end = txt.find('},f.miniCssF', start)
segment = txt[start:end]
pairs = re.findall(r'(\d+|4e3):"([a-f0-9]+)"', segment)
print("chunks", len(pairs))
terms = [
    "Solicitar Esclarecimentos",
    "Solicitar esclarecimentos",
    "solicitarEsclarecimentos",
    "minuta/S/template",
    "documentos/minuta/S",
    "prazoDias",
    "Solicitar",
    "esclarecimentos",
]

def baixar(item):
    cid, h = item
    name = "common" if cid == "8592" else cid
    url = base + f"{name}.{h}.js"
    try:
        resp = client.sess.get(url, timeout=40)
        return cid, url, resp.status_code, resp.text or ""
    except Exception as exc:
        return cid, url, 0, f"ERRO {exc}"

achados = []
with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
    for cid, url, status, body in ex.map(baixar, pairs):
        hits = [t for t in terms if t in body]
        if hits:
            achados.append((cid, url, status, len(body), hits, body))
            print("HIT", cid, status, len(body), hits, url)

print("total hits", len(achados))
for cid, url, status, size, hits, body in achados:
    print("\n===== CHUNK", cid, "size", size, "hits", hits, url)
    for term in hits:
        idx = body.find(term)
        print("\n---", term, "idx", idx)
        print(body[max(0, idx - 1600): idx + 3500])
