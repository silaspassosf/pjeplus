# -*- coding: utf-8 -*-
"""Estruturas de dados compartilhadas do Buscador Automático de Padrões de Petições."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ModeloPJe:
    """Representa um modelo pronto da árvore de modelos do PJe."""

    id: int
    id_efetivo: int
    titulo: str
    caminho_pasta: str
    eh_link: bool = False
    eh_pasta_decisoria: bool = False
    conteudo_html: str = ""
    texto_limpo: str = ""
    texto_pos_vistos: str = ""
    tem_vistos: bool = False


@dataclass
class AtoJudicialEncontrado:
    """Despacho, decisão ou sentença encontrado via pesquisa textual do PJe."""

    id_processo: int
    id_documento: int
    numero_processo: str
    tipo_documento: str
    descricao_documento: str = ""
    data_juntada: str = ""
    orgao_julgador: str = ""
    assinante: str = ""
    criador: str = ""
    fase_processual: str = ""
    highlight: str = ""
    texto_completo: str = ""
    texto_pos_vistos: str = ""
    tem_vistos: bool = False


@dataclass
class MatchModelo:
    """Resultado do pareamento entre um ato judicial (pós-'Vistos') e a árvore de modelos."""

    corresponde: bool
    classificacao: str  # 'exato' | 'alto' | 'parcial' | 'sem_modelo'
    score_final: float
    score_sequencia: float = 0.0
    score_esqueleto: float = 0.0
    score_tokens: float = 0.0
    modelo_id: Optional[int] = None
    modelo_id_efetivo: Optional[int] = None
    modelo_titulo: str = ""
    modelo_pasta: str = ""
    modelo_tem_vistos: bool = False
    trecho_ato_pos_vistos: str = ""
    trecho_modelo_pos_vistos: str = ""
    candidatos_top: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class PeticaoAnterior:
    """Petição localizada imediatamente antes do ato judicial na timeline do processo."""

    encontrada: bool
    motivo_ausencia: str = ""
    id_documento: Optional[int] = None
    tipo: str = ""
    titulo: str = ""
    data: str = ""
    criador: str = ""
    papel_usuario: str = ""
    tipo_polo: str = ""
    eh_perito: bool = False
    vinculo: str = ""  # 'direto' | 'via_diligencia' | 'via_ato_intermediario' | ''
    distancia_timeline: int = 0
    documentos_pulados: List[str] = field(default_factory=list)
    atos_intermediarios: List[str] = field(default_factory=list)
    gatilhos_intermediarios: List[str] = field(default_factory=list)
    texto_bruto: str = ""
    texto_limpo: str = ""
    secao_requerimentos: str = ""


@dataclass
class NucleoTematico:
    """Núcleo temático extraído da petição anterior por regex + fuzzy matching."""

    nucleo_id: str
    rotulo: str
    score: float
    metodo: str  # 'regex' | 'fuzzy' | 'hibrido' | 'descoberto'
    origem_match: str = ""  # 'tipo_titulo' | 'requerimentos' | 'corpo' | 'combinado'
    termos_casados: List[str] = field(default_factory=list)
    regex_utilizada: str = ""
    trecho_evidencia: str = ""
    nucleos_secundarios: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class OcorrenciaAnalisada:
    """Registro consolidado de um ato analisado + match de modelo + petição anterior + núcleo."""

    ato: AtoJudicialEncontrado
    match_modelo: MatchModelo
    peticao: Optional[PeticaoAnterior] = None
    nucleo: Optional[NucleoTematico] = None
    erro: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PadraoPriorizado:
    """Cluster priorizado de repetição: Modelo X diante do Padrão Y da petição."""

    rank: int
    prioridade_score: float
    faixa_prioridade: str  # 'CRITICA' | 'ALTA' | 'MEDIA' | 'UNICA'
    modelo_id_efetivo: int
    modelo_titulo: str
    modelo_pasta: str
    nucleo_id: str
    nucleo_rotulo: str
    repeticoes: int
    processos_unicos: int
    score_medio_modelo: float
    score_medio_nucleo: float
    pureza_modelo: float  # % de vezes que este nucleo levou a este modelo
    tipos_peticao: Dict[str, int] = field(default_factory=dict)
    fases_processuais: Dict[str, int] = field(default_factory=dict)
    termos_frequentes: List[str] = field(default_factory=list)
    regex_fuzzy_sugerida: str = ""
    recall_regex_cluster: float = 0.0
    ja_coberto_em_peticao: bool = False
    regras_existentes_relacionadas: List[str] = field(default_factory=list)
    snippet_regra_python: str = ""
    snippet_regra_js: str = ""
    exemplos: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RelatorioPadroes:
    """Resultado completo de uma execução do Buscador Automático de Padrões."""

    gerado_em: str
    parametros: Dict[str, Any]
    estatisticas: Dict[str, Any]
    padroes_recorrentes: List[PadraoPriorizado] = field(default_factory=list)
    padroes_unicos: List[PadraoPriorizado] = field(default_factory=list)
    ranking_modelos_usados: List[Dict[str, Any]] = field(default_factory=list)
    clusters_sem_modelo: List[Dict[str, Any]] = field(default_factory=list)
    modelos_sem_peticao_anterior: List[Dict[str, Any]] = field(default_factory=list)
    atos_sem_modelo_correspondente: List[Dict[str, Any]] = field(default_factory=list)
    ocorrencias: List[OcorrenciaAnalisada] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "gerado_em": self.gerado_em,
            "parametros": self.parametros,
            "estatisticas": self.estatisticas,
            "padroes_recorrentes": [p.to_dict() for p in self.padroes_recorrentes],
            "padroes_unicos": [p.to_dict() for p in self.padroes_unicos],
            "ranking_modelos_usados": self.ranking_modelos_usados,
            "clusters_sem_modelo": self.clusters_sem_modelo,
            "modelos_sem_peticao_anterior": self.modelos_sem_peticao_anterior,
            "atos_sem_modelo_correspondente": self.atos_sem_modelo_correspondente,
            "ocorrencias": [o.to_dict() for o in self.ocorrencias],
        }
