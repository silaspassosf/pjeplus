import importlib.util, json
from pathlib import Path
spec = importlib.util.spec_from_file_location("insp", Path(".agents/skills/refinar-peticao/scripts/inspecionar_peticao.py"))
insp = importlib.util.module_from_spec(spec); spec.loader.exec_module(insp)
client, _ = insp._obter_cliente()
for id_doc in ("506572033", "506320493"):
    d = client.documento_por_id("8951388", id_doc, incluirAssinatura=True, incluirAnexos=True)
    print("\nDOC", id_doc)
    print(json.dumps(d, ensure_ascii=False, indent=2)[:5000])
