import importlib.util, json
from pathlib import Path
spec = importlib.util.spec_from_file_location("insp", Path(".agents/skills/refinar-peticao/scripts/inspecionar_peticao.py"))
insp = importlib.util.module_from_spec(spec); spec.loader.exec_module(insp)
client, _ = insp._obter_cliente()
for q in ["?status=M", "?status=marcada", ""]:
    r = client.sess.get(f"https://pje.trt2.jus.br/pje-comum-api/api/processos/id/8951388/audiencias{q}", timeout=20)
    print("Q", q, r.status_code)
    data = r.json()
    print([(a.get("id"), a.get("status"), a.get("dataInicio"), a.get("descricaoTipoAudiencia") or a.get("tipo")) for a in data] if isinstance(data, list) else str(data)[:500])
