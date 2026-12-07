"""Peticao/regras_execucao.py — Registry de regras + wrappers de atos (consolidado)."""

import re
import json
from pathlib import Path
from typing import Optional, Any, Callable

from core.rule_registry import RuleRegistry
from fluxos.prazo.p2b_core import normalizar_texto
from fluxos.peticao.core.extracao import criar_gigs


from fluxos.peticao.suporte_pet import get_module_logger

logger = get_module_logger(__name__)


try:
    from fluxos.peticao.helpers import checar_habilitacao, agravo_peticao, def_quesitos, contesta_calc
except ImportError:
    checar_habilitacao = agravo_peticao = def_quesitos = contesta_calc = None


try:
    from atos.judicial_fluxo import make_ato_wrapper
except ImportError:
    def make_ato_wrapper(**kwargs):
        def wrapper(driver):
            logger.warning("[ATO_WRAPPER] Funcao make_ato_wrapper nao disponivel. params=%s", kwargs)
            return False
        return wrapper


try:
    from atos.wrappers_ato import (
        ato_instc,
        ato_inste,
        ato_gen,
        ato_laudo,
        ato_esc,
        ato_escliq,
        ato_datalocal,
        ato_ceju,
        ato_respcalc,
        ato_contestar_calc,
        ato_revel,
        ato_concor,
        ato_prevjud,
        ato_naocoaf,
        ato_naosimba,
        ato_teim,
        ato_adesivo,
        ato_agpetidpj,
        ato_agpet,
        ato_agpinter,
        ato_assistente,
        ato_ccs,
        ato_censec,
        ato_serp,
        ato_conv,
        ato_cienc_pesq,
        ato_cienc_rte,
        ato_cienc_parte,
        ato_cienc_rda,
        ato_ro_rda,
        ato_ro_rte,
        ato_ro_rte_jg,
        ato_ro_ambas,
        ato_escl_nada,
        ato_dilacao,
        ato_dilacao_pgto,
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
        ato_idpj_defere,
        ato_acordo_descump,
        ato_indef_aud_virtual,
        ato_ratificar_acordo,
        ato_exti_acordo,
        ato_menos1ano,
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
    ato_contestar = ato_contestar_calc
except ImportError:
    ato_instc = ato_inste = ato_gen = ato_laudo = ato_esc = ato_escliq = None
    ato_datalocal = ato_ceju = ato_respcalc = ato_contestar_calc = ato_contestar = None
    ato_revel = ato_concor = ato_prevjud = ato_naocoaf = ato_naosimba = ato_teim = None
    ato_adesivo = ato_agpetidpj = ato_agpet = ato_agpinter = ato_assistente = None
    ato_ccs = ato_censec = ato_serp = ato_conv = None
    ato_cienc_pesq = ato_cienc_rte = ato_cienc_parte = ato_cienc_rda = None
    ato_ro_rda = ato_ro_rte = ato_ro_rte_jg = ato_ro_ambas = None
    ato_escl_nada = ato_dilacao = ato_dilacao_pgto = ato_sniper = None
    ato_escl_encerra = ato_penh_veic = ato_justif_aus = ato_exig_aud = None
    ato_aceita_calc = ato_emb_exec = ato_infojud = ato_cont_idpj = None
    ato_per_cont = ato_exclui_doc = ato_jucesp_idpj = ato_ag_oficio30 = None
    ato_prazo_meios = ato_penh_rosto = ato_desistencia = ato_aditamento = None
    ato_impug_nada = ato_cartao = ato_exames_perito = ato_idpj_defere = None
    ato_acordo_descump = ato_indef_aud_virtual = ato_ratificar_acordo = None
    ato_exti_acordo = ato_menos1ano = None
    ato_xp836 = ato_xptest = ato_xpperurg = ato_xpcrte = ato_xpcrda = None
    ato_xpredj = ato_xpcju = ato_xp2dc = ato_xpnprazo = ato_xp765 = None
    ato_xp112 = ato_xpdil = ato_xpcobf = ato_xpratac = ato_xpdocrda = None
    ato_xpmant = ato_xpsisin = ato_xp185 = ato_xpatr5 = ato_xptema75 = None
    ato_xpsusp = ato_xpargos = ato_xpacopad = ato_xpacopar = ato_xphte = None
    ato_xp434 = ato_xprosto = ato_xpserp = ato_xprena = None


ato_homacordo = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='homaco',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Homologacao de Acordo'
)

ato_uber = make_ato_wrapper(
    conclusao_tipo='Despacho',
    modelo_nome='uberoficio',
    prazo=5,
    marcar_pec=False,
    movimento=None,
    gigs=None,
    marcar_primeiro_destinatario=True,
    descricao='Oficio Uber'
)


def _w(fn):
    """Adapta ato (driver) -> (driver, item) esperado pelo orquestrador."""
    if fn is None:
        return None
    def _exec(driver, _):
        return fn(driver)
    _exec.__wrapped__ = fn
    return _exec


def _gigs(dias, resp, obs):
    """Factory: callable (driver, item) que chama criar_gigs(driver, dias, resp, obs)."""
    def _acao(driver, _):
        return criar_gigs(driver, dias, resp, obs)

    _acao.__name__ = 'criar_gigs'
    _acao._gigs_args = (dias, resp, obs)
    return _acao


class _Dados:
    """Wrapper sobre dadosatuais.json (gravado por extrair_dados_processo antes de cada acao)."""
    def __init__(self):
        self._d: dict = {}
        try:
            p = Path('dadosatuais.json')
            if p.exists():
                self._d = json.loads(p.read_text(encoding='utf-8'))
        except Exception:
            pass

    def fase(self) -> str:
        return normalizar_texto(self._d.get('labelFaseProcessual') or '')

    def reus(self) -> list:
        return self._d.get('reu') or []

    def terceiros(self) -> list:
        return self._d.get('terceiro') or []

    def autores(self) -> list:
        return self._d.get('autor') or []

    def um_reu_com_advogado(self) -> bool:
        reus = self.reus()
        return (
            len(reus) == 1
            and bool(reus[0].get('advogado', {}).get('nome', '').strip())
        )

    def sem_perito_terceiro(self) -> bool:
        return not any(
            'perito' in str(t.get('nome', '')).lower()
            for t in self.terceiros()
        )

    def sem_perito_rogerio(self) -> bool:
        def nome_partes() -> list[str]:
            nomes = []
            for pessoa in self.autores() + self.reus() + self.terceiros():
                nomes.append(str(pessoa.get('nome', '')).lower())
            return nomes
        return not any(
            'rogerio' in nome
            for nome in nome_partes()
        )


def _dados() -> _Dados:
    """Le dadosatuais.json e retorna wrapper com condicoes prontas."""
    return _Dados()


def _cond_impugnacao_liq(item) -> bool:
    tipo = normalizar_texto(item.tipo_peticao or '')
    if 'impugnacao' not in tipo or 'liquidacao' not in _nfase(item):
        return False
    d = _dados()
    return d.um_reu_com_advogado() and d.sem_perito_terceiro() and d.sem_perito_rogerio()


def _executar_acao(driver, item, acao) -> bool:
    if isinstance(acao, tuple):
        for f in acao:
            if f is None:
                return False
            if callable(f) and not f(driver, item):
                return False
        return True
    return acao(driver, item) if callable(acao) else False


def _detectar_acao_analise(texto: str, dados: _Dados):
    if not texto:
        return None
    texto = normalizar_texto(texto)
    fase = dados.fase() if dados else ''
    em_exec = 'execucao' in fase
    em_conh = 'conhecimento' in fase

    if any(x in texto for x in ['exames medicos', 'exames complementares', 'possa concluir o laudo']):
        return (_w(ato_exames_perito),) if ato_exames_perito else None

    if 'ccs' in texto and 'censec' in texto and 'infojud' in texto:
        return (_gigs("1", "", "xs cumprir"), _w(ato_conv)) if ato_conv else (_gigs("1", "", "xs cumprir"),)
    if 'censec' in texto and 'ccs' not in texto:
        return (_gigs("1", "", "xs censec"), _w(ato_censec)) if ato_censec else (_gigs("1", "", "xs censec"),)
    if 'ccs' in texto:
        return (_gigs("1", "", "xs ccs"), _w(ato_ccs)) if ato_ccs else (_gigs("1", "", "xs ccs"),)
    if 'sniper' in texto and not any(x in texto for x in ['ccs', 'censec', 'infojud']) and em_exec:
        return (_gigs("1", "", "xs sniper"), _w(ato_sniper)) if ato_sniper else (_gigs("1", "", "xs sniper"),)
    if 'infojud' in texto and not any(x in texto for x in ['ccs', 'censec']) and em_exec:
        return (_gigs("1", "", "xs infojud"), _w(ato_infojud)) if ato_infojud else (_gigs("1", "", "xs infojud"),)
    if any(x in texto for x in ['plataformas digitais', 'uber', 'ifood']):
        return (_w(ato_uber),) if ato_uber else None
    if 'crcjud' in texto or 'crc-jud' in texto or 'crc jud' in texto:
        return (_gigs("1", "", "xs serp"), _w(ato_serp)) if ato_serp else (_gigs("1", "", "xs serp"),)

    if any(x in texto for x in ['operadoras de cartao', 'maquininhas', 'cielo', 'pagseguro', 'stone', 'getnet', 'mercado pago']) and em_exec:
        return (_w(ato_cartao),) if ato_cartao else None
    if 'penhora no rosto dos autos' in texto and em_exec:
        return (_w(ato_penh_rosto),) if ato_penh_rosto else None
    if any(x in texto for x in ['descumprimento de acordo', 'descumprimento do acordo', 'inadimplemento do acordo']):
        if any(x in texto for x in ['atraso infimo', 'demora insignificante', 'atraso de 1 dia', 'atraso de 2 dias', 'atraso de 3 dias', 'atraso de 4 dias', 'atraso inferior a 5']):
            return (_w(ato_xpatr5),) if ato_xpatr5 else None
        return (_w(ato_acordo_descump),) if ato_acordo_descump else None
    if any(x in texto for x in ['dilacao de prazo', 'prorrogacao de prazo']):
        if em_exec and any(x in texto for x in ['pagamento', 'parcela']):
            return (_w(ato_dilacao_pgto),) if ato_dilacao_pgto else None
        if any(x in texto for x in ['dilacao curta', 'breve dilacao', '48 horas', '2 dias', 'dois dias', '3 dias', 'tres dias']):
            return (_w(ato_xpdil),) if ato_xpdil else None
        return (_w(ato_dilacao),) if ato_dilacao else None
    if any(x in texto for x in ['justificativa de ausencia', 'atestado medico', 'reconsideracao do arquivamento']) and em_conh:
        return (_w(ato_justif_aus),) if ato_justif_aus else None
    if any(x in texto for x in ['audiencia virtual', 'audiencia telepresencial', 'link da audiencia']) and em_conh:
        testemunha_fora_sp = (
            'testemunha' in texto
            and any(x in texto for x in ['fora de sp', 'fora de sao paulo', 'outro estado', 'outra comarca', 'carta precatoria'])
        )
        if testemunha_fora_sp:
            return (_w(ato_xptest),) if ato_xptest else None
        return (_w(ato_indef_aud_virtual),) if ato_indef_aud_virtual else None
    if 'impugnacao ao laudo' in texto and em_conh and not any(x in texto for x in ['quesitos complementares', 'esclarecimentos']):
        return (_w(ato_impug_nada),) if ato_impug_nada else None
    if ('idpj' in texto or 'desconsideracao da personalidade' in texto) and em_exec:
        if (any(x in texto for x in ['contestacao', 'impugnacao']) and 'suscitad' in texto) or 'contestacao ao idpj' in texto or 'contestacao do idpj' in texto:
            return (_w(ato_cont_idpj),) if ato_cont_idpj else None
        if not any(x in texto for x in ['jucesp', 'contrato social', 'ficha cadastral']):
            return (_w(ato_jucesp_idpj),) if ato_jucesp_idpj else None

    if 'discordancia aos esclarecimentos' in texto:
        return 'flag_apagar'
    if 'assistente tecnico' in texto:
        return (_w(ato_assistente),) if ato_assistente else None
    if 'comprovante de pagamento' in texto and em_exec:
        return (_gigs("-1", "", "Bruna Liberacao"),)

    # --- Novos modelos xp* (triagem complementar, preservando precedencia acima) ---
    em_liq = 'liquidacao' in fase
    if any(x in texto for x in ['juizo universal', 'habilitacao de credito', 'habilitacao do credito', 'certidao para habilitacao']):
        return (_w(ato_xpcju),) if ato_xpcju else None
    if any(x in texto for x in ['renuncia de mandato', 'renuncia ao mandato', 'renuncia aos poderes']) or (
        'renuncia' in texto and any(x in texto for x in ['art. 112', 'art 112', '112 do cpc'])
    ):
        return (_w(ato_xp112),) if ato_xp112 else None
    if any(x in texto for x in ['adiamento de audiencia', 'adiamento da audiencia', 'redesignacao de audiencia', 'redesignacao da audiencia', 'adiar a audiencia']) and em_conh:
        return (_w(ato_xp765),) if ato_xp765 else None
    if any(x in texto for x in ['autos principais', 'processo principal']) and any(x in texto for x in ['suspens', 'sobrest', 'aguardar retorno']) and em_exec:
        return (_w(ato_xpsusp),) if ato_xpsusp else None
    if any(x in texto for x in ['homologacao de transacao extrajudicial', 'transacao extrajudicial', 'acordo extrajudicial']):
        return (_w(ato_xphte),) if ato_xphte else None
    if any(x in texto for x in ['acordo parcial', 'homologacao parcial do acordo', 'homologacao de acordo parcial']) and em_exec:
        return (_w(ato_xpacopar),) if ato_xpacopar else None
    if any(x in texto for x in ['homologacao de acordo', 'homologacao do acordo', 'minuta de acordo']) and not any(
        x in texto for x in ['parcial', 'extrajudicial', 'descumprimento', 'inadimplemento']
    ):
        return (_w(ato_xpacopad),) if ato_xpacopad else None
    if any(x in texto for x in ['art. 434', 'art 434', 'documento tardio', 'documentos tardios', 'juntada tardia', 'preclusao documental']) and em_conh:
        return (_w(ato_xp434),) if ato_xp434 else None
    if any(x in texto for x in ['documento novo', 'documentos novos', 'juntada de documento novo']) and em_conh:
        return (_w(ato_xpdocrda),) if ato_xpdocrda else None
    if any(x in texto for x in ['cumprimento de obrigacao de fazer', 'cumprimento da obrigacao de fazer', 'obrigacao de fazer cumprida']) and (em_liq or em_exec):
        return (_w(ato_xpcobf),) if ato_xpcobf else None
    if any(x in texto for x in ['urgencia perito', 'perito em atraso', 'laudo em atraso', 'intimacao urgente do perito', 'cobranca de laudo']):
        return (_w(ato_xpperurg),) if ato_xpperurg else None
    if any(x in texto for x in ['atraso infimo', 'demora insignificante']) or (
        'multa' in texto and 'parcela' in texto and any(x in texto for x in ['paga com atraso', 'quitada com atraso', 'atraso inferior a 5'])
    ):
        return (_w(ato_xpatr5),) if ato_xpatr5 else None
    if any(x in texto for x in ['resolucao 185', 'resolucao csjt 185', 'habilitacao individual', 'solicitar habilitacao']) and em_conh:
        return (_w(ato_xp185),) if ato_xp185 else None
    if ('tema 75' in texto or ('penhora' in texto and any(x in texto for x in ['beneficio previdenciario', 'salario minimo', 'aposentadoria']))) and em_exec:
        return (_w(ato_xptema75),) if ato_xptema75 else None
    if any(x in texto for x in ['indicios de atividade', 'indicios materiais minimos', 'empresa em atividade']) and em_exec:
        return (_w(ato_xpsisin),) if ato_xpsisin else None
    if any(x in texto for x in ['planilha detalhada de calculos', 'ausencia de planilha', 'sem planilha de calculos']) and em_liq:
        return (_w(ato_xp2dc),) if ato_xp2dc else None
    if 'sisbajud' in texto and 'argos' in texto and em_exec:
        return (_w(ato_xpargos),) if ato_xpargos else None
    if any(x in texto for x in ['resultado serpjud', 'retorno serpjud', 'pesquisa serpjud', 'serpjud-pnb']) and em_exec:
        return (_w(ato_xpserp),) if ato_xpserp else None
    if any(x in texto for x in ['resultado renajud', 'retorno renajud', 'pesquisa renajud']) and em_exec:
        return (_w(ato_xprena),) if ato_xprena else None
    if any(x in texto for x in ['art. 836', 'art 836', 'questao ja decidida', 'materia ja decidida']):
        return (_w(ato_xp836),) if ato_xp836 else None
    return None


def _nfase(item) -> str:
    return normalizar_texto(item.fase or '')


def _polo(item) -> str:
    raw = getattr(item, 'polo', '') or getattr(item, 'tipo_polo', '') or ''
    return normalizar_texto(str(raw))


def _regras(item, driver=None):
    """Tabela unica: (bucket, condicao, acoes)."""
    tipo   = normalizar_texto(item.tipo_peticao or '')
    desc   = normalizar_texto(item.descricao or '')
    tarefa = normalizar_texto(item.tarefa or '')
    f      = _nfase(item)
    polo   = _polo(item)
    perito = getattr(item, 'eh_perito', False)

    pet_apagar = _gigs(-1, "", "pet - apagar")

    return [
        ('apagar',   'parecer do assistente' in desc,                                                      (pet_apagar,)),
        ('apagar',   'razoes finais' in tipo or 'carta convite' in tipo,                                    (pet_apagar,)),
        ('apagar',   'conhecimento' in f and 'manifestacao' in tipo and any(x in desc for x in ['replica', 'razoes finais', 'preposicao', 'substabelecimento']), (pet_apagar,)),
        ('apagar',   'replica' in tipo and 'conhecimento' in f,                                             (pet_apagar,)),
        ('apagar',   'aguardando cumprimento de acordo' in tarefa,                                          (pet_apagar,)),
        ('apagar',   'manifestacao' in tipo and any(x in desc for x in ['carta de preposicao', 'substabelecimento']), (pet_apagar,)),
        ('apagar',   'substabelecimento com reserva' in tipo,                                               (pet_apagar,)),
        ('apagar',   'triagem inicial' in f,                                                                (pet_apagar,)),
        ('apagar',   'contestacao' in tipo and 'conhecimento' in f,                                        (pet_apagar,)),
        ('apagar',   'contestacao' in desc and 'conhecimento' in f,                                        (pet_apagar,)),
        ('pericias', perito and 'esclarecimentos' in tipo and 'liquidacao' in f and ato_escliq,  (_w(ato_escliq),)),
        ('pericias', perito and 'esclarecimentos' in tipo and ato_esc,                         (_w(ato_esc),)),
        ('pericias', perito and 'apresentacao de laudo pericial' in tipo and ato_laudo,          (_w(ato_laudo),)),
        ('pericias', perito and 'indicacao de data' in tipo and ato_datalocal,                  (_gigs("-1", "", "xs aud"), _w(ato_datalocal))),
        ('pericias', perito and any(x in desc for x in ['exames', 'prontuario', 'solicitacao']) and ato_exames_perito, (_w(ato_exames_perito),)),
        ('analise',  perito and 'manifestacao' in tipo,                                           None),
        ('pericias', perito and ato_laudo,                                                        (_w(ato_laudo),)),
        ('recurso',  'agravo de instrumento' in tipo and ('liquidacao' in f or 'execucao' in f) and ato_inste, (_w(ato_inste),)),
        ('recurso',  'agravo de instrumento' in tipo and ato_instc,                                             (_w(ato_instc),)),
        ('recurso',  'agravo de peticao' in tipo and agravo_peticao,                         (lambda driver, item: checar_habilitacao(item, driver) if 'habilitacao' in tipo and callable(checar_habilitacao) else agravo_peticao(item, driver),)),
        ('recurso',  'embargos a execucao' in tipo and 'execucao' in f and ato_emb_exec,                        (_w(ato_emb_exec),)),
        ('recurso',  'recurso ordinario' in tipo and 'conhecimento' in f and polo == 'ativo' and ato_ro_rte,    (_w(ato_ro_rte),)),
        ('recurso',  'recurso ordinario' in tipo and 'conhecimento' in f and polo == 'passivo' and ato_ro_rda,  (_w(ato_ro_rda),)),
        ('diretos',  'habilitacao' in tipo and callable(checar_habilitacao),        (lambda driver, item: checar_habilitacao(item, driver),)),
        ('diretos',  'ratificacao do acordo' in desc and ato_homacordo, (_w(ato_homacordo),)),
        ('diretos',  'desistencia' in tipo and 'conhecimento' in f and ato_desistencia, (_w(ato_desistencia),)),
        ('diretos',  ('emenda' in tipo or 'aditamento' in tipo) and 'conhecimento' in f and ato_aditamento, (_w(ato_aditamento),)),
        ('diretos',  tipo == 'acordo' and 'ratificacao do acordo' not in desc and ato_ratificar_acordo, (_w(ato_ratificar_acordo),)),
        ('diretos',  'conhecimento' in f and ('quesitos' in tipo or 'quesitos' in desc) and callable(def_quesitos), (lambda driver, item: def_quesitos(item, driver),)),
        ('diretos',  'coaf' in desc and ato_naocoaf,                                               (_w(ato_naocoaf),)),
        ('diretos',  'simba' in desc and ato_naosimba,                                              (_w(ato_naosimba),)),
        ('diretos',  ('teimosinha' in desc or 'sisbajud' in desc) and ato_teim,                    (_gigs("1", "", "xs teimosinha"), _w(ato_teim))),
        ('diretos',  'recurso adesivo' in tipo and ato_adesivo,                                   (_w(ato_adesivo),)),
        ('diretos',  'apresentacao de calculos' in tipo and polo == 'passivo' and ('liquidacao' in f or 'execucao' in f) and ato_concor, (_w(ato_concor),)),
        ('diretos',  'calculos' in tipo and (contesta_calc or ato_respcalc),                                           (lambda driver, item: contesta_calc(item, driver),) if contesta_calc else (_w(ato_respcalc),) if ato_respcalc else None),
        ('diretos',  ('contestacao' in tipo or 'impugnacao' in tipo) and polo == 'passivo' and 'execucao' in f and 'idpj' in desc and ato_cont_idpj, (_w(ato_cont_idpj),)),
        ('diretos',  'assistente' in tipo,                                         (_gigs("1", "", "xs aud"), _w(ato_assistente)) if ato_assistente else (_gigs("1", "", "xs aud"),)),
        ('diretos',  _cond_impugnacao_liq(item) and ato_concor,                                 (_w(ato_concor),)),
        ('diretos',  'caged' in desc,                                              (_gigs("-1", "", "xs pec"), _w(ato_prevjud)) if ato_prevjud else (_gigs("-1", "", "xs pec"),)),
        ('diretos',  'concordancia' in desc and 'liquidacao' in f,               (_gigs("1", "Silas", "Homologacao"),)),
        ('diretos',  bool(re.search(r'comprovante|deposito|pagamento|guia', desc)), (_gigs("-1", "", "Bruna Liberacao"),)),
        ('diretos',  any(x in desc for x in ['certidao de credito', 'juizo universal', 'habilitacao de credito', 'habilitacao do credito']) and ato_xpcju, (_w(ato_xpcju),)),
        ('diretos',  ('renuncia' in tipo or 'renuncia de mandato' in desc or 'renuncia ao mandato' in desc) and ato_xp112, (_w(ato_xp112),)),
        ('diretos',  any(x in desc for x in ['adiamento de audiencia', 'adiamento da audiencia', 'redesignacao de audiencia', 'redesignacao da audiencia']) and 'conhecimento' in f and ato_xp765, (_w(ato_xp765),)),
        ('diretos',  (any(x in desc for x in ['transacao extrajudicial', 'acordo extrajudicial']) or 'transacao extrajudicial' in tipo) and ato_xphte, (_w(ato_xphte),)),
        ('diretos',  'acordo parcial' in desc and 'execucao' in f and ato_xpacopar, (_w(ato_xpacopar),)),
        ('diretos',  'obrigacao de fazer' in desc and ('liquidacao' in f or 'execucao' in f) and ato_xpcobf, (_w(ato_xpcobf),)),
        ('diretos',  'documento novo' in desc and 'conhecimento' in f and polo == 'ativo' and ato_xpdocrda, (_w(ato_xpdocrda),)),
        ('diretos',  'autos principais' in desc and ('suspens' in desc or 'sobrest' in desc) and 'execucao' in f and ato_xpsusp, (_w(ato_xpsusp),)),
        ('diretos',  'dilacao' in desc and any(x in desc for x in ['curta', '2 dias', '3 dias', '48 horas']) and ato_xpdil, (_w(ato_xpdil),)),
        ('analise',  True,                                                        None),
    ]


peticao_registry = RuleRegistry(
    "peticao",
    ['apagar', 'pericias', 'recurso', 'diretos', 'analise'],
)

peticao_registry.register(r'parecer do assistente', 'apagar', None)
peticao_registry.register(r'(?:razoes finais|carta convite)', 'apagar', None)
peticao_registry.register(r'aguardando cumprimento de acordo', 'apagar', None)
peticao_registry.register(r'triagem inicial', 'apagar', None)
peticao_registry.register(r'contestacao', 'apagar', None)
peticao_registry.register(r'esclarecimentos', 'pericias', None)
peticao_registry.register(r'apresentacao de laudo pericial', 'pericias', None)
peticao_registry.register(r'indicacao de data', 'pericias', None)
peticao_registry.register(r'(?:exames|prontuario|solicitacao)', 'pericias', None)
peticao_registry.register(r'agravo de instrumento', 'recurso', None)
peticao_registry.register(r'agravo de peticao', 'recurso', None)
peticao_registry.register(r'embargos a execucao', 'recurso', None)
peticao_registry.register(r'recurso ordinario', 'recurso', None)
peticao_registry.register(r'habilitacao', 'diretos', None)
peticao_registry.register(r'ratificacao do acordo', 'diretos', None)
peticao_registry.register(r'desistencia', 'diretos', None)
peticao_registry.register(r'(?:emenda|aditamento)', 'diretos', None)
peticao_registry.register(r'^acordo$', 'diretos', None)
peticao_registry.register(r'coaf', 'diretos', None)
peticao_registry.register(r'simba', 'diretos', None)
peticao_registry.register(r'(?:teimosinha|sisbajud)', 'diretos', None)
peticao_registry.register(r'recurso adesivo', 'diretos', None)
peticao_registry.register(r'apresentacao de calculos', 'diretos', None)
peticao_registry.register(r'idpj', 'diretos', None)
peticao_registry.register(r'assistente', 'diretos', None)
peticao_registry.register(r'caged', 'diretos', None)
peticao_registry.register(r'concordancia', 'diretos', None)
peticao_registry.register(r'comprovante|deposito|pagamento|guia', 'diretos', None)
peticao_registry.register(r'(?:certidao de credito|juizo universal|habilitacao de credito)', 'diretos', None)
peticao_registry.register(r'renuncia(?: de mandato| ao mandato)?', 'diretos', None)
peticao_registry.register(r'(?:adiamento|redesignacao) (?:de|da) audiencia', 'diretos', None)
peticao_registry.register(r'(?:transacao|acordo) extrajudicial', 'diretos', None)
peticao_registry.register(r'acordo parcial', 'diretos', None)
peticao_registry.register(r'obrigacao de fazer', 'diretos', None)
peticao_registry.register(r'documento novo', 'diretos', None)
peticao_registry.register(r'autos principais', 'diretos', None)
peticao_registry.register(r'dilacao', 'diretos', None)


def classificar(item) -> str:
    """Bucket pelo primeiro match em _regras (sem driver — pura API)."""
    for bucket, cond, _ in _regras(item):
        if cond:
            return bucket
    return 'analise'


def resolver_acao(item, driver=None):
    """Acao pelo primeiro match em _regras."""
    for _, cond, acao in _regras(item, driver):
        if cond:
            return acao
    return None


def _nome_acao(acao) -> str:
    """Nome legivel de uma acao (tupla, callable ou None)."""
    if acao is None:
        return 'nenhuma acao'
    if isinstance(acao, tuple):
        partes = [_nome_acao(a) for a in acao]
        return ' + '.join(p for p in partes if p)
    args_gigs = getattr(acao, '_gigs_args', None)
    if args_gigs:
        dias, resp, obs = args_gigs
        return (
            f"criar_gigs(dias={dias if dias else '-'}, "
            f"responsavel={resp if resp else '-'}, "
            f"observacao={obs if obs else '-'})"
        )
    nome = getattr(acao, '__name__', None)
    if nome and nome != '<lambda>':
        return nome
    interno = getattr(acao, 'f', None) or getattr(acao, '__wrapped__', None)
    nome_interno = getattr(interno, '__name__', None)
    if nome_interno and nome_interno != '<lambda>':
        return nome_interno
    return 'acao (lambda)'


def explicar(item, driver=None) -> dict:
    """Explica a decisao das regras para um item, SEM executar nada."""
    regras = _regras(item, driver)
    for i, (bucket, cond, acao) in enumerate(regras, 1):
        if cond:
            indice = i
            total = len(regras)
            if bucket == 'analise' and acao is None:
                nome = 'analise de texto (analise_pet)'
            elif bucket == 'apagar' and acao is None:
                nome = 'apagar (delete.js)'
            else:
                nome = _nome_acao(acao)
            return {
                'bucket': bucket,
                'indice_regra': indice,
                'total_regras': total,
                'acao': acao,
                'nome_acao': nome,
            }
    return {
        'bucket': 'analise',
        'indice_regra': None,
        'total_regras': len(regras),
        'acao': None,
        'nome_acao': 'nenhuma regra casou -> analise',
    }
