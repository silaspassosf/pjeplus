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
id_proc = "8951388"
partes = client.partes(id_proc) or {}
print("PARTES")
for polo in ("ATIVO", "PASSIVO", "TERCEIROS"):
    for p in partes.get(polo, []) or []:
        reps = p.get("representantes") or p.get("advogados") or []
        nomes = []
        for r in reps:
            if isinstance(r, dict):
                nomes.append(r.get("nome") or r.get("nomeAdvogado") or "")
        print(json.dumps({
            "polo": polo,
            "nome": p.get("nome") or p.get("nomeParte"),
            "tipo": p.get("tipo") or p.get("tipoPessoa"),
            "procuradoria": p.get("procuradoria"),
            "advs": nomes,
        }, ensure_ascii=False))

print("\nTIMELINE")
tl = client.timeline(id_proc, buscarDocumentos=True, buscarMovimentos=False) or []
for d in tl[:25]:
    print(json.dumps({k: d.get(k) for k in ("id", "tipo", "titulo", "data", "tipoPolo", "nomeUsuario", "descricao")}, ensure_ascii=False))

print("\nDESPACHO 504958668")
print(extrair_texto_documento_api(client, id_proc, "504958668") or "")

print("\nPERICIAS")
print(json.dumps(client.pericias(id_proc) or [], ensure_ascii=False, indent=2)[:4000])

print("\nAUDIENCIAS")
try:
    print(json.dumps(client.audiencias_processo(id_proc) or [], ensure_ascii=False, indent=2)[:3000])
except Exception as exc:
    print("ERRO", exc)
