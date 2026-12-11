import logging

logger = logging.getLogger(__name__)

"""
SISB Relatorios - Formatacao e conteudo
"""


def _fmt_brl(valor):
    return f"R$ {float(valor or 0.0):,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.')


def gerar_relatorio_bloqueios_processados(dados_bloqueios, log=True, tipo_fluxo='POSITIVO'):
    """Gera o relatorio formatado dos bloqueios processados agrupados por executado e banco."""
    try:
        if not dados_bloqueios or not dados_bloqueios.get('executados'):
            return "Nenhum bloqueio processado encontrado."

        pStyle = 'class="corpo" style="font-size:12pt;line-height:1.5;margin-left:0 !important;text-align:justify !important;text-indent:4.5cm;"'
        relatorio_html = ''
        eh_desbloqueio = str(tipo_fluxo or '').upper() == 'DESBLOQUEIO'

        # 1. Lista consolidada de todas as ordens com bloqueio efetivo no processo
        ordens_bloq = dados_bloqueios.get('ordens_com_bloqueio') or []
        if not ordens_bloq:
            vistos = set()
            for dados_exec in dados_bloqueios['executados'].values():
                for p in (dados_exec.get('protocolos') or []):
                    num = p.get('numero', 'N/A') if isinstance(p, dict) else str(p)
                    if num and num not in vistos:
                        vistos.add(num)
                        ordens_bloq.append({'protocolo': num})
        if ordens_bloq:
            relatorio_html += f'<p {pStyle}><strong>Ordens com bloqueio efetivo ({len(ordens_bloq)}):</strong></p>'
            for item in ordens_bloq:
                if isinstance(item, dict):
                    num = item.get('protocolo') or item.get('numero') or 'N/A'
                    sid = item.get('id_serie')
                    val = item.get('valor')
                    serie_txt = f" (série {sid})" if sid else ""
                    val_txt = f": {_fmt_brl(val)}" if val is not None else ""
                    relatorio_html += f'<p {pStyle}>- Protocolo {num}{serie_txt}{val_txt}</p>'
                else:
                    relatorio_html += f'<p {pStyle}>- Protocolo {item}</p>'

        # 2. Discriminacao por parte com bancos e total da parte
        for _, dados_exec in dados_bloqueios['executados'].items():
            nome = dados_exec['nome']
            documento = dados_exec.get('documento', '')
            protocolos = dados_exec['protocolos']
            total_executado = dados_exec['total']
            bancos_detalhe = dados_exec.get('bancos_detalhe') or {}

            if not isinstance(protocolos, list):
                protocolos = [protocolos] if protocolos else []

            doc_str = f" - {documento}" if documento else ""
            relatorio_html += f'<p {pStyle}><strong>Executado: {nome}{doc_str}</strong></p>'

            if bancos_detalhe:
                for nome_banco, val_banco in sorted(bancos_detalhe.items(), key=lambda kv: (-kv[1], kv[0])):
                    relatorio_html += f'<p {pStyle}>- {nome_banco}: {_fmt_brl(val_banco)}</p>'
            else:
                for protocolo in protocolos:
                    try:
                        if isinstance(protocolo, dict):
                            numero_prot = protocolo.get('numero', 'N/A')
                            valor_format = protocolo.get('valor_formatado', 'R$ 0,00')
                        else:
                            numero_prot = str(protocolo)
                            valor_format = 'R$ 0,00'

                        relatorio_html += f'<p {pStyle}>Protocolo {numero_prot} - Valor: {valor_format}</p>'
                    except Exception as e_prot:
                        if log:
                            logger.error(f"[SISBAJUD]  Erro ao processar protocolo: {e_prot}")
                        continue

            total_format = _fmt_brl(total_executado)
            total_label = 'Total desbloqueado do executado' if eh_desbloqueio else 'Total bloqueado do executado'
            relatorio_html += f'<p {pStyle}><strong>{total_label}: {total_format}</strong></p>'

            bancos_001 = dados_exec.get('bancos_001', [])
            if bancos_001:
                bancos_str = ", ".join(bancos_001)
                relatorio_html += f'<p {pStyle}>Foram registrados bloqueios de 0,01 no banco ({bancos_str}) que podem indicar investimentos localizados nesta instituição.</p>'

        total_geral_format = _fmt_brl(dados_bloqueios['total_geral'])
        if eh_desbloqueio:
            relatorio_html += f'<p {pStyle}><strong>Total efetivamente desbloqueado: {total_geral_format}</strong></p>'
            relatorio_html += f'<p {pStyle}>Considerando as regras sobre bloqueios irrisorios, as quantias localizadas foram <strong>DESBLOQUEADAS</strong>, acao que sera efetivada em ate 48h uteis.</p>'
        else:
            relatorio_html += f'<p {pStyle}><strong>Total efetivamente transferido a conta judicial do processo: {total_geral_format}</strong></p>'
            relatorio_html += f'<p {pStyle}>Considerando os bloqueios realizados, as quantias localizadas foram <strong>TRANSFERIDAS</strong> a conta judicial do processo, acao que sera efetivada em ate 48h uteis.</p>'

        if dados_bloqueios.get('ordens_com_erro_bloqueio'):
            if log:
                logger.error(f"[SISBAJUD] Adicionando {len(dados_bloqueios['ordens_com_erro_bloqueio'])} ordens com erro ao relatorio DETALHADO")
            relatorio_html += f'<p {pStyle}><strong><u>ORDENS COM ERRO DE BLOQUEIO:</u></strong></p>'
            for ordem_erro in dados_bloqueios['ordens_com_erro_bloqueio']:
                prot = ordem_erro.get('protocolo', 'N/A')
                val_esp = ordem_erro.get('valor_esperado', 0.0)
                val_esp_fmt = f"R$ {val_esp:,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.')
                relatorio_html += f'<p {pStyle}>Protocolo {prot}: Bloqueio esperado de {val_esp_fmt} esta <strong>INDISPONIVEL</strong> para transferencia.</p>'

            relatorio_html += f'<p {pStyle}>As ordens acima, com erro de processamento, serao alvo de oficio ao suporte do SISBAJUD para esclarecimentos, caso os valores nao estejam disponiveis em ate 10 dias.</p>'

        return relatorio_html

    except Exception as e:
        if log:
            logger.error(f"[SISBAJUD]  Erro ao gerar relatorio de bloqueios: {e}")
        return "Erro ao gerar relatorio dos bloqueios processados."


def gerar_relatorio_bloqueios_conciso(dados_bloqueios, log=True, series_validas=None, tipo_fluxo='POSITIVO'):
    """Gera versao reduzida do relatorio de bloqueios para o marcador '--' do ato_bloq (xsparcial)."""
    try:
        if not dados_bloqueios or not dados_bloqueios.get('executados'):
            return ""

        pStyle = 'class="corpo" style="font-size:12pt;line-height:1.5;margin-left:0 !important;text-align:justify !important;text-indent:4.5cm;"'
        relatorio_html = ''
        eh_desbloqueio = str(tipo_fluxo or '').upper() == 'DESBLOQUEIO'

        if series_validas:
            relatorio_html += f'<p {pStyle}><strong>Relatório de séries executadas:</strong></p>'
            for serie in series_validas:
                numero_serie = serie.get('id_serie', 'N/A')
                total_bloq_txt = serie.get('valor_bloqueado_text', '')
                if total_bloq_txt and total_bloq_txt != 'R$ 0,00':
                    valor_str = total_bloq_txt
                else:
                    valor_str = _fmt_brl(serie.get('valor_bloqueado', 0.0))
                relatorio_html += f'<p {pStyle}>Série {numero_serie} — Total bloqueado: {valor_str}</p>'

        relatorio_html += f'<p {pStyle}><strong>Discriminação por parte:</strong></p>'

        for _, dados_exec in dados_bloqueios['executados'].items():
            nome = dados_exec['nome']
            documento = dados_exec.get('documento', '')
            total_executado = dados_exec['total']
            bancos_detalhe = dados_exec.get('bancos_detalhe') or {}

            doc_str = f" ({documento})" if documento else ""
            relatorio_html += f'<p {pStyle}><strong>{nome}{doc_str}:</strong></p>'

            if bancos_detalhe:
                for nome_banco, val_banco in sorted(bancos_detalhe.items(), key=lambda kv: (-kv[1], kv[0])):
                    relatorio_html += f'<p {pStyle}>{nome_banco} — {_fmt_brl(val_banco)}</p>'
            else:
                protocolos = dados_exec.get('protocolos') or []
                if not isinstance(protocolos, list):
                    protocolos = [protocolos]
                nums = [p.get('numero', 'N/A') if isinstance(p, dict) else str(p) for p in protocolos]
                if nums:
                    relatorio_html += f'<p {pStyle}>Protocolos: {", ".join(nums)}</p>'

            total_parte_label = 'Total desbloqueado da parte' if eh_desbloqueio else 'Total bloqueado da parte'
            relatorio_html += f'<p {pStyle}><strong>{total_parte_label}: {_fmt_brl(total_executado)}</strong></p>'

            bancos_001 = dados_exec.get('bancos_001', [])
            if bancos_001:
                bancos_str = ", ".join(bancos_001)
                relatorio_html += f'<p {pStyle}>Foram registrados bloqueios de 0,01 no banco ({bancos_str}) que podem indicar investimentos localizados nesta instituição.</p>'

        total_geral_fmt = _fmt_brl(dados_bloqueios.get('total_geral', 0.0))
        if eh_desbloqueio:
            relatorio_html += f'<p {pStyle}><strong>Total efetivamente desbloqueado: {total_geral_fmt}</strong></p>'
        else:
            relatorio_html += (
                f'<p {pStyle}><strong>Total efetivamente transferido à conta judicial do processo '
                f'(00001 - BCO DO BRASIL S.A., ag. 5905, Crédito Geral): {total_geral_fmt}</strong></p>'
            )

        if dados_bloqueios.get('ordens_com_erro_bloqueio'):
            if log:
                logger.error(f"[SISBAJUD] Adicionando {len(dados_bloqueios['ordens_com_erro_bloqueio'])} ordens com erro ao relatorio")
            relatorio_html += f'<p {pStyle}><strong><u>ORDENS COM ERRO DE BLOQUEIO:</u></strong></p>'
            for ordem_erro in dados_bloqueios['ordens_com_erro_bloqueio']:
                prot = ordem_erro.get('protocolo', 'N/A')
                val_esp_fmt = _fmt_brl(ordem_erro.get('valor_esperado', 0.0))
                relatorio_html += f'<p {pStyle}>Protocolo {prot}: Bloqueio esperado de {val_esp_fmt} esta <strong>INDISPONIVEL</strong> para transferencia.</p>'

            relatorio_html += f'<p {pStyle}>As ordens acima, com erro de processamento, serao alvo de oficio ao suporte do SISBAJUD para esclarecimentos, caso os valores nao estejam disponiveis em ate 10 dias.</p>'

        return relatorio_html

    except Exception as e:
        if log:
            logger.error(f"[SISBAJUD]  Erro ao gerar relatorio conciso: {e}")
        return ""