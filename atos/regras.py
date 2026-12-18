"""
atos/regras.py — Registry unificado de regras/acoes para atos.

Registra todos os wrappers de atos judiciais, comunicacoes e movimentos
no padrao RuleRegistry (core/rule_registry).

Buckets:
    - ato_judicial:          wrappers de atos judiciais (wrappers_ato.py)
    - comunicacao_judicial:  wrappers de comunicacao (wrappers_pec.py)
    - movimentos:            movimentos processuais (movimentos.py)

Contrato:
    Action = Callable[[Any, dict], Optional[dict]]
    Cada action registrada aceita (driver, atv) conforme RuleRegistry.
    Para uso como catalogo de descoberta, os wrappers sao registrados
    com padrao de nome literal (re.escape) para match por nome.

Uso:
    from atos.regras import registry
    wrappers = registry.get_actions_for_bucket('ato_judicial')
    bucket, action = registry.match('nome_do_wrapper')
"""

import re
from core.rule_registry import RuleRegistry

BUCKET_ORDEM = ['ato_judicial', 'comunicacao_judicial', 'movimentos', 'juntada']

registry = RuleRegistry("atos", BUCKET_ORDEM)

# ────────────────────────────────────────────────────────────────
# ato_judicial: wrappers de atos judiciais (wrappers_ato.py)
# ────────────────────────────────────────────────────────────────

from .wrappers_ato import (
    ato_meios,
    ato_reitmeios,
    ato_ratif,
    ato_100,
    ato_unap,
    ato_crda,
    ato_crte,
    ato_bloq,
    ato_idpj,
    ato_termoE,
    ato_termoS,
    ato_pagto,
    ato_edital,
    ato_sobrestamento,
    ato_prov,
    ato_pgarantia,
    ato_180,
    ato_x90,
    ato_pesqliq_original,
    ato_pesqliq,
    ato_calc2,
    ato_meiosub,
    ato_presc,
    ato_fal,
    ato_parcela,
    ato_prev,
    ato_instc,
    ato_laudo,
    ato_esc,
    ato_escliq,
    ato_datalocal,
    ato_gen,
    ato_naocoaf,
    ato_naosimba,
    ato_teim,
    ato_inste,
    ato_agpetidpj,
    ato_agpet,
    ato_adesivo,
    ato_agpinter,
    ato_ceju,
    ato_respcalc,
    ato_revel,
    ato_assistente,
    ato_concor,
    ato_ccs,
    ato_censec,
    ato_serp,
    ato_conv,
    ato_prevjud,
    ato_ed,
    ato_regadv,
    ato_cienc_pesq,
    ato_cienc_rte,
    ato_cienc_parte,
    ato_cienc_rda,
    ato_ro_rda,
    ato_escl_nada,
    ato_dilacao,
    ato_sniper,
    ato_escl_encerra,
    ato_penh_veic,
    ato_justif_aus,
    ato_exig_aud,
    ato_aceita_calc,
    ato_emb_exec,
    ato_infojud,
    ato_cont_idpj,
    ato_per_cont,
    ato_exclui_doc,
    ato_jucesp_idpj,
    ato_ag_oficio30,
    ato_prazo_meios,
    ato_penh_rosto,
    ato_desistencia,
    ato_aditamento,
    ato_impug_nada,
    ato_cartao,
    ato_exames_perito,
    ato_ro_rte,
    ato_ro_rte_jg,
    ato_ro_ambas,
    ato_contestar_calc,
    ato_idpj_defere,
    ato_acordo_descump,
    ato_indef_aud_virtual,
    ato_ratificar_acordo,
    ato_exti_acordo,
    ato_menos1ano,
    ato_dilacao_pgto,
    ato_xp836,
    ato_xptest,
    ato_xpperurg,
    ato_xpcrte,
    ato_xpcrda,
    ato_xpredj,
    ato_xpcju,
    ato_xp2dc,
    ato_xpnprazo,
    ato_xp765,
    ato_xp112,
    ato_xpdil,
    ato_xpcobf,
    ato_xpratac,
    ato_xpdocrda,
    ato_xpmant,
    ato_xpsisin,
    ato_xp185,
    ato_xpatr5,
    ato_xptema75,
    ato_xpsusp,
    ato_xpargos,
    ato_xpacopad,
    ato_xpacopar,
    ato_xphte,
    ato_xp434,
    ato_xprosto,
    ato_xpserp,
    ato_xprena,
)

_ATO_JUDICIAL_WRAPPERS = {
    'ato_meios': ato_meios,
    'ato_reitmeios': ato_reitmeios,
    'ato_ratif': ato_ratif,
    'ato_100': ato_100,
    'ato_unap': ato_unap,
    'ato_crda': ato_crda,
    'ato_crte': ato_crte,
    'ato_bloq': ato_bloq,
    'ato_idpj': ato_idpj,
    'ato_termoE': ato_termoE,
    'ato_termoS': ato_termoS,
    'ato_pagto': ato_pagto,
    'ato_edital': ato_edital,
    'ato_sobrestamento': ato_sobrestamento,
    'ato_prov': ato_prov,
    'ato_pgarantia': ato_pgarantia,
    'ato_180': ato_180,
    'ato_x90': ato_x90,
    'ato_pesqliq_original': ato_pesqliq_original,
    'ato_pesqliq': ato_pesqliq,
    'ato_calc2': ato_calc2,
    'ato_meiosub': ato_meiosub,
    'ato_presc': ato_presc,
    'ato_fal': ato_fal,
    'ato_parcela': ato_parcela,
    'ato_prev': ato_prev,
    'ato_instc': ato_instc,
    'ato_laudo': ato_laudo,
    'ato_esc': ato_esc,
    'ato_escliq': ato_escliq,
    'ato_datalocal': ato_datalocal,
    'ato_gen': ato_gen,
    'ato_naocoaf': ato_naocoaf,
    'ato_naosimba': ato_naosimba,
    'ato_teim': ato_teim,
    'ato_inste': ato_inste,
    'ato_agpetidpj': ato_agpetidpj,
    'ato_agpet': ato_agpet,
    'ato_adesivo': ato_adesivo,
    'ato_agpinter': ato_agpinter,
    'ato_ceju': ato_ceju,
    'ato_respcalc': ato_respcalc,
    'ato_revel': ato_revel,
    'ato_assistente': ato_assistente,
    'ato_concor': ato_concor,
    'ato_ccs': ato_ccs,
    'ato_censec': ato_censec,
    'ato_serp': ato_serp,
    'ato_conv': ato_conv,
    'ato_prevjud': ato_prevjud,
    'ato_ed': ato_ed,
    'ato_regadv': ato_regadv,
    'ato_cienc_pesq': ato_cienc_pesq,
    'ato_cienc_rte': ato_cienc_rte,
    'ato_cienc_parte': ato_cienc_parte,
    'ato_cienc_rda': ato_cienc_rda,
    'ato_ro_rda': ato_ro_rda,
    'ato_escl_nada': ato_escl_nada,
    'ato_dilacao': ato_dilacao,
    'ato_sniper': ato_sniper,
    'ato_escl_encerra': ato_escl_encerra,
    'ato_penh_veic': ato_penh_veic,
    'ato_justif_aus': ato_justif_aus,
    'ato_exig_aud': ato_exig_aud,
    'ato_aceita_calc': ato_aceita_calc,
    'ato_emb_exec': ato_emb_exec,
    'ato_infojud': ato_infojud,
    'ato_cont_idpj': ato_cont_idpj,
    'ato_per_cont': ato_per_cont,
    'ato_exclui_doc': ato_exclui_doc,
    'ato_jucesp_idpj': ato_jucesp_idpj,
    'ato_ag_oficio30': ato_ag_oficio30,
    'ato_prazo_meios': ato_prazo_meios,
    'ato_penh_rosto': ato_penh_rosto,
    'ato_desistencia': ato_desistencia,
    'ato_aditamento': ato_aditamento,
    'ato_impug_nada': ato_impug_nada,
    'ato_cartao': ato_cartao,
    'ato_exames_perito': ato_exames_perito,
    'ato_ro_rte': ato_ro_rte,
    'ato_ro_rte_jg': ato_ro_rte_jg,
    'ato_ro_ambas': ato_ro_ambas,
    'ato_contestar_calc': ato_contestar_calc,
    'ato_idpj_defere': ato_idpj_defere,
    'ato_acordo_descump': ato_acordo_descump,
    'ato_indef_aud_virtual': ato_indef_aud_virtual,
    'ato_ratificar_acordo': ato_ratificar_acordo,
    'ato_exti_acordo': ato_exti_acordo,
    'ato_menos1ano': ato_menos1ano,
    'ato_dilacao_pgto': ato_dilacao_pgto,
    'ato_xp836': ato_xp836,
    'ato_xptest': ato_xptest,
    'ato_xpperurg': ato_xpperurg,
    'ato_xpcrte': ato_xpcrte,
    'ato_xpcrda': ato_xpcrda,
    'ato_xpredj': ato_xpredj,
    'ato_xpcju': ato_xpcju,
    'ato_xp2dc': ato_xp2dc,
    'ato_xpnprazo': ato_xpnprazo,
    'ato_xp765': ato_xp765,
    'ato_xp112': ato_xp112,
    'ato_xpdil': ato_xpdil,
    'ato_xpcobf': ato_xpcobf,
    'ato_xpratac': ato_xpratac,
    'ato_xpdocrda': ato_xpdocrda,
    'ato_xpmant': ato_xpmant,
    'ato_xpsisin': ato_xpsisin,
    'ato_xp185': ato_xp185,
    'ato_xpatr5': ato_xpatr5,
    'ato_xptema75': ato_xptema75,
    'ato_xpsusp': ato_xpsusp,
    'ato_xpargos': ato_xpargos,
    'ato_xpacopad': ato_xpacopad,
    'ato_xpacopar': ato_xpacopar,
    'ato_xphte': ato_xphte,
    'ato_xp434': ato_xp434,
    'ato_xprosto': ato_xprosto,
    'ato_xpserp': ato_xpserp,
    'ato_xprena': ato_xprena,
}

for _name, _fn in _ATO_JUDICIAL_WRAPPERS.items():
    registry.register(re.escape(_name), 'ato_judicial', _fn)

# ────────────────────────────────────────────────────────────────
# comunicacao_judicial: wrappers de comunicacao (wrappers_pec.py)
# ────────────────────────────────────────────────────────────────

from .wrappers_pec import (
    pec_bloqueio,
    pec_decisao,
    pec_idpj,
    pec_editalidpj,
    pec_editaldec,
    pec_cpgeral,
    pec_excluiargos,
    pec_mddgeral,
    pec_mddaud,
    pec_editalaud,
    pec_sigilo,
    pec_ord,
    pec_sum,
    pec_ordc,
    pec_sumc,
    pec_arsum,
    pec_arord,
    pec_ordv,
    pec_sumv,
    pec_arsumv,
    pec_arordv,
    wrapper_pec_ord_com_domicilio,
    wrapper_pec_sum_com_domicilio,
)

_COMUNICACAO_WRAPPERS = {
    'pec_bloqueio': pec_bloqueio,
    'pec_decisao': pec_decisao,
    'pec_idpj': pec_idpj,
    'pec_editalidpj': pec_editalidpj,
    'pec_editaldec': pec_editaldec,
    'pec_cpgeral': pec_cpgeral,
    'pec_excluiargos': pec_excluiargos,
    'pec_mddgeral': pec_mddgeral,
    'pec_mddaud': pec_mddaud,
    'pec_editalaud': pec_editalaud,
    'pec_sigilo': pec_sigilo,
    'pec_ord': pec_ord,
    'pec_sum': pec_sum,
    'pec_ordc': pec_ordc,
    'pec_sumc': pec_sumc,
    'pec_arsum': pec_arsum,
    'pec_arord': pec_arord,
    'pec_ordv': pec_ordv,
    'pec_sumv': pec_sumv,
    'pec_arsumv': pec_arsumv,
    'pec_arordv': pec_arordv,
    'wrapper_pec_ord_com_domicilio': wrapper_pec_ord_com_domicilio,
    'wrapper_pec_sum_com_domicilio': wrapper_pec_sum_com_domicilio,
}

for _name, _fn in _COMUNICACAO_WRAPPERS.items():
    registry.register(re.escape(_name), 'comunicacao_judicial', _fn)

# ────────────────────────────────────────────────────────────────
# movimentos (movimentos.py)
# ────────────────────────────────────────────────────────────────

from .movimentos import (
    mov,
    mov_simples,
    mov_sob,
    mov_fimsob,
    def_chip,
    despacho_generico,
)

_MOVIMENTOS_WRAPPERS = {
    'mov': mov,
    'mov_simples': mov_simples,
    'mov_sob': mov_sob,
    'mov_fimsob': mov_fimsob,
    'def_chip': def_chip,
    'despacho_generico': despacho_generico,
}

for _name, _fn in _MOVIMENTOS_WRAPPERS.items():
    registry.register(re.escape(_name), 'movimentos', _fn)

# ────────────────────────────────────────────────────────────────
# juntada: wrappers de juntada/anexos (wrappers_anex.py)
# ────────────────────────────────────────────────────────────────

from .wrappers_anex import (
    anex_carta,
    anex_advdelete,
    anex_sisbconsulta,
    anex_bloqneg,
    anex_parcial,
    anex_retifidpj,
    anex_devcp,
    anex_poupa,
    poupa,
)

_JUNTADA_WRAPPERS = {
    'anex_carta': anex_carta,
    'anex_advdelete': anex_advdelete,
    'anex_sisbconsulta': anex_sisbconsulta,
    'anex_bloqneg': anex_bloqneg,
    'anex_parcial': anex_parcial,
    'anex_retifidpj': anex_retifidpj,
    'anex_devcp': anex_devcp,
    'anex_poupa': anex_poupa,
    'poupa': poupa,
}

for _name, _fn in _JUNTADA_WRAPPERS.items():
    registry.register(re.escape(_name), 'juntada', _fn)

# ────────────────────────────────────────────────────────────────
# Conveniencia: dicionarios nomeados de wrappers por bucket
# ────────────────────────────────────────────────────────────────

ATOS_JUDICIAIS = dict(_ATO_JUDICIAL_WRAPPERS)
COMUNICACOES = dict(_COMUNICACAO_WRAPPERS)
MOVIMENTOS = dict(_MOVIMENTOS_WRAPPERS)
JUNTADAS = dict(_JUNTADA_WRAPPERS)

__all__ = [
    'BUCKET_ORDEM',
    'registry',
    'ATOS_JUDICIAIS',
    'COMUNICACOES',
    'MOVIMENTOS',
    'JUNTADAS',
    *_ATO_JUDICIAL_WRAPPERS.keys(),
    *_COMUNICACAO_WRAPPERS.keys(),
    *_MOVIMENTOS_WRAPPERS.keys(),
    *_JUNTADA_WRAPPERS.keys(),
]

