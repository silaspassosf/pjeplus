import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "insp", Path(".agents/skills/refinar-peticao/scripts/inspecionar_peticao.py")
)
insp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(insp)
from fluxos.peticao.api.contexto_api import extrair_texto_documento_api

client, _ = insp._obter_cliente()
base = "https://pje.trt2.jus.br/pje-comum-api/api/processos/id/8951388"
for path in [
    "/documentos/minuta/S/parametros",
    "/documentos/minuta/S/metadados",
    "/pericias/1425234",
    "/documentos/id/507283117?incluirAssinatura=true&incluirAnexos=true&incluirMovimentos=false&incluirApreciacao=false",
]:
    r = client.sess.get(base + path, timeout=20)
    print("\nGET", path, "->", r.status_code)
    try:
        data = r.json()
        print(json.dumps(data, ensure_ascii=False, indent=2)[:8000])
    except Exception:
        print((r.text or "")[:2000])

for path in [
    "/pje-comum-api/api/parametros/PARAMETRO_ID_TIPODOCUMENTO_SOLICITAR_ESCLARECIMENTOS?opcional=false",
]:
    r = client.sess.get("https://pje.trt2.jus.br" + path, timeout=20)
    print("\nGET", path, "->", r.status_code, (r.text or "")[:1000])

print("\nCONTEUDO 507283117")
print((extrair_texto_documento_api(client, "8951388", "507283117") or "")[:12000])
