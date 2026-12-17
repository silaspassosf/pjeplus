"""Fix.variaveis — Cliente API REST canônico do PJe, paginação e resolvers."""
from typing import Any, Dict, List, Optional, Tuple, TypedDict, Union
import requests
import re
import html as _html
import unicodedata
from urllib.parse import unquote, urlparse
from Fix.log import logger


class GatewayError(TypedDict):
    type: str
    message: str
    method: str
    path: str
    status: Optional[int]


class GatewayResult(TypedDict):
    ok: bool
    status: Optional[int]
    data: Any
    error: Optional[GatewayError]


PJE_BASE_URL = "https://pje.trt2.jus.br"


def url_processo_detalhe(id_processo, rota: str = "detalhe") -> str:
    """Constrói URL canônica de acesso a um processo no PJe."""
    return f"{PJE_BASE_URL}/pjekz/processo/{id_processo}/{rota}"


class PjeApiClient:
    def __init__(self, session: requests.Session, trt_host: str, grau: int = 1):
        self.sess = session
        self.trt_host = trt_host
        self.grau = grau

    def _url(self, path: str) -> str:
        base = self.trt_host
        if not base.startswith('http'):
            base = 'https://' + base
        return f"{base}{path}"

    def timeline(self, id_processo: str, buscarDocumentos: bool = True, buscarMovimentos: bool = False) -> Optional[List[Dict[str, Any]]]:
        url = self._url(f"/pje-comum-api/api/processos/id/{id_processo}/timeline")
        params = {
            'somenteDocumentosAssinados': 'false',
            'buscarMovimentos': str(buscarMovimentos).lower(),
            'buscarDocumentos': str(buscarDocumentos).lower()
        }
        r = self.sess.get(url, params=params, timeout=(5, 15))
        if not r.ok:
            return None
        return r.json()

    def documento_por_id(self, id_processo: str, id_documento: str, incluirAssinatura: bool = False, incluirAnexos: bool = False) -> Optional[Dict[str, Any]]:
        url = self._url(f"/pje-comum-api/api/processos/id/{id_processo}/documentos/id/{id_documento}")
        params = {
            'incluirAssinatura': str(incluirAssinatura).lower(),
            'incluirAnexos': str(incluirAnexos).lower(),
            'incluirMovimentos': 'false',
            'incluirApreciacao': 'false'
        }
        r = self.sess.get(url, params=params, timeout=15)
        if not r.ok:
            return None
        return r.json()

    def execucao_gigs(self, id_processo: str) -> Optional[Dict[str, Any]]:
        url = self._url(f"/pje-gigs-api/api/execucao/{id_processo}")
        alt = self._url(f"/pje-gigs-api/api/processo/{id_processo}")
        r = self.sess.get(alt, timeout=15)
        if not r.ok:
            return None
        return r.json()

    def processo_por_id(self, id_processo: str) -> Optional[Dict[str, Any]]:
        url = self._url(f"/pje-comum-api/api/processos/id/{id_processo}")
        r = self.sess.get(url, timeout=15)
        if not r.ok:
            return None
        return r.json()

    def audiencias_processo(self, id_processo: str, status: Optional[str] = None) -> List[Dict[str, Any]]:
        """Audiências (pauta) do processo."""
        if not id_processo:
            return []
        try:
            params = {'status': status} if status else None
            r = self.sess.get(
                self._url(f"/pje-comum-api/api/processos/id/{id_processo}/audiencias"),
                params=params, timeout=15,
            )
            if not r.ok:
                return []
            dados = r.json()
        except Exception as e:
            logger.warning('[API] audiencias_processo %s: %s', id_processo, e)
            return []

        if isinstance(dados, list):
            return dados
        if isinstance(dados, dict):
            for chave in ('content', 'resultado'):
                valor = dados.get(chave)
                if isinstance(valor, list):
                    return valor
        return []

    def data_proxima_audiencia(self, id_processo: str) -> Optional[str]:
        """Data (ISO) da proxima audiencia do processo, pela API de audiencias."""
        for audi in self.audiencias_processo(id_processo):
            if not isinstance(audi, dict):
                continue
            valor = audi.get('dataInicio') or audi.get('dataHoraInicio')
            if valor:
                return str(valor)
        return None

    def partes(self, id_processo: str, com_inativas: bool = False) -> Optional[List[Dict[str, Any]]]:
        url = self._url(f"/pje-comum-api/api/processos/id/{id_processo}/partes")
        params = {'comInativas': 'true'} if com_inativas else None
        r = self.sess.get(url, params=params, timeout=15)
        if not r.ok:
            return None
        return r.json()

    def id_processo_por_numero(self, numero_processo: str) -> Optional[str]:
        """Resolve o ID interno do PJe a partir do número CNJ."""
        try:
            r = self.sess.get(
                self._url("/pje-comum-api/api/processos"),
                params={"numero": numero_processo},
                timeout=15,
            )
            if not r.ok:
                return None
            dados = r.json()

            if isinstance(dados, int):
                return str(dados)

            if isinstance(dados, list) and dados:
                primeiro = dados[0]
                id_resolvido = (
                    primeiro.get("id")
                    or primeiro.get("idProcesso")
                    or primeiro.get("identificador")
                )
                return str(id_resolvido) if id_resolvido else None

            return None
        except Exception:
            return None

    def calculos(self, id_processo: str) -> Optional[Dict[str, Any]]:
        url = self._url(f"/pje-comum-api/api/calculos/processo")
        params = {'idProcesso': id_processo, 'pagina': 1, 'tamanhoPagina': 10, 'ordenacaoCrescente': 'true'}
        r = self.sess.get(url, params=params, timeout=15)
        if not r.ok:
            return None
        return r.json()

    def pericias(self, id_processo: str) -> Optional[List[Dict[str, Any]]]:
        """Lista perícias do processo via GET /pje-comum-api/api/processos/id/{id}/pericias."""
        if not id_processo:
            return None
        url = self._url(f"/pje-comum-api/api/processos/id/{id_processo}/pericias")
        r = self.sess.get(url, timeout=15)
        if not r.ok:
            return None
        dados = r.json()
        if isinstance(dados, list):
            return dados
        if isinstance(dados, dict):
            for chave in ('resultado', 'content'):
                valor = dados.get(chave)
                if isinstance(valor, list):
                    return valor
        return []

    def finalizar_pericia(
        self,
        id_processo: str,
        id_pericia: Union[str, int],
        dados_contato_partes: Optional[List[Any]] = None,
        timeout: int = 15,
    ) -> GatewayResult:
        """Finaliza uma perícia via PATCH /pje-comum-api/api/processos/id/{id}/pericias/{idPericia}."""
        body = {
            "dadosContatoPartes": list(dados_contato_partes) if dados_contato_partes else [],
            "situacao": {"codigo": "F"},
        }
        return self.gateway_patch(
            f"/pje-comum-api/api/processos/id/{id_processo}/pericias/{id_pericia}",
            json_data=body,
            timeout=timeout,
        )

    def atividades_gigs(self, id_processo: str) -> Optional[List[Dict[str, Any]]]:
        """Obtém atividades GIGS do processo via API."""
        url = self._url(f"/pje-gigs-api/api/atividade/processo/{id_processo}")
        try:
            r = self.sess.get(url, timeout=15)
            if not r.ok:
                return None
            dados = r.json()
            if not isinstance(dados, list):
                return None
            return dados
        except Exception:
            return None

    def tipos_atividades_gigs_lote(
        self,
        ids_processos: List[Any],
        tamanho_lote: int = 80,
        timeout: int = 20,
    ) -> Optional[Dict[int, List[str]]]:
        """Consulta em lote quais processos possuem atividades GIGS abertas.

        Usa o mesmo endpoint da 2ª onda do Painel Global:
        `GET /pje-gigs-api/api/tiposatividades/poridsprocessos?idsProcessos=...`
        Retorna `{idProcesso: [descricoes...]}` (somente IDs com ao menos 1 atividade)
        ou `None` em caso de falha HTTP.
        """
        ids_limpos = [int(pid) for pid in ids_processos if pid is not None and str(pid).isdigit()]
        mapa: Dict[int, List[str]] = {}
        if not ids_limpos:
            return mapa

        url = self._url("/pje-gigs-api/api/tiposatividades/poridsprocessos")
        for i in range(0, len(ids_limpos), max(1, tamanho_lote)):
            lote = ids_limpos[i:i + max(1, tamanho_lote)]
            params = [("idsProcessos", str(pid)) for pid in lote]
            try:
                r = self.sess.get(url, params=params, timeout=timeout)
                if r.status_code == 401:
                    raise PermissionError("sessao_expirada_401")
                if not r.ok:
                    logger.warning(
                        "[API] tipos_atividades_gigs_lote HTTP %s (lote %d)",
                        r.status_code, i // max(1, tamanho_lote) + 1,
                    )
                    return None
                dados = r.json()
            except PermissionError:
                raise
            except Exception as exc:
                logger.warning("[API] tipos_atividades_gigs_lote erro: %s", exc)
                return None

            if not isinstance(dados, list):
                continue
            for item in dados:
                if not isinstance(item, dict):
                    continue
                pid = item.get("idProcesso")
                if pid is None:
                    continue
                try:
                    pid_int = int(pid)
                except (TypeError, ValueError):
                    continue
                desc = str(item.get("descricao") or item.get("id") or "")
                mapa.setdefault(pid_int, []).append(desc)
        return mapa

    def comentarios_gigs(self, id_processo: str, timeout: int = 15) -> Optional[List[Dict[str, Any]]]:
        """Obtém comentários GIGS do processo via API."""
        url = self._url(f"/pje-gigs-api/api/comentario/processo/{id_processo}")
        try:
            r = self.sess.get(url, timeout=timeout)
            if r.status_code == 401:
                raise PermissionError("sessao_expirada_401")
            if not r.ok:
                return None
            dados = r.json()
            return dados if isinstance(dados, list) else None
        except PermissionError:
            raise
        except Exception:
            return None

    def transicoes_tarefa(
        self,
        id_processo: Any,
        id_tarefa: Any,
        timeout: int = 15,
    ) -> Optional[List[Dict[str, Any]]]:
        """Lista as transições de saída da tarefa atual do processo com `transicaoDisponivel`."""
        url = self._url(
            f"/pje-comum-api/api/processos/id/{id_processo}/tarefas/{id_tarefa}/transicoes"
        )
        try:
            r = self.sess.get(url, timeout=timeout)
            if r.status_code == 401:
                raise PermissionError("sessao_expirada_401")
            if not r.ok:
                return None
            dados = r.json()
            return dados if isinstance(dados, list) else None
        except PermissionError:
            raise
        except Exception:
            return None

    def obrigacoes_pagar(self, id_processo: str) -> Optional[List[Dict[str, Any]]]:
        """Obrigações de pagar registradas no processo (crédito exequente)."""
        url = self._url(f"/pje-comum-api/api/processos/id/{id_processo}/obrigacoespagar")
        try:
            r = self.sess.get(url, timeout=15)
            if not r.ok:
                return None
            dados = r.json()
            if not isinstance(dados, list):
                return None
            return dados
        except Exception:
            return None

    def debitos_trabalhistas_bndt(self, id_processo: str) -> Optional[List[Dict[str, Any]]]:
        """Obtém partes cadastradas no BNDT (Banco Nacional de Devedores Trabalhistas)."""
        url = self._url(f"/pje-comum-api/api/processos/id/{id_processo}/debitostrabalhistas")
        try:
            r = self.sess.get(url, timeout=15)
            if not r.ok:
                return None
            dados = r.json()
            if not isinstance(dados, list):
                return None
            return dados
        except Exception:
            return None

    def debitos_trabalhistas_adimplentes_bndt(
        self, id_processo: str, polo: str = "PASSIVO"
    ) -> Optional[List[Dict[str, Any]]]:
        """Obtém partes adimplentes (ainda não incluídas no BNDT) para o polo informado."""
        path = f"/pje-comum-api/api/processos/id/{id_processo}/debitostrabalhistas/adimplentes"
        res = self.request_gateway("GET", path, params={"polo": str(polo).upper()}, timeout=15)
        if not res.get("ok"):
            return None
        dados = res.get("data")
        return dados if isinstance(dados, list) else None

    def incluir_debito_trabalhista_bndt(
        self, id_processo: str, id_parte: Any, id_situacao: int = 1
    ) -> Dict[str, Any]:
        """Inclui uma parte no BNDT via POST /debitostrabalhistas (idSituacao=1: Inclusão)."""
        path = f"/pje-comum-api/api/processos/id/{id_processo}/partes/{id_parte}/debitostrabalhistas"
        return self.request_gateway(
            "POST",
            path,
            json_data={"idSituacao": int(id_situacao)},
            headers={"Content-Type": "application/json"},
            timeout=15,
        )

    def gateway_get(self, path: str, params: Optional[Dict] = None, timeout: int = 20) -> Dict[str, Any]:
        """GET generico com envelope {'ok', 'status', 'data', 'error'}."""
        try:
            r = self.sess.get(self._url(path), params=params, timeout=timeout)
            if r.ok:
                try:
                    data = r.json()
                except Exception:
                    data = r.text
                return {'ok': True, 'status': r.status_code, 'data': data, 'error': None}
            else:
                try:
                    msg = r.text[:200]
                except Exception:
                    msg = str(r.status_code)
                return {
                    'ok': False,
                    'status': r.status_code,
                    'data': None,
                    'error': {'type': 'http_error', 'message': msg, 'method': 'GET', 'path': path, 'status': r.status_code},
                }
        except Exception as exc:
            return {
                'ok': False,
                'status': None,
                'data': None,
                'error': {'type': type(exc).__name__, 'message': str(exc), 'method': 'GET', 'path': path, 'status': None},
            }

    def request_gateway(self, method: str, path: str, *, params: Optional[Dict] = None,
                        json_data: Optional[Any] = None, headers: Optional[Dict[str, str]] = None,
                        timeout: int = 15) -> Dict[str, Any]:
        """Request HTTP generico contra o gateway PJe, com XSRF quando disponivel."""
        request_headers: Dict[str, str] = {}
        if headers:
            request_headers.update(headers)
        if 'X-XSRF-TOKEN' not in request_headers:
            for nome_cookie in ('Xsrf-Token', 'XSRF-TOKEN', 'xsrf-token', 'csrf-token', 'X-CSRF-TOKEN'):
                try:
                    token = self.sess.cookies.get(nome_cookie)
                except Exception:
                    token = None
                if token:
                    request_headers['X-XSRF-TOKEN'] = unquote(token)
                    break

        try:
            r = self.sess.request(method=method.upper(), url=self._url(path), params=params,
                                  json=json_data, headers=request_headers, timeout=timeout)
            if r.ok:
                try:
                    data = r.json()
                except Exception:
                    data = r.text
                return {'ok': True, 'status': r.status_code, 'data': data, 'error': None}
            try:
                msg = r.text[:300] if r.text else f'HTTP {r.status_code}'
            except Exception:
                msg = str(r.status_code)
            return {
                'ok': False, 'status': r.status_code, 'data': None,
                'error': {'type': 'http_error', 'message': msg, 'method': method.upper(),
                          'path': path, 'status': r.status_code},
            }
        except Exception as exc:
            return {
                'ok': False, 'status': None, 'data': None,
                'error': {'type': 'request_error', 'message': str(exc), 'method': method.upper(),
                          'path': path, 'status': None},
            }

    def gateway_post(self, path: str, *, json_data: Optional[Any] = None,
                     params: Optional[Dict] = None, headers: Optional[Dict[str, str]] = None,
                     timeout: int = 15) -> Dict[str, Any]:
        """POST via gateway."""
        return self.request_gateway('POST', path, params=params, json_data=json_data,
                                    headers=headers, timeout=timeout)

    def gateway_patch(self, path: str, *, json_data: Optional[Any] = None,
                      params: Optional[Dict] = None, headers: Optional[Dict[str, str]] = None,
                      timeout: int = 15) -> Dict[str, Any]:
        """PATCH via gateway."""
        return self.request_gateway('PATCH', path, params=params, json_data=json_data,
                                    headers=headers, timeout=timeout)

    def gateway_put(self, path: str, *, json_data: Optional[Any] = None,
                    params: Optional[Dict] = None, headers: Optional[Dict[str, str]] = None,
                    timeout: int = 15) -> Dict[str, Any]:
        """PUT via gateway."""
        return self.request_gateway('PUT', path, params=params, json_data=json_data,
                                    headers=headers, timeout=timeout)

    def gateway_delete(self, path: str, *, json_data: Optional[Any] = None,
                       params: Optional[Dict] = None, headers: Optional[Dict[str, str]] = None,
                       timeout: int = 15) -> Dict[str, Any]:
        """DELETE via gateway."""
        return self.request_gateway('DELETE', path, params=params, json_data=json_data,
                                    headers=headers, timeout=timeout)

    def transitar_tarefa_processo(
        self,
        id_processo: Any,
        id_tarefa_origem: int,
        nome_transicao_destino: str,
        *,
        verificar_bloqueio: bool = True,
        timeout: int = 20,
    ) -> Dict[str, Any]:
        """Executa transição de tarefa via API REST sem precisar abrir o processo no browser.

        Segue o mesmo contrato validado ao vivo em `atos/judicial_api.py`:
        1. `PUT /pje-comum-api/api/processos/id/{id}/tarefas/{idTarefa}/` (checa bloqueio);
        2. `POST /pje-comum-api/api/processos/id/{id}/tarefas/{idTarefa}/transicoes`.
        """
        pid = int(id_processo)
        tid = int(id_tarefa_origem)

        if verificar_bloqueio:
            res_bloq = self.gateway_put(
                f"/pje-comum-api/api/processos/id/{pid}/tarefas/{tid}/",
                json_data={"idProcesso": pid},
                timeout=timeout,
            )
            if res_bloq.get("status") == 401:
                raise PermissionError("sessao_expirada_401")
            if not res_bloq.get("ok"):
                return {
                    "ok": False,
                    "status": res_bloq.get("status"),
                    "motivo": "falha_verificacao_bloqueio",
                    "error": res_bloq.get("error"),
                    "data": None,
                }
            dados_bloq = res_bloq.get("data")
            if isinstance(dados_bloq, dict) and dados_bloq.get("bloqueado") and not dados_bloq.get("permiteDesbloqueio"):
                return {
                    "ok": False,
                    "status": res_bloq.get("status"),
                    "motivo": "bloqueado_outro_usuario",
                    "mensagem": dados_bloq.get("mensagemBloqueio"),
                    "data": dados_bloq,
                }

        res = self.gateway_post(
            f"/pje-comum-api/api/processos/id/{pid}/tarefas/{tid}/transicoes",
            json_data={
                "idProcesso": pid,
                "idTarefaOrigem": tid,
                "nomeTransicaoDestino": nome_transicao_destino,
            },
            timeout=timeout,
        )
        if res.get("status") == 401:
            raise PermissionError("sessao_expirada_401")
        dados = res.get("data")
        if res.get("ok") and isinstance(dados, dict) and dados.get("idTarefa"):
            return {
                "ok": True,
                "status": res.get("status"),
                "motivo": "transitada",
                "id_tarefa_destino": dados.get("idTarefa"),
                "nome_tarefa_destino": dados.get("nomeTarefa"),
                "data": dados,
            }
        return {
            "ok": False,
            "status": res.get("status"),
            "motivo": "falha_transicao",
            "error": res.get("error"),
            "data": dados,
        }

    def movimentar_tarefa_lote_api(
        self,
        id_processo: Any,
        id_tarefa_origem: int,
        nome_tarefa_destino: str,
        *,
        tipo: str = "TRANSICAO_PADRAO",
        timeout: int = 20,
    ) -> Dict[str, Any]:
        """Executa movimentação via endpoint de lote do PJe (`POST /tarefas/{idTarefa}/movimentacoes`).

        Contrato capturado ao vivo em `/painel/movimentacao-lote`:
        1 única chamada POST com `{tipo, descricao, idProcesso, idTarefaOrigem, nomeTarefaDestino}`.
        """
        pid = int(id_processo)
        tid = int(id_tarefa_origem)
        payload = {
            "tipo": tipo,
            "descricao": nome_tarefa_destino,
            "idProcesso": pid,
            "idTarefaOrigem": tid,
            "nomeTarefaDestino": nome_tarefa_destino,
        }
        res = self.gateway_post(
            f"/pje-comum-api/api/processos/id/{pid}/tarefas/{tid}/movimentacoes",
            json_data=payload,
            timeout=timeout,
        )
        if res.get("status") == 401:
            raise PermissionError("sessao_expirada_401")
        dados = res.get("data")
        if res.get("ok") and isinstance(dados, dict) and dados.get("idTarefa"):
            return {
                "ok": True,
                "status": res.get("status"),
                "motivo": "movimentada",
                "id_tarefa_destino": dados.get("idTarefa"),
                "nome_tarefa_destino": dados.get("nomeTarefa") or nome_tarefa_destino,
                "data": dados,
            }
        return {
            "ok": False,
            "status": res.get("status"),
            "motivo": "falha_movimentacao",
            "error": res.get("error"),
            "data": dados,
        }

    def listar_agrupamento_processos(
        self,
        id_agrupamento: Union[int, str],
        *,
        fases: Optional[List[str]] = None,
        id_tarefa: Optional[int] = None,
        tamanho_pagina: int = 100,
        max_paginas: int = 50,
        timeout: int = 25,
    ) -> List[Dict[str, Any]]:
        """Lista processos de um agrupamento do painel global via PATCH API REST.

        Endpoints suportados:
        - `id_agrupamento='todos'`: `/pje-comum-api/api/agrupamentotarefas/processos/todos`
        - `id_agrupamento=14|8|6|...`: `/pje-comum-api/api/agrupamentotarefas/{id}/processos`
        """
        agrup_str = str(id_agrupamento).strip()
        if agrup_str.lower() == "todos":
            endpoint = "/pje-comum-api/api/agrupamentotarefas/processos/todos"
        else:
            endpoint = f"/pje-comum-api/api/agrupamentotarefas/{agrup_str}/processos"

        todos: List[Dict[str, Any]] = []
        for pagina in range(1, max_paginas + 1):
            body: Dict[str, Any] = {
                "pagina": pagina,
                "tamanhoPagina": tamanho_pagina,
                "subCaixa": None,
                "tipoAtividade": None,
                "processos": None,
                "nomeConclusoMagistrado": None,
                "usuarioResponsavel": None,
                "faseProcessualString": list(fases) if fases else None,
                "idTarefa": [int(id_tarefa)] if id_tarefa is not None else None,
                "numeroProcesso": None,
                "juizoDigital": None,
            }
            res = self.gateway_patch(endpoint, json_data=body, timeout=timeout)
            if not res.get("ok"):
                if res.get("status") == 401:
                    raise PermissionError("sessao_expirada_401")
                raise RuntimeError(
                    f"Falha em {endpoint} p{pagina}: {res.get('error') or res.get('status')}"
                )

            data = res.get("data") or {}
            if isinstance(data, dict):
                lista = data.get("resultado") or data.get("content") or []
                qtd_paginas = data.get("qtdPaginas") or data.get("totalPaginas")
            elif isinstance(data, list):
                lista = data
                qtd_paginas = None
            else:
                lista = []
                qtd_paginas = None

            todos.extend(p for p in lista if isinstance(p, dict))
            if not lista:
                break
            if isinstance(qtd_paginas, int) and pagina >= qtd_paginas:
                break
            if len(lista) < tamanho_pagina:
                break
        return todos

    def calcular_data_prazo_gigs(
        self,
        dias: int,
        id_oj: int,
        *,
        data_inicio: Optional[str] = None,
        cache: Optional[Dict[Tuple[int, int, str], str]] = None,
        timeout: int = 15,
    ) -> Optional[str]:
        """Consulta `GET /pje-gigs-api/api/atividade/retorna-prazo/{dias}` e devolve YYYY-MM-DD."""
        from datetime import date

        inicio = data_inicio or date.today().isoformat()
        chave = (int(dias), int(id_oj), inicio)
        if cache is not None and chave in cache:
            return cache[chave]

        res = self.gateway_get(
            f"/pje-gigs-api/api/atividade/retorna-prazo/{int(dias)}",
            params={"idOj": int(id_oj), "dataInicio": inicio},
            timeout=timeout,
        )
        if res.get("status") == 401:
            raise PermissionError("sessao_expirada_401")
        if not res.get("ok"):
            return None
        data = res.get("data")
        valor = data.get("DATA") if isinstance(data, dict) else (data if isinstance(data, str) else None)
        if not valor:
            return None
        data_iso = str(valor)[:10]
        if cache is not None:
            cache[chave] = data_iso
        return data_iso

    def resolver_id_oj_processo(self, id_processo: Any) -> Optional[int]:
        """Resolve o `idOrgaoJulgador` de um processo via `processo_por_id`."""
        proc_data = self.processo_por_id(str(id_processo))
        if not isinstance(proc_data, dict):
            return None
        oj_obj = proc_data.get("orgaoJulgador")
        oj_raw = (oj_obj.get("id") if isinstance(oj_obj, dict) else None) or proc_data.get("idOrgaoJulgador")
        if oj_raw is None:
            return None
        try:
            return int(oj_raw)
        except (TypeError, ValueError):
            return None

    def atividades_gigs_concluidas(self, id_processo: Any, timeout: int = 15) -> Optional[List[Dict[str, Any]]]:
        """Lista atividades GIGS concluídas do processo (`GET /pje-gigs-api/api/atividade/processo/{id}/concluida/`)."""
        res = self.gateway_get(
            f"/pje-gigs-api/api/atividade/processo/{id_processo}/concluida/",
            timeout=timeout,
        )
        if res.get("status") == 401:
            raise PermissionError("sessao_expirada_401")
        if not res.get("ok"):
            return None
        dados = res.get("data")
        return dados if isinstance(dados, list) else None

    def tipos_atividades_gigs(
        self,
        *,
        cache: Optional[List[Dict[str, Any]]] = None,
        timeout: int = 15,
    ) -> Optional[List[Dict[str, Any]]]:
        """Lista tipos de atividade GIGS disponíveis (`GET /pje-gigs-api/api/tiposatividades`)."""
        if cache is not None and len(cache) > 0:
            return cache
        res = self.gateway_get("/pje-gigs-api/api/tiposatividades", timeout=timeout)
        if res.get("status") == 401:
            raise PermissionError("sessao_expirada_401")
        if not res.get("ok"):
            return None
        dados = res.get("data")
        if not isinstance(dados, list):
            return None
        if cache is not None:
            cache.clear()
            cache.extend(dados)
        return dados

    def responsaveis_gigs(
        self,
        *,
        cache: Optional[List[Dict[str, Any]]] = None,
        timeout: int = 15,
    ) -> Optional[List[Dict[str, Any]]]:
        """Lista responsáveis GIGS disponíveis (`GET /pje-gigs-api/api/responsaveis`)."""
        if cache is not None and len(cache) > 0:
            return cache
        res = self.gateway_get("/pje-gigs-api/api/responsaveis", timeout=timeout)
        if res.get("status") == 401:
            raise PermissionError("sessao_expirada_401")
        if not res.get("ok"):
            return None
        dados = res.get("data")
        if not isinstance(dados, list):
            return None
        if cache is not None:
            cache.clear()
            cache.extend(dados)
        return dados

    def resolver_responsavel_gigs(
        self,
        responsavel: Union[str, int, Dict[str, Any]],
        *,
        cache: Optional[List[Dict[str, Any]]] = None,
        timeout: int = 15,
    ) -> Optional[Dict[str, Any]]:
        """Resolve responsável GIGS por ID, CPF ou nome (normalizado sem acentos)."""
        if isinstance(responsavel, dict):
            if responsavel.get("id") is not None:
                return responsavel
            responsavel = responsavel.get("nome") or responsavel.get("numeroCpf") or ""

        if isinstance(responsavel, int):
            lista = self.responsaveis_gigs(cache=cache, timeout=timeout) or []
            for item in lista:
                if isinstance(item, dict) and item.get("id") == responsavel:
                    return item
            return {"id": responsavel, "nome": None}

        alvo = str(responsavel or "").strip()
        if not alvo:
            return None

        lista = self.responsaveis_gigs(cache=cache, timeout=timeout)
        if not lista:
            return None

        if alvo.isdigit():
            alvo_int = int(alvo)
            for item in lista:
                if isinstance(item, dict) and (
                    item.get("id") == alvo_int or str(item.get("numeroCpf") or "").strip() == alvo
                ):
                    return item

        def _norm_nome(texto: Any) -> str:
            s = unicodedata.normalize("NFKD", str(texto or ""))
            s = "".join(ch for ch in s if not unicodedata.combining(ch))
            return " ".join(s.upper().split())

        alvo_norm = _norm_nome(alvo)
        ativos = [it for it in lista if isinstance(it, dict) and not it.get("desabilitado")]
        candidatos = ativos or [it for it in lista if isinstance(it, dict)]

        for item in candidatos:
            if _norm_nome(item.get("nome")) == alvo_norm or _norm_nome(item.get("nomeConsulta")) == alvo_norm:
                return item
        for item in candidatos:
            nome_n = _norm_nome(item.get("nome"))
            cons_n = _norm_nome(item.get("nomeConsulta"))
            if alvo_norm in nome_n or alvo_norm in cons_n:
                return item
        return None

    def criar_atividade_gigs_api(
        self,
        id_processo: Any,
        observacao: str,
        *,
        dias: Optional[int] = -1,
        id_oj: Optional[int] = None,
        tipo_atividade_id: int = 24,
        tipo_dia_prazo: str = "U",
        dias_corridos: bool = False,
        responsavel: Optional[Union[str, int, Dict[str, Any]]] = None,
        destaque: bool = False,
        reabrir: bool = False,
        data_prazo_cache: Optional[Dict[Tuple[int, int, str], str]] = None,
        responsaveis_cache: Optional[List[Dict[str, Any]]] = None,
        timeout: int = 15,
    ) -> Dict[str, Any]:
        """Cria atividade GIGS via `POST /pje-gigs-api/api/atividade` (validado ao vivo TRT2).

        - `dias=-1` → `dataPrazo = hoje` (status 'A Vencer', equivalente a `-1//xs1` em lote)
        - `dias=1`  → `dataPrazo = próximo dia útil` (status 'No Prazo', equivalente a `1//xs1`)
        - `dias=None` → cria atividade sem prazo
        - `dias_corridos=True` ou `tipo_dia_prazo="C"` → calcula prazo em dias corridos
        - `responsavel` → nome, CPF, ID ou dict resolvido via `/pje-gigs-api/api/responsaveis`
        """
        from datetime import date, timedelta

        pid = int(id_processo)
        oj = int(id_oj) if id_oj is not None else self.resolver_id_oj_processo(pid)
        if oj is None:
            return {"ok": False, "status": None, "motivo": "id_oj_indisponivel", "error": "idOrgaoJulgador não resolvido", "data": None}

        tipo_dia = "C" if dias_corridos else str(tipo_dia_prazo or "U").upper()
        hoje_dt = date.today()
        hoje = hoje_dt.isoformat()
        data_prazo: Optional[str] = None

        if dias is not None:
            dias_int = int(dias)
            if tipo_dia == "C":
                data_prazo = (hoje_dt + timedelta(days=max(0, dias_int))).isoformat() if dias_int >= 0 else hoje
            else:
                data_prazo = self.calcular_data_prazo_gigs(
                    dias_int, oj, data_inicio=hoje, cache=data_prazo_cache, timeout=timeout,
                )
                if not data_prazo and dias_int <= 0:
                    data_prazo = hoje
                if not data_prazo:
                    return {"ok": False, "status": None, "motivo": "falha_retorna_prazo", "error": f"retorna-prazo/{dias_int} indisponível", "data": None}

        payload: Dict[str, Any] = {
            "idProcesso": pid,
            "tipoAtividade": {"id": int(tipo_atividade_id)},
            "tipoDiaPrazo": tipo_dia,
            "observacao": str(observacao or ""),
            "destaque": bool(destaque),
            "reabrir": bool(reabrir),
            "idOrgaoJulgador": oj,
        }
        if data_prazo is not None:
            payload["dataPrazo"] = data_prazo
            payload["dataInicioPrazo"] = hoje

        if responsavel is not None and str(responsavel).strip():
            resp_obj = self.resolver_responsavel_gigs(responsavel, cache=responsaveis_cache, timeout=timeout)
            if not resp_obj or resp_obj.get("id") is None:
                return {
                    "ok": False,
                    "status": None,
                    "motivo": "responsavel_nao_encontrado",
                    "error": f"Responsável '{responsavel}' não encontrado em /pje-gigs-api/api/responsaveis",
                    "data": None,
                }
            payload["idUsuarioDestinatario"] = int(resp_obj["id"])
            if resp_obj.get("nome"):
                payload["nomeUsuarioDestinatario"] = str(resp_obj["nome"])

        res = self.gateway_post("/pje-gigs-api/api/atividade", json_data=payload, timeout=timeout)
        if res.get("status") == 401:
            raise PermissionError("sessao_expirada_401")
        dados = res.get("data")
        if res.get("ok") and isinstance(dados, dict) and dados.get("id"):
            return {
                "ok": True,
                "status": res.get("status"),
                "id": dados.get("id"),
                "dataPrazo": dados.get("dataPrazo") or data_prazo,
                "data": dados,
            }
        return {
            "ok": False,
            "status": res.get("status"),
            "motivo": "falha_criar_atividade",
            "error": res.get("error"),
            "data": dados,
        }

    def excluir_atividade_gigs(self, id_atividade: Any, *, timeout: int = 15) -> Dict[str, Any]:
        """Exclui atividade GIGS via `DELETE /pje-gigs-api/api/atividade/{id}` (HTTP 204)."""
        aid = int(id_atividade)
        res = self.gateway_delete(f"/pje-gigs-api/api/atividade/{aid}", timeout=timeout)
        if res.get("status") == 401:
            raise PermissionError("sessao_expirada_401")
        if res.get("ok"):
            return {
                "ok": True,
                "status": res.get("status"),
                "id": aid,
                "error": None,
            }
        return {
            "ok": False,
            "status": res.get("status"),
            "id": aid,
            "error": res.get("error"),
        }

    def excluir_atividades_gigs_por_filtro(
        self,
        id_processo: Any,
        *,
        contem: Optional[Union[str, List[str], Tuple[str, ...]]] = None,
        apenas_vencidos: bool = True,
        dry_run: bool = False,
        timeout: int = 15,
    ) -> Dict[str, Any]:
        """Lista atividades GIGS do processo e exclui via API as que atendem aos filtros.

        - `apenas_vencidos=True`: exige status contendo 'VENCID' ou `dataPrazo < hoje`
          (ignorando concluídas/canceladas).
        - `contem`: string ou lista de substrings (case-insensitive, sem acentos) na `observacao`.
        - `dry_run=True`: apenas retorna as candidatas sem disparar DELETE.
        """
        from datetime import date

        pid = str(id_processo)
        atividades = self.atividades_gigs(pid)
        if atividades is None:
            return {
                "ok": False,
                "motivo": "falha_listar_atividades",
                "total_encontradas": 0,
                "excluidas": [],
                "falhas": [],
                "dry_run": dry_run,
            }

        def _norm_txt(texto: Any) -> str:
            s = unicodedata.normalize("NFKD", str(texto or ""))
            s = "".join(ch for ch in s if not unicodedata.combining(ch))
            return s.lower()

        if contem is None:
            termos: List[str] = []
        elif isinstance(contem, str):
            termos = [_norm_txt(contem)] if contem.strip() else []
        else:
            termos = [_norm_txt(t) for t in contem if str(t or "").strip()]

        hoje_iso = date.today().isoformat()
        candidatas: List[Dict[str, Any]] = []
        for atv in atividades:
            if not isinstance(atv, dict):
                continue
            status = str(atv.get("statusAtividade") or "").upper()
            if any(s in status for s in ("CONCLU", "CANCELA")):
                continue
            if apenas_vencidos:
                data_prazo = str(atv.get("dataPrazo") or "")[:10]
                esta_vencida = ("VENCID" in status) or (len(data_prazo) == 10 and data_prazo < hoje_iso)
                if not esta_vencida:
                    continue
            if termos:
                obs_norm = _norm_txt(atv.get("observacao"))
                if not any(t in obs_norm for t in termos):
                    continue
            candidatas.append(atv)

        excluidas: List[Dict[str, Any]] = []
        falhas: List[Dict[str, Any]] = []
        for atv in candidatas:
            aid = atv.get("id")
            if aid is None:
                continue
            if dry_run:
                excluidas.append({"id": aid, "observacao": atv.get("observacao"), "dataPrazo": atv.get("dataPrazo"), "dry_run": True})
                continue
            r_del = self.excluir_atividade_gigs(aid, timeout=timeout)
            if r_del.get("ok"):
                excluidas.append({"id": aid, "observacao": atv.get("observacao"), "dataPrazo": atv.get("dataPrazo"), "status": r_del.get("status")})
            else:
                falhas.append({"id": aid, "observacao": atv.get("observacao"), "error": r_del.get("error"), "status": r_del.get("status")})

        return {
            "ok": len(falhas) == 0,
            "total_encontradas": len(candidatas),
            "excluidas": excluidas,
            "falhas": falhas,
            "dry_run": dry_run,
        }

    def excluir_gigs_teimosinha_vencidos(
        self,
        id_processo: Any,
        *,
        dry_run: bool = False,
        timeout: int = 15,
    ) -> Dict[str, Any]:
        """Apaga via API todas as atividades GIGS vencidas do processo cuja observação contenha 'teimosinha'."""
        return self.excluir_atividades_gigs_por_filtro(
            id_processo,
            contem="teimosinha",
            apenas_vencidos=True,
            dry_run=dry_run,
            timeout=timeout,
        )

    def comentarios_gigs_arquivados(self, id_processo: Any, timeout: int = 15) -> Optional[List[Dict[str, Any]]]:
        """Lista comentários GIGS arquivados do processo (`GET /pje-gigs-api/api/comentario/processo/{id}/arquivados`)."""
        res = self.gateway_get(
            f"/pje-gigs-api/api/comentario/processo/{id_processo}/arquivados",
            timeout=timeout,
        )
        if res.get("status") == 401:
            raise PermissionError("sessao_expirada_401")
        if not res.get("ok"):
            return None
        dados = res.get("data")
        return dados if isinstance(dados, list) else None

    def criar_comentario_gigs_api(
        self,
        id_processo: Any,
        descricao: str,
        *,
        visibilidade: Union[str, int] = "LOCAL",
        usuarios: Optional[List[int]] = None,
        id_oj: Optional[int] = None,
        timeout: int = 15,
    ) -> Dict[str, Any]:
        """Cria comentário GIGS via `POST /pje-gigs-api/api/comentario` (validado ao vivo TRT2).

        `tipoVisibilidade` no PJe-KZ é enum numérico: `0` (LOCAL), `1` (RESTRITA), `2` (GLOBAL).
        """
        pid = int(id_processo)
        oj = int(id_oj) if id_oj is not None else self.resolver_id_oj_processo(pid)

        if isinstance(visibilidade, int):
            tipo_vis = visibilidade
        else:
            mapa_vis = {
                "LOCAL": 0,
                "L": 0,
                "0": 0,
                "RESTRITA": 1,
                "RESTRITO": 1,
                "PRIVADO": 1,
                "PRIVADA": 1,
                "R": 1,
                "1": 1,
                "GLOBAL": 2,
                "G": 2,
                "2": 2,
            }
            vis_norm = str(visibilidade or "LOCAL").strip().upper()
            tipo_vis = mapa_vis.get(vis_norm, 0)

        payload: Dict[str, Any] = {
            "idProcesso": pid,
            "descricao": str(descricao or ""),
            "tipoVisibilidade": tipo_vis,
        }
        if oj is not None:
            payload["idOrgaoJulgador"] = oj
        if tipo_vis == 1:
            if usuarios:
                payload["usuarios"] = [int(u) for u in usuarios]
            else:
                u_tok = self.gateway_get("/pje-seguranca/api/token/usuario", timeout=timeout)
                uid = (u_tok.get("data") or {}).get("id") if isinstance(u_tok.get("data"), dict) else None
                if uid:
                    payload["usuarios"] = [int(uid)]

        res = self.gateway_post("/pje-gigs-api/api/comentario", json_data=payload, timeout=timeout)
        if res.get("status") == 401:
            raise PermissionError("sessao_expirada_401")
        dados = res.get("data")
        if res.get("ok") and isinstance(dados, dict) and dados.get("id"):
            return {
                "ok": True,
                "status": res.get("status"),
                "id": dados.get("id"),
                "data": dados,
            }
        return {
            "ok": False,
            "status": res.get("status"),
            "motivo": "falha_criar_comentario",
            "error": res.get("error"),
            "data": dados,
        }

    def excluir_comentario_gigs(self, id_comentario: Any, *, timeout: int = 15) -> Dict[str, Any]:
        """Exclui comentário GIGS via `DELETE /pje-gigs-api/api/comentario/{id}`."""
        cid = int(id_comentario)
        res = self.gateway_delete(f"/pje-gigs-api/api/comentario/{cid}", timeout=timeout)
        if res.get("status") == 401:
            raise PermissionError("sessao_expirada_401")
        if res.get("ok"):
            return {"ok": True, "status": res.get("status"), "id": cid, "error": None}
        return {"ok": False, "status": res.get("status"), "id": cid, "error": res.get("error")}

    _DOM_CHIP_IDS = (274, 275, 302)

    def buscar_processos_conhecimento_dom(self, chip_ids: Optional[tuple] = None,
                                          tamanho_pagina: int = 100) -> List[Dict[str, Any]]:
        """Processos da fase Conhecimento com chips de Domicilio Eletronico."""
        ids_alvo = set(chip_ids if chip_ids is not None else self._DOM_CHIP_IDS)

        todos: List[Dict[str, Any]] = []
        for pagina in range(1, 201):
            body = {
                'pagina': pagina,
                'tamanhoPagina': tamanho_pagina,
                'subCaixa': None,
                'tipoAtividade': None,
                'processos': None,
                'nomeConclusoMagistrado': None,
                'usuarioResponsavel': None,
                'faseProcessualString': ['Conhecimento'],
                'numeroProcesso': None,
            }
            res = self.gateway_patch(
                '/pje-comum-api/api/agrupamentotarefas/processos/todos',
                json_data=body, timeout=30,
            )
            if not res['ok']:
                logger.error('[API] buscar_processos_conhecimento_dom p%d: %s',
                             pagina, res.get('error'))
                break
            lista = (res['data'] or {}).get('resultado') or []
            todos.extend(lista)
            logger.debug('[API] p%d: %d processos', pagina, len(lista))
            if len(lista) < tamanho_pagina:
                break

        if not todos:
            return []

        mapa: Dict[int, List[int]] = {}
        lote_tam = 100
        for i in range(0, len(todos), lote_tam):
            lote = todos[i:i + lote_tam]
            ids_proc = [p['id'] for p in lote if p.get('id')]
            if not ids_proc:
                continue
            res_et = self.gateway_post(
                '/pje-etiquetas-api/api/etiquetas/etiquetasprocessos',
                json_data={'idsProcesso': ids_proc}, timeout=20,
            )
            if not res_et['ok']:
                logger.warning('[API] etiquetas lote %d: %s', i // lote_tam + 1, res_et.get('error'))
                continue
            for item in (res_et['data'] or []):
                pid = item.get('idProcesso')
                etiquetas = [e['id'] for e in (item.get('etiquetas') or []) if e.get('id')]
                if pid is not None:
                    mapa[pid] = etiquetas

        filtrados = [p for p in todos if ids_alvo.intersection(mapa.get(p.get('id'), []))]
        logger.info('[API] buscar_processos_conhecimento_dom: %d/%d com chips %s',
                    len(filtrados), len(todos), sorted(ids_alvo))
        return filtrados

    def buscar_processos_por_tarefa(
        self,
        nome_tarefa: str,
        tamanho_pagina: int = 100,
        fase_processual: Optional[List[str]] = None,
        agrupamento_id: Optional[Any] = 10,
        max_paginas: int = 50,
        timeout: Any = (10, 20),
        retornar_diagnostico: bool = False,
    ) -> Any:
        """Processos cuja tarefa atual corresponde a `nome_tarefa` via agrupamentotarefas API.

        Por padrão consulta `/pje-comum-api/api/agrupamentotarefas/10/processos`
        (mesmo endpoint/payload de `bianca/triagem/api.py`, fila Novos Processos — rápido).
        Passe `agrupamento_id='todos'` para `/agrupamentotarefas/processos/todos`.
        """
        import time
        from collections import Counter

        def _norm(txt: Any) -> str:
            s = unicodedata.normalize('NFKD', str(txt or ''))
            s = ''.join(c for c in s if not unicodedata.combining(c))
            return ' '.join(s.lower().split())

        alvo_norm = _norm(nome_tarefa)
        if not alvo_norm:
            return ([], {'ok': True, 'total_varrido': 0, 'tarefas': {}}) if retornar_diagnostico else []

        if agrupamento_id in (None, 'todos'):
            path = '/pje-comum-api/api/agrupamentotarefas/processos/todos'
        else:
            path = f'/pje-comum-api/api/agrupamentotarefas/{agrupamento_id}/processos'

        filtrados: List[Dict[str, Any]] = []
        tarefas_vistas: Counter = Counter()
        total_varrido = 0
        diag: Dict[str, Any] = {
            'ok': True,
            'path': path,
            'status': None,
            'erro': None,
            'paginas': 0,
            'total_varrido': 0,
            'tarefas': {},
        }

        for pagina in range(1, max_paginas + 1):
            body = {
                'pagina': pagina,
                'tamanhoPagina': tamanho_pagina,
                'subCaixa': None,
                'tipoAtividade': None,
                'processos': None,
                'nomeConclusoMagistrado': None,
                'usuarioResponsavel': None,
                'faseProcessualString': fase_processual,
                'numeroProcesso': None,
                'juizoDigital': None,
            }
            t0 = time.monotonic()
            res = self.gateway_patch(path, json_data=body, timeout=timeout)
            dt = time.monotonic() - t0
            diag['status'] = res.get('status')

            if not res.get('ok'):
                status = res.get('status')
                if status == 401:
                    raise PermissionError('sessao_expirada_401')
                diag['ok'] = False
                diag['erro'] = res.get('error')
                logger.error(
                    '[API][TAREFA] PATCH %s p%d falhou (HTTP=%s em %.2fs): %s',
                    path, pagina, status, dt, res.get('error'),
                )
                break

            data = res.get('data') or {}
            if isinstance(data, dict):
                lista = (
                    data.get('resultado')
                    or data.get('content')
                    or data.get('dados')
                    or data.get('processos')
                    or []
                )
                qtd_paginas = data.get('qtdPaginas') or data.get('totalPaginas')
                total_reg = data.get('totalRegistros')
            elif isinstance(data, list):
                lista = data
                qtd_paginas = None
                total_reg = len(lista)
            else:
                lista = []
                qtd_paginas = None
                total_reg = 0

            diag['paginas'] = pagina
            total_varrido += len(lista)
            for item in lista:
                if not isinstance(item, dict):
                    continue
                val = item.get('nomeTarefa') or item.get('descricaoTarefa') or item.get('tarefa')
                if isinstance(val, dict):
                    val = val.get('nome') or val.get('descricao') or val.get('nomeTarefa') or ''
                nome_bruto = str(val or '').strip()
                if nome_bruto:
                    tarefas_vistas[nome_bruto] += 1
                if _norm(nome_bruto) == alvo_norm:
                    filtrados.append(item)

            logger.info(
                '[API][TAREFA] PATCH %s p%d/%s HTTP=%s em %.2fs | recebidos=%d totalReg=%s match=%d',
                path, pagina, qtd_paginas or '?', res.get('status'), dt,
                len(lista), total_reg, len(filtrados),
            )

            if not lista:
                break
            if isinstance(qtd_paginas, int) and pagina >= qtd_paginas:
                break
            if len(lista) < tamanho_pagina:
                break

        diag['total_varrido'] = total_varrido
        diag['tarefas'] = dict(tarefas_vistas.most_common(15))
        logger.info(
            '[API][TAREFA] "%s" em %s: %d/%d processos | tarefas=%s',
            nome_tarefa, path, len(filtrados), total_varrido, diag['tarefas'],
        )
        if retornar_diagnostico:
            return filtrados, diag
        return filtrados

    def expedientes_processo(self, id_processo: str,
                             tamanho_pagina: int = 100) -> List[Dict[str, Any]]:
        """Todos os expedientes de um processo, paginando ate esgotar."""
        todos: List[Dict[str, Any]] = []
        for pagina in range(1, 51):
            res = self.gateway_get(
                f'/pje-comum-api/api/processos/id/{id_processo}/expedientes',
                params={'pagina': pagina, 'tamanhoPagina': tamanho_pagina, 'instancia': 1},
                timeout=15,
            )
            if not res['ok']:
                logger.warning('[API] expedientes_processo %s p%d: %s',
                               id_processo, pagina, res.get('error'))
                break
            lista = (res['data'] or {}).get('resultado') or []
            todos.extend(lista)
            if len(lista) < tamanho_pagina:
                break
        return todos

    def expediente_partes(self, id_processo: str, id_processo_expediente: Any) -> List[Dict[str, Any]]:
        """Partes/destinatarios de um expediente."""
        if id_processo_expediente in (None, ''):
            return []
        try:
            res = self.gateway_get(
                f'/pje-comum-api/api/processos/id/{id_processo}'
                f'/expedientes/{id_processo_expediente}/partes',
                timeout=15,
            )
        except Exception as e:
            logger.warning('[API] expediente_partes %s/%s: %s',
                           id_processo, id_processo_expediente, e)
            return []
        if not res['ok']:
            logger.warning('[API] expediente_partes %s/%s: %s',
                           id_processo, id_processo_expediente, res.get('error'))
            return []
        dados = res['data']
        if isinstance(dados, list):
            return dados
        if isinstance(dados, dict):
            return dados.get('resultado') or []
        return []

    def domicilio_eletronico(self, id_parte: str) -> Optional[bool]:
        """Verifica se uma parte está habilitada no domicílio eletrônico."""
        if not id_parte or str(id_parte).strip() in ('None', '0', ''):
            return None
        url = self._url(f"/pje-comum-api/api/pessoajuridicadomicilioeletronico/{id_parte}")
        headers = {
            "Content-Type": "application/json",
            "X-Grau-Instancia": str(self.grau)
        }
        try:
            r = self.sess.get(url, headers=headers, timeout=15)
            if r.ok:
                dados = r.json()
                return bool(dados.get('habilitada', False))
            url_alt = self._url(f"/pje-comum-api/api/partes/{id_parte}/domicilio")
            r_alt = self.sess.get(url_alt, headers=headers, timeout=10)
            if r_alt.ok:
                return bool(r_alt.json().get('habilitada', False))
            return None
        except Exception:
            return None

    def listar_postits(self, id_processo: Any) -> List[Dict[str, Any]]:
        """Lista lembretes/post-its do processo (`GET /pje-comum-api/api/processos/id/{pid}/postits/`)."""
        if not id_processo:
            return []
        pid = int(id_processo)
        res = self.gateway_get(f"/pje-comum-api/api/processos/id/{pid}/postits/")
        if not res.get("ok"):
            return []
        data = res.get("data")
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return data.get("resultado") or data.get("content") or []
        return []

    def criar_postit(
        self,
        id_processo: Any,
        titulo: str,
        texto_postit: str,
        id_orgao_julgador: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Cria lembrete/post-it no processo (`POST /pje-comum-api/api/processos/id/{pid}/postits/`)."""
        pid = int(id_processo)
        id_oj = id_orgao_julgador
        if id_oj is None:
            try:
                proc_data = self.processo_por_id(str(pid))
                if isinstance(proc_data, dict):
                    oj_obj = proc_data.get("orgaoJulgador")
                    id_oj = (
                        (oj_obj.get("id") if isinstance(oj_obj, dict) else None)
                        or proc_data.get("idOrgaoJulgador")
                    )
            except Exception:
                id_oj = None

        payload: Dict[str, Any] = {
            "processo": {"id": pid},
            "instancia": 1,
            "titulo": str(titulo or "")[:100],
            "textoPostit": str(texto_postit or "")[:200],
        }
        if id_oj is not None:
            payload["idOrgaoJulgador"] = int(id_oj)

        return self.gateway_post(
            f"/pje-comum-api/api/processos/id/{pid}/postits/",
            json_data=payload,
        )


def obter_gigs_com_fase(client: PjeApiClient, id_processo: str) -> Optional[Dict[str, Any]]:
    """Obtém dados GIGS + FASE (Conhecimento/Liquidação/Execução) do processo em uma única chamada."""
    try:
        id_para_busca = id_processo
        if '-' in str(id_processo):
            id_resolvido = client.id_processo_por_numero(id_processo)
            if not id_resolvido:
                return None
            id_para_busca = str(id_resolvido)

        dados_processo = client.processo_por_id(id_para_busca)
        if not dados_processo:
            return None

        atividades_gigs = client.atividades_gigs(id_para_busca)
        if not atividades_gigs:
            atividades_gigs = []

        resultado = {
            'id_processo': dados_processo.get('numero') or id_processo,
            'id_interno': id_para_busca,
            'fase': dados_processo.get('faseProcessual') or 'Desconhecida',
            'atividades_gigs': atividades_gigs
        }

        return resultado

    except Exception:
        return None


def session_from_driver(driver, grau: int = 1) -> Tuple[requests.Session, str]:
    """Cria um `requests.Session` a partir de um driver ativo (Selenium ou PWDriver)."""
    sess = requests.Session()
    try:
        cookies = driver.get_cookies()
        xsrf_token = None
        for c in cookies:
            sess.cookies.set(c['name'], c['value'])
            if c['name'].upper() in ('XSRF-TOKEN', 'XSRF_TOKEN'):
                xsrf_token = unquote(c['value'])
        parsed = urlparse(driver.current_url)
        trt_host = parsed.netloc or 'pje.trt2.jus.br'
        if 'trt2.jus.br' not in trt_host:
            trt_host = 'pje.trt2.jus.br'
    except Exception:
        raise
    user_agent = None
    try:
        fn_js = getattr(driver, 'execute_' + 'script', None)
        if fn_js is None:
            fn_js = getattr(driver, 'evaluate', None)
        if fn_js is not None:
            user_agent = fn_js('return navigator.userAgent;')
    except Exception:
        user_agent = None
    if not user_agent:
        user_agent = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                      '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
    sess.headers.update({
        'Accept': 'application/json, text/plain, */*',
        'Content-Type': 'application/json',
        'X-Grau-Instancia': str(grau),
        'User-Agent': user_agent,
    })
    if xsrf_token:
        sess.headers['X-XSRF-TOKEN'] = xsrf_token
    return sess, trt_host


class _PlaywrightResponseAdapter:
    """Envelopa APIResponse do Playwright para compatibilidade com requests.Response."""

    def __init__(self, resp):
        self._resp = resp

    @property
    def ok(self):
        return getattr(self._resp, 'ok', False)

    @property
    def status_code(self):
        return getattr(self._resp, 'status', 200)

    @property
    def headers(self):
        return getattr(self._resp, 'headers', {})

    @property
    def text(self):
        try:
            fn = getattr(self._resp, 'text', None)
            return fn() if callable(fn) else (fn or "")
        except Exception:
            return ""

    @property
    def content(self):
        try:
            fn = getattr(self._resp, 'body', None)
            if callable(fn):
                return fn()
            return getattr(self._resp, 'content', b'') or b""
        except Exception:
            return b""

    def json(self):
        return self._resp.json()

    def raise_for_status(self):
        if not getattr(self._resp, 'ok', False):
            raise RuntimeError(f"HTTP {getattr(self._resp, 'status', '?')}: {getattr(self._resp, 'status_text', '')}")


class _RequestContextComoSessao:
    """Adapta o `APIRequestContext` do Playwright à fatia de `requests.Session`."""

    def __init__(self, contexto, grau: int = 1, browser_context=None, origin: str = ''):
        self._ctx = contexto
        self._browser_context = browser_context
        self._origin = origin
        self.cookies = {}
        self._headers = {
            'Accept': 'application/json, text/plain, */*',
            'Content-Type': 'application/json',
            'X-Grau-Instancia': str(grau),
        }

    def _montar_headers(self, headers=None) -> Dict[str, str]:
        hdrs = dict(self._headers)
        if self._browser_context is not None and 'X-XSRF-TOKEN' not in (headers or {}):
            try:
                cookies = (
                    self._browser_context.cookies(self._origin)
                    if self._origin else self._browser_context.cookies()
                )
                for c in cookies or []:
                    if str(c.get('name', '')).upper() in ('XSRF-TOKEN', 'XSRF_TOKEN'):
                        val = c.get('value')
                        if val:
                            hdrs['X-XSRF-TOKEN'] = unquote(val)
                            break
            except Exception:
                pass
        if headers:
            for k, v in headers.items():
                if v is None:
                    hdrs.pop(k, None)
                else:
                    hdrs[k] = v
        return hdrs

    @staticmethod
    def _timeout_ms(timeout):
        segundos = timeout[1] if isinstance(timeout, (tuple, list)) else timeout
        return int(segundos * 1000) if segundos is not None else None

    @staticmethod
    def _anexar_params_url(url: str, params) -> Tuple[str, Any]:
        if isinstance(params, (list, tuple)):
            from urllib.parse import urlencode
            sep = '&' if '?' in url else '?'
            return f"{url}{sep}{urlencode(params)}", None
        return url, params

    def get(self, url, params=None, timeout=15, headers=None, **kwargs):
        url_final, params_final = self._anexar_params_url(url, params)
        res = self._ctx.get(
            url_final,
            params=params_final,
            headers=self._montar_headers(headers),
            timeout=self._timeout_ms(timeout),
        )
        return _PlaywrightResponseAdapter(res)

    def request(self, method: str, url: str, params=None, json=None, data=None, headers=None, timeout=15, **kwargs):
        url_final, params_final = self._anexar_params_url(url, params)
        req_kwargs: Dict[str, Any] = {
            'method': method.upper(),
            'headers': self._montar_headers(headers),
            'timeout': self._timeout_ms(timeout),
        }
        if params_final is not None:
            req_kwargs['params'] = params_final
        if json is not None:
            import json as _json
            req_kwargs['data'] = (
                _json.dumps(json, ensure_ascii=False)
                if isinstance(json, (dict, list))
                else json
            )
        elif data is not None:
            req_kwargs['data'] = data
        res = self._ctx.fetch(url_final, **req_kwargs)
        return _PlaywrightResponseAdapter(res)

    def post(self, url: str, data=None, json=None, params=None, headers=None, timeout=15, **kwargs):
        return self.request('POST', url, params=params, json=json, data=data, headers=headers, timeout=timeout, **kwargs)

    def put(self, url: str, data=None, json=None, params=None, headers=None, timeout=15, **kwargs):
        return self.request('PUT', url, params=params, json=json, data=data, headers=headers, timeout=timeout, **kwargs)

    def patch(self, url: str, data=None, json=None, params=None, headers=None, timeout=15, **kwargs):
        return self.request('PATCH', url, params=params, json=json, data=data, headers=headers, timeout=timeout, **kwargs)

    def delete(self, url: str, params=None, headers=None, timeout=15, **kwargs):
        return self.request('DELETE', url, params=params, headers=headers, timeout=timeout, **kwargs)


def cliente_para(driver, grau: int = 1) -> PjeApiClient:
    """Devolve um `PjeApiClient` adequado ao motor corrente (ou reutiliza cliente já pronto)."""
    if isinstance(driver, PjeApiClient):
        return driver
    if driver is not None and hasattr(driver, "api") and isinstance(driver.api, PjeApiClient):
        return driver.api
    if hasattr(driver, "page") and hasattr(driver, "context"):
        try:
            from pjeplay import api as _pjeplay_api

            contexto = _pjeplay_api.requisicao(driver)
            parsed = urlparse(driver.current_url or "")
            trt_host = parsed.netloc or "pje.trt2.jus.br"
            origin = f"{parsed.scheme or 'https'}://{trt_host}"
            sessao_pw = _RequestContextComoSessao(
                contexto, grau=grau, browser_context=driver.context, origin=origin,
            )
            return PjeApiClient(sessao_pw, trt_host, grau=grau)
        except Exception:
            pass

    sess, trt_host = session_from_driver(driver, grau=grau)
    return PjeApiClient(sess, trt_host, grau=grau)


def session_from_cookies_file(*args, **kwargs):
    from pje_api.session import session_from_cookies_file as _impl
    return _impl(*args, **kwargs)


def session_from_bidi(*args, **kwargs):
    from pje_api.session import session_from_bidi as _impl
    return _impl(*args, **kwargs)


def validar_sessao_http(*args, **kwargs):
    from pje_api.session import validar_sessao_http as _impl
    return _impl(*args, **kwargs)


def obter_cliente_http_puro(*args, **kwargs):
    from pje_api.session import obter_cliente_http_puro as _impl
    return _impl(*args, **kwargs)


def obter_codigo_validacao_documento(client: PjeApiClient, id_processo: str, id_documento: str) -> Optional[str]:
    """Replica a construção de 'chave' feita na extensão."""
    dados = client.documento_por_id(id_processo, id_documento, incluirAssinatura=False, incluirAnexos=False)
    if not dados:
        return None
    data = dados.get('dataInclusaoBin', '')
    idBin = dados.get('idBin')
    if not data or idBin is None:
        return None
    nums = re.sub(r'\D', '', data)
    part = nums[2:17] if len(nums) >= 17 else nums
    chave = part + str(idBin).zfill(14)
    return chave


def obter_peca_processual_da_timeline(client: PjeApiClient, id_processo: str, tipo_label: str, modo: str = 'chave', itens_timeline: Optional[List[Dict]] = None) -> Optional[str]:
    """Resolve o equivalente a obterPecaProcessualDaTimeline do JS."""
    dados = itens_timeline or client.timeline(id_processo, buscarDocumentos=True, buscarMovimentos=False)
    if not dados:
        return None

    pesquisar_anexos = modo == 'anexos'

    flat = []
    for d in dados:
        flat.append(d)
        if d.get('anexos'):
            for a in d.get('anexos'):
                flat.append(a)

    for docto in flat:
        tipo = (docto.get('tipo') or '').strip()
        titulo = (docto.get('titulo') or '').strip()
        is_chave_acesso = (tipo_label.lower() == 'chave de acesso' and (tipo.lower() == 'chave de acesso' or (tipo.lower() == 'certidão' and 'chave de acesso' in titulo.lower())))
        is_planilha = (tipo_label.lower() == 'planilha de cálculos' and tipo in ['Planilha de Cálculos', 'Planilha de Atualização de Cálculos'])
        if is_chave_acesso or is_planilha or tipo == tipo_label:
            if modo == 'chave':
                doc_id = docto.get('id') or docto.get('idDocumento') or docto.get('idDocumentoPai')
                if not doc_id:
                    doc_id = docto.get('idUnicoDocumento')
                if not doc_id:
                    return None
                return obter_codigo_validacao_documento(client, id_processo, doc_id)
            elif modo == 'id':
                return docto.get('idUnicoDocumento') or docto.get('id')
            elif modo == 'anexos':
                id_pai = docto.get('id')
                anexos = [a for a in flat if a.get('idDocumentoPai') == id_pai]
                lista = ', '.join([f"#id:{a.get('idUnicoDocumento')}" for a in anexos])
                return lista
            else:
                return docto

    return None


def resolver_variavel(client: PjeApiClient, id_processo: str, variavel: str) -> Optional[str]:
    """Recebe nomes como '[maisPje:últimaSentença:chave]' ou 'últimaSentença:chave' e retorna valor."""
    v = variavel
    if v.startswith('[') and v.endswith(']'):
        v = v[1:-1]
    parts = v.split(':')
    if parts[0] == 'maisPje':
        parts = parts[1:]
    tipo_token = parts[0]
    modo = 'chave' if (len(parts) > 1 and parts[1] == 'chave') else ('id' if (len(parts) > 1 and parts[1] == 'id') else ('anexos' if (len(parts) > 1 and parts[1] == 'anexos') else 'chave'))

    mapa = {
        'últimaSentença': 'Sentença',
        'últimoDespacho': 'Despacho',
        'últimaDecisão': 'Decisão',
        'últimoAcórdão': 'Acórdão',
        'últimaAta': 'Ata da Audiência',
        'últimaCertidão': 'Certidão',
        'últimaContestação': 'Contestação',
        'últimaManifestação': 'Manifestação',
        'petiçãoInicial': 'Petição Inicial',
        'chaveDeAcesso': 'Chave de Acesso',
        'últimoCálculo': 'Planilha de Cálculos',
        'último': '*'
    }

    tipo_label = mapa.get(tipo_token, None)
    if tipo_label is None:
        tipo_label = tipo_token

    if tipo_label == '*':
        itens = client.timeline(id_processo)
        if not itens:
            return None
        primeiro = itens[0]
        if modo == 'chave':
            return obter_codigo_validacao_documento(client, id_processo, primeiro.get('id'))
        elif modo == 'id':
            return primeiro.get('idUnicoDocumento') or primeiro.get('id')
        elif modo == 'anexos':
            anexos = primeiro.get('anexos') or []
            return ', '.join([f"#id:{a.get('idUnicoDocumento')}" for a in anexos])
        else:
            return primeiro

    return obter_peca_processual_da_timeline(client, id_processo, tipo_label, modo)


def get_all_variables(client: PjeApiClient, id_processo: str) -> Dict[str, Optional[str]]:
    """Resolve the common set of variables exposed by the extension and"""
    result: Dict[str, Optional[str]] = {}

    proc = client.processo_por_id(id_processo)
    partes = client.partes(id_processo) or []

    exequente = None
    executado = None
    if partes:
        for p in partes:
            polo = (p.get('tipoPolo') or '').lower()
            nome = p.get('nome') or p.get('parte') or p.get('nomeParte')
            if not nome:
                continue
            if 'autor' in polo or 'exequente' in polo or ('polo' in polo and 'autor' in polo):
                exequente = exequente or nome
            if 'reu' in polo or 'executado' in polo or 'demandado' in polo:
                executado = executado or nome

    if not exequente:
        exequente = (proc.get('partes') and proc.get('partes')[0].get('nome')) if proc and proc.get('partes') else None
    if not executado:
        if proc and proc.get('partes') and len(proc.get('partes')) > 1:
            executado = proc.get('partes')[1].get('nome')

    result['exequente'] = exequente
    result['executado'] = executado

    calculos = client.calculos(id_processo)
    valor_divida = None
    if calculos:
        if isinstance(calculos, dict):
            if 'valor' in calculos:
                valor_divida = calculos.get('valor')
            elif calculos.get('totalElements') and calculos.get('content'):
                content = calculos.get('content')
                if content:
                    item = content[0]
                    valor_divida = item.get('valor') or item.get('valorExecucao')

    result['valorDivida'] = valor_divida

    result['justicaGratuita'] = proc.get('justicaGratuita') if proc else None
    result['justicaGratuitaData'] = None

    result['transitoJulgado'] = proc.get('dataTransito') or proc.get('transito') or proc.get('transitoEm') if proc else None

    result['custasArbitradas'] = None

    pericias = client.pericias(id_processo)
    audiencia_data = None
    audiencia_hora = None
    if pericias and isinstance(pericias, dict):
        if pericias.get('content'):
            p = pericias.get('content')[0]
            audiencia_data = p.get('dataPrazo') or p.get('data')
    if not audiencia_data and proc:
        audiencia_data = proc.get('audiencia') or proc.get('dataAudiencia')

    result['audiencia:data'] = audiencia_data
    result['audiencia:hora'] = audiencia_hora

    timeline_tokens = [
        'petiçãoInicial', 'últimaContestação', 'últimaManifestação', 'últimaSentença',
        'últimoAcórdão', 'últimoDespacho', 'últimaDecisão', 'últimaAta', 'últimaCertidão', 'últimoCálculo', 'último'
    ]
    for tok in timeline_tokens:
        key_id = f"{tok}:id"
        key_ch = f"{tok}:chave"
        key_an = f"{tok}:anexos"
        result[key_id] = resolver_variavel(client, id_processo, tok + ':id')
        result[key_ch] = resolver_variavel(client, id_processo, tok + ':chave')
        result[key_an] = resolver_variavel(client, id_processo, tok + ':anexos')

    result['chaveDeAcesso:id'] = resolver_variavel(client, id_processo, 'chaveDeAcesso:id')
    result['chaveDeAcesso:chave'] = resolver_variavel(client, id_processo, 'chaveDeAcesso:chave')

    perito = None
    if pericias and isinstance(pericias, dict) and pericias.get('content'):
        p0 = pericias.get('content')[0]
        perito = p0.get('perito') or p0.get('peritoNome') or p0.get('responsavel')
    result['perito'] = perito

    tel = None
    if partes:
        for p in partes:
            nome = p.get('nome')
            if nome and exequente and nome == exequente:
                tel = p.get('telefone') or p.get('telefoneContato') or p.get('contatos')
                break
    result['exequente:telefone'] = tel

    return result


def condensar_conteudo_documento(conteudo: str, tipo_documento: str, id_documento) -> str:
    """Formata o texto de um documento no mesmo padrão do botão "Copiar" do"""
    texto_condensado = re.sub(r'\s{2,}', ' ', conteudo or '')
    return f'Transcrição do(a) {tipo_documento} (ID {id_documento}): \n"{texto_condensado}"'


def _normalizar_texto_verificacao(texto: str) -> str:
    """Normaliza texto para checagem de exceções: lowercase, remove acentos,
    colapsa qualquer whitespace (incl. nbsp/\\xa0) em um único espaço."""
    if not texto:
        return ''
    sem_acento = unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'\s+', ' ', sem_acento.lower()).strip()


PADROES_EXCECAO_LINK_VALIDACAO = (
    'comunique-se por edital',
    'comunique se por edital',
    'comunique-se, por edital',
    'comunique-se por edital,',
    'comunique-se através de edital',
)

PADRAO_CONCOMITANTE = 'de forma concomitante'


def obter_chave_ultimo_despacho_decisao_sentenca(client: PjeApiClient, id_processo: str, tipos: Optional[List[str]] = None, itens_timeline: Optional[List[Dict]] = None, driver = None, incluir_conteudo_condensado: bool = False):
    if tipos is None:
        tipos = ['Sentença', 'Decisão', 'Despacho']

    dados = itens_timeline or client.timeline(id_processo, buscarDocumentos=True, buscarMovimentos=False)
    if not dados:
        return None

    flat = []
    for d in dados:
        flat.append(d)
        if d.get('anexos'):
            for a in d.get('anexos'):
                flat.append(a)

    for docto in flat:
        tipo = (docto.get('tipo') or '').strip()
        if not tipo:
            continue
        if tipo in tipos:
            doc_id = docto.get('id') or docto.get('idDocumento') or docto.get('idUnicoDocumento')
            if not doc_id:
                continue

            try:
                conteudo_original = ''
                try:
                    conteudo_original = obter_texto_documento(client, id_processo, doc_id) or ''
                    conteudo_normalizado = _normalizar_texto_verificacao(conteudo_original)
                    if conteudo_normalizado:
                        if tipo == 'Despacho':
                            tem_concomitante = PADRAO_CONCOMITANTE in conteudo_normalizado
                            tem_edital = any(p in conteudo_normalizado for p in PADROES_EXCECAO_LINK_VALIDACAO)
                            if tem_concomitante and tem_edital:
                                logger.debug('[VARIAVEIS] Despacho com "de forma concomitante" + "comunique-se por edital" - pulando para proximo')
                                continue
                    else:
                        logger.warning('[VARIAVEIS][WARN] Conteudo de %s (doc %s) nao pode ser extraido - checagem de excecao NAO aplicada, prosseguindo com risco', tipo, doc_id)
                except Exception as e_check:
                    logger.warning('[VARIAVEIS][WARN] Erro ao verificar conteudo de %s: %s - prosseguindo', tipo, e_check)

                chave = obter_codigo_validacao_documento(client, id_processo, doc_id)
                if not chave:
                    continue
                base = client.trt_host
                if not base.startswith('http'):
                    base = 'https://' + base
                instancia = getattr(client, 'grau', 1)
                link = f"{base}/pjekz/validacao/{chave}?instancia={instancia}"
                if incluir_conteudo_condensado:
                    conteudo_condensado = condensar_conteudo_documento(conteudo_original, tipo, doc_id) if conteudo_original else None
                    return link, conteudo_condensado
                return link
            except Exception:
                continue

    return (None, None) if incluir_conteudo_condensado else None


def obter_texto_documento(client: PjeApiClient, id_processo: str, id_documento: str) -> Optional[str]:
    """Tenta obter o conteúdo textual/HTML de um documento via API, sem abrir a"""
    def _limpar_texto_ou_html(val: str) -> str:
        if val.lstrip().startswith('<') or '<p' in val[:200] or '<div' in val[:200]:
            clean = re.sub(r'<[^>]+>', ' ', val)
            clean = _html.unescape(clean)
            clean = re.sub(r"\s+", ' ', clean).strip()
            return re.sub(r'\s+([,.;:!?])', r'\1', clean)
        return re.sub(r"\s{2,}", ' ', val).strip()

    def _extrair_de_base64(b64_str: str) -> Optional[str]:
        import base64
        try:
            raw_dec = base64.b64decode(b64_str.strip())
        except Exception:
            return None
        if not raw_dec:
            return None
        if raw_dec.startswith(b'%PDF'):
            try:
                from fluxos.mandado.apoio_fluxos import _extrair_texto_pdf_bytes
                texto_pdf = _extrair_texto_pdf_bytes(raw_dec, log=False)
                if texto_pdf and len(texto_pdf.strip()) >= 10:
                    return texto_pdf.strip()
            except Exception:
                return None
            return None
        try:
            dec_txt = raw_dec.decode('utf-8')
        except UnicodeDecodeError:
            dec_txt = raw_dec.decode('latin-1', errors='replace')
        limpo = _limpar_texto_ou_html(dec_txt)
        return limpo if len(limpo) >= 10 else None

    try:
        dados = client.documento_por_id(id_processo, id_documento, incluirAssinatura=True, incluirAnexos=True)
        if dados:
            candidates = ['conteudo', 'conteudoHtml', 'conteudoTexto', 'texto', 'html', 'previewModeloDocumento']
            for k in candidates:
                v = dados.get(k)
                if v and isinstance(v, str) and v.strip():
                    return _limpar_texto_ou_html(v)
            b64_doc = dados.get('conteudoBase64')
            if b64_doc and isinstance(b64_doc, str) and b64_doc.strip():
                extraido = _extrair_de_base64(b64_doc)
                if extraido:
                    return extraido

        possible_paths = [
            f"/pje-comum-api/api/processos/id/{id_processo}/documentos/id/{id_documento}/conteudo",
            f"/pje-comum-api/api/processos/id/{id_processo}/documentos/id/{id_documento}/conteudoHtml",
            f"/pje-comum-api/api/processos/id/{id_processo}/documento/{id_documento}/conteudo",
            f"/pje-comum-api/api/processos/id/{id_processo}/documentos/{id_documento}/conteudo",
        ]
        for path in possible_paths:
            try:
                url = client._url(path)
                r = client.sess.get(url, timeout=15)
            except Exception:
                r = None
            if not r or not getattr(r, 'ok', False):
                continue

            ctype = (r.headers.get('Content-Type') or '').lower()

            raw_content = getattr(r, 'content', b'') or b''
            if raw_content and (raw_content.startswith(b'%PDF') or 'pdf' in ctype):
                try:
                    from fluxos.mandado.apoio_fluxos import _extrair_texto_pdf_bytes
                    texto_pdf = _extrair_texto_pdf_bytes(raw_content, log=False)
                    if texto_pdf and len(texto_pdf.strip()) >= 10:
                        corpo = re.sub(
                            r'(?:^\s*(?:PJe\s+)?Documento assinado (?:eletronicamente|digitalmente) por[^\n]*\n?)'
                            r'|(?:^\s*https?://pje[^\n]*\n?)'
                            r'|(?:^\s*N[uú]mero do documento[:\s]+\d+[^\n]*\n?)',
                            '', texto_pdf, flags=re.IGNORECASE | re.MULTILINE
                        ).strip()
                        if len(corpo) >= 20:
                            return texto_pdf.strip()
                except Exception:
                    pass

            text_body = None
            try:
                text_body = r.text
            except Exception:
                text_body = None

            if text_body:
                if 'html' in ctype or text_body.lstrip().startswith('<'):
                    return _limpar_texto_ou_html(text_body)
                if 'json' in ctype or text_body.lstrip().startswith('{'):
                    try:
                        j = r.json()
                        if isinstance(j, dict):
                            for k in ['conteudo', 'conteudoHtml', 'conteudoTexto', 'texto', 'previewModeloDocumento']:
                                v = j.get(k)
                                if v and isinstance(v, str) and v.strip():
                                    return _limpar_texto_ou_html(v)
                            for kb64 in ['conteudoBase64', 'arquivo', 'pdf', 'bytes']:
                                vb64 = j.get(kb64)
                                if vb64 and isinstance(vb64, str) and vb64.strip():
                                    extraido = _extrair_de_base64(vb64)
                                    if extraido:
                                        return extraido
                    except Exception:
                        pass

        return None
    except Exception:
        return None


def buscar_atividade_gigs_por_observacao(client: PjeApiClient, id_processo: str, observacao_patterns: List[str], prazo_aberto: bool = True) -> Optional[Dict[str, Any]]:
    """Busca uma atividade GIGS específica por observação."""
    try:
        id_para_busca = id_processo
        if '-' in id_processo:
            id_resolvido = client.id_processo_por_numero(id_processo)
            if id_resolvido:
                id_para_busca = str(id_resolvido)

        atividades = client.atividades_gigs(id_para_busca)
        if not atividades:
            return None

        patterns_lower = [p.lower() for p in observacao_patterns]

        for atividade in atividades:
            status = (atividade.get('statusAtividade') or '').upper()
            observacao = (atividade.get('observacao') or '').lower()

            if prazo_aberto:
                if any(s in status for s in ['VENCID', 'CONCLU', 'CANCELA']):
                    continue

            if observacao and any(pattern in observacao for pattern in patterns_lower):
                return atividade

        return None

    except Exception as e:
        return None


def obter_todas_atividades_gigs_com_observacao(client: PjeApiClient, id_processo: str, observacao_patterns: List[str], prazo_aberto: bool = True) -> List[Dict[str, Any]]:
    """Busca TODAS as atividades GIGS que correspondem aos critérios (versão plural)."""
    atividades = client.atividades_gigs(id_processo)
    if not atividades:
        return []

    patterns_lower = [p.lower() for p in observacao_patterns]
    resultado = []

    for atividade in atividades:
        if prazo_aberto:
            status = (atividade.get('statusAtividade') or '').upper()
            if any(s in status for s in ['VENCID', 'CONCLU', 'CANCELA']):
                continue

        observacao = (atividade.get('observacao') or '').lower()
        if observacao and any(pattern in observacao for pattern in patterns_lower):
            resultado.append(atividade)

    return resultado


if __name__ == '__main__':
    logger.debug('Modulo Fix.variaveis: importe e utilize PjeApiClient + resolver_variavel')


def padrao_liq(client: PjeApiClient, id_processo: str, nome_perito: str = 'ROGERIO') -> Dict[str, bool]:
    """Função simples para extrair dados de liquidação via API PJe."""
    resultado = {
        'apenas_uma_com_advogado': False,
        'tem_perito': False
    }

    try:
        pericias = client.pericias(id_processo)
        if pericias:
            pericias_list = []
            if isinstance(pericias, dict):
                pericias_list = pericias.get('content') or pericias.get('resultado') or pericias.get('pericias') or []
            elif isinstance(pericias, list):
                pericias_list = pericias

            for pericia in pericias_list:
                nome_perito_api = (
                    pericia.get('nomePerito') or
                    pericia.get('perito') or
                    pericia.get('responsavel') or
                    ''
                )

                if nome_perito.upper() in nome_perito_api.upper():
                    resultado['tem_perito'] = True
                    break

        partes = client.partes(id_processo)
        if partes:
            reclamadas_com_advogado = 0

            for parte in partes:
                polo = (parte.get('tipoPolo') or '').upper()

                eh_reclamada = any(s in polo for s in ['RECLAMADO', 'PASSIVO', 'REU', 'EXECUTADO'])

                if eh_reclamada:
                    tem_advogado = bool(
                        parte.get('representante') or
                        parte.get('procuradores') or
                        parte.get('advogado') or
                        parte.get('nomeAdvogado')
                    )

                    if tem_advogado:
                        reclamadas_com_advogado += 1

            resultado['apenas_uma_com_advogado'] = (reclamadas_com_advogado == 1)

        return resultado

    except Exception as e:
        resultado['erro'] = str(e)
        return resultado


def verificar_bndt(client: PjeApiClient, id_processo: str) -> Dict[str, Any]:
    """Verifica se há partes cadastradas no BNDT e retorna informações formatadas."""
    resultado = {
        'tem_partes': False,
        'quantidade': 0,
        'partes': [],
        'mensagem': ''
    }

    try:
        partes_bndt = client.debitos_trabalhistas_bndt(id_processo)

        if partes_bndt is None:
            resultado['erro'] = 'Erro ao consultar API BNDT'
            resultado['mensagem'] = 'Erro ao consultar BNDT'
            return resultado

        if len(partes_bndt) > 0:
            resultado['tem_partes'] = True
            resultado['quantidade'] = len(partes_bndt)
            resultado['partes'] = [parte.get('nomeParte', 'N/A') for parte in partes_bndt]

            mensagem = 'Partes cadastradas no BNDT:\n\n'
            for parte in partes_bndt:
                nome = parte.get('nomeParte', 'N/A')
                mensagem += f'{nome}\n'

            resultado['mensagem'] = mensagem.strip()
        else:
            resultado['mensagem'] = 'Sem partes cadastradas no BNDT.'

        return resultado

    except Exception as e:
        resultado['erro'] = str(e)
        resultado['mensagem'] = f'Erro ao verificar BNDT: {e}'
        return resultado


"""
Exemplo de uso das funções BNDT:

# 1. Uso básico com Selenium WebDriver
from Fix.variaveis import session_from_driver, PjeApiClient, verificar_bndt

# Assumindo que você já tem um driver autenticado no PJe
sess, trt = session_from_driver(driver)
client = PjeApiClient(sess, trt)

# Verificar BNDT de um processo
resultado = verificar_bndt(client, id_processo='1234567')

if resultado['tem_partes']:
    print(f"✅ {resultado['quantidade']} parte(s) encontrada(s) no BNDT:")
    for nome in resultado['partes']:
        print(f"   - {nome}")
    print(f"\nMensagem completa:\n{resultado['mensagem']}")
else:
    print("❌ Sem partes cadastradas no BNDT")

# 2. Uso direto do método da API
partes_bndt = client.debitos_trabalhistas_bndt('1234567')
if partes_bndt:
    for parte in partes_bndt:
        print(f"Parte: {parte.get('nomeParte')}")
        # Acessar outros campos retornados pela API
        print(f"  CPF/CNPJ: {parte.get('cpfCnpj', 'N/A')}")
        print(f"  Valor: {parte.get('valorDevido', 'N/A')}")
else:
    print("Nenhuma parte no BNDT ou erro na consulta")

# 3. Integração em fluxo de trabalho
def processar_com_verificacao_bndt(driver, id_processo):
    sess, trt = session_from_driver(driver)
    client = PjeApiClient(sess, trt)
    
    resultado_bndt = verificar_bndt(client, id_processo)
    
    if resultado_bndt.get('erro'):
        print(f"Erro ao consultar BNDT: {resultado_bndt['erro']}")
        return False
    
    if resultado_bndt['tem_partes']:
        # Executar ação específica se há partes no BNDT
        print("⚠️ Processo possui partes no BNDT - aplicando procedimento especial")
        # ... seu código aqui
        return True
    else:
        print("✓ Processo sem partes no BNDT - seguindo fluxo normal")
        return False
"""


def obter_domicilio_eletronico_parte(client: PjeApiClient, id_parte: str, verbose: bool = False) -> Optional[bool]:
    """Helper simplificado para verificar domicílio eletrônico de uma parte."""
    resultado = client.domicilio_eletronico(id_parte)

    if verbose:
        if resultado is True:
            logger.debug("[VARIAVEIS] Parte %s: Domicilio Eletronico SIM", id_parte)
        elif resultado is False:
            logger.debug("[VARIAVEIS] Parte %s: Domicilio Eletronico NAO", id_parte)
        else:
            logger.debug("[VARIAVEIS] Parte %s: Erro ao consultar domicilio", id_parte)

    return resultado


def verificar_domicilio_eletronico_partes(client: PjeApiClient, id_processo: str) -> Dict[str, Any]:
    """Verifica domicílio eletrônico para todas as partes de um processo."""
    resultado = {
        'total_partes': 0,
        'habilitadas': 0,
        'nao_habilitadas': 0,
        'erros': 0,
        'partes': []
    }

    try:
        partes = client.partes(id_processo)
        if not partes:
            resultado['mensagem'] = 'Erro ao obter partes do processo'
            return resultado

        resultado['total_partes'] = len(partes)

        for parte in partes:
            id_parte = parte.get('id') or parte.get('idParte')
            nome_parte = parte.get('nome') or parte.get('nomeParte') or 'N/A'

            if not id_parte:
                continue

            domicilio = client.domicilio_eletronico(str(id_parte))

            if domicilio is True:
                status_texto = 'SIM'
                resultado['habilitadas'] += 1
            elif domicilio is False:
                status_texto = 'NÃO'
                resultado['nao_habilitadas'] += 1
            else:
                status_texto = 'ERRO'
                resultado['erros'] += 1

            resultado['partes'].append({
                'id': str(id_parte),
                'nome': nome_parte,
                'domicilio': domicilio,
                'status_texto': status_texto
            })

        return resultado

    except Exception as e:
        resultado['erro'] = str(e)
        resultado['mensagem'] = f'Erro ao verificar domicílios: {e}'
        return resultado


def _erro_gateway(tipo: str, mensagem: str, path: str, status: Optional[int] = None, method: str = 'GET') -> Dict[str, Any]:
    return {
        'ok': False,
        'status': status,
        'data': None,
        'error': {'type': tipo, 'message': mensagem, 'method': method.upper(), 'path': path, 'status': status},
    }


def _extrair_itens_pagina(payload: Any, pagina_atual: int, tamanho_pagina: int) -> Tuple[List[Any], bool]:
    if isinstance(payload, list):
        return payload, len(payload) >= tamanho_pagina
    if not isinstance(payload, dict):
        return [], False
    itens = None
    for chave in ('items', 'itens', 'content', 'resultados', 'resultado', 'dados', 'data'):
        if payload.get(chave) is not None:
            itens = payload.get(chave)
            break
    if not isinstance(itens, list):
        itens = []
    for k_tot in ('qtdPaginas', 'totalPaginas', 'totalPages'):
        tp = payload.get(k_tot)
        if isinstance(tp, int):
            return itens, pagina_atual < tp
    ultima = payload.get('ultima')
    if isinstance(ultima, bool):
        return itens, not ultima
    return itens, len(itens) >= tamanho_pagina


def buscar_todas_paginas(
    client: PjeApiClient,
    path: str,
    *,
    params_base: Optional[Dict[str, Any]] = None,
    page_param: str = 'pagina',
    size_param: str = 'tamanhoPagina',
    pagina_inicial: int = 1,
    tamanho_pagina: int = 100,
    limite_paginas: int = 100,
    timeout: int = 15,
    method: str = 'GET',
    json_base: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Pagina automaticamente endpoints REST do PJe (GET, POST ou PATCH) até esgotar."""
    if limite_paginas < 1:
        return _erro_gateway('pagination_error', 'limite_paginas deve ser >= 1', path, method=method)

    itens_total: List[Any] = []
    pagina_atual = pagina_inicial
    metodo = method.upper()

    for _ in range(limite_paginas):
        if metodo == 'GET':
            params = dict(params_base or {})
            params[page_param] = pagina_atual
            params[size_param] = tamanho_pagina
            resposta = client.gateway_get(path, params=params, timeout=timeout)
        else:
            body = dict(json_base or {})
            body[page_param] = pagina_atual
            body[size_param] = tamanho_pagina
            resposta = client.request_gateway(metodo, path, params=params_base, json_data=body, timeout=timeout)

        if not resposta.get('ok'):
            erro = resposta.get('error') or {}
            return _erro_gateway(
                erro.get('type') or 'http_error',
                erro.get('message') or f'Falha na pagina {pagina_atual}',
                path,
                resposta.get('status'),
                method=metodo,
            )

        itens_pagina, tem_mais = _extrair_itens_pagina(
            resposta.get('data'), pagina_atual=pagina_atual, tamanho_pagina=tamanho_pagina
        )
        itens_total.extend(itens_pagina)
        if not tem_mais:
            return {'ok': True, 'status': resposta.get('status'), 'data': itens_total, 'error': None}
        pagina_atual += 1

    return _erro_gateway('pagination_limit', f'Limite de paginas atingido: {limite_paginas}', path, method=metodo)

