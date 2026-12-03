"""Comprovante de evento (cancelamento, carta de correcao, manifestacao etc.)."""
from __future__ import annotations

import re
from datetime import datetime

from reportlab.lib.colors import Color

from .render_nfse import Doc, X0, W, PH, LAB
from .utils import (t, chave, cnpj_cpf, dt_br, info_chave, only_digits, MODELOS, T_EVENTO,
                    UF_COD, leaves)

LABELS = {
    "descEvento": "Descrição do evento", "nProt": "Protocolo do documento",
    "xJust": "Justificativa", "xCorrecao": "Correção", "xCondUso": "Condições de uso",
    "chNFeRef": "Chave substituta", "cOrgaoAutor": "Órgão autor", "tpAutor": "Tipo de autor",
    "verAplic": "Versão do aplicativo", "xDesc": "Descrição", "cMotivo": "Código do motivo",
    "xMotivo": "Motivo", "chSubstituta": "Chave substituta", "CNPJAutor": "CNPJ do autor",
    "CPFAutor": "CPF do autor",
}


def render_evento(c, root, opts, cancelada=False):
    nfse = root.find(".//chNFSe") is not None
    inf = root.find(".//evento/infEvento")
    if inf is None:
        inf = root.find(".//infEvento")
    ret = root.find(".//retEvento/infEvento")

    if nfse:
        ch = t(root, ".//chNFSe")
        tp = ""
        ped = root.find(".//infPedReg")
        det = None
        if ped is not None:
            for el in ped:
                if re.match(r"^e\d{6}$", el.tag):
                    tp, det = el.tag[1:], el
        tipo_doc = "NFS-e"
    else:
        ch = t(inf, "chNFe")
        tp = t(inf, "tpEvento")
        det = inf.find("detEvento")
        tipo_doc = MODELOS.get(info_chave(ch).get("mod", ""), "NF-e")
    nome_ev = T_EVENTO.get(tp, t(det, "descEvento") or t(det, "xDesc") or tp)
    ic = info_chave(ch)

    def header(pen, first):
        y = 8
        pen.text(X0, y + 5, "COMPROVANTE DE EVENTO", 13, True)
        pen.text(X0, y + 10.5, f"{nome_ev.upper()} - {tipo_doc}", 9.5, True,
                 color=Color(0.6, 0.1, 0.1) if tp in ("110111", "110112", "101101", "105102") else None)
        pen.text(X0, y + 14.5, f"Código do evento: {tp}", 7, color=LAB)
        if len(only_digits(ch)) == 44:
            pen.barcode128(X0 + W - 92, y, 92, 10, only_digits(ch))
            pen.text(X0 + W - 46, y + 13.5, chave(ch), 7.5, True, "center")
        return y + 21

    def footer(pen, page):
        pen.text(X0, PH - 6, f"Impresso em {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}", 5.5,
                 color=LAB)
        pen.text(X0 + W, PH - 6, "Gerador DANFE", 5.5, align="right", color=LAB)

    d = Doc(c, header, footer, "")
    d.new_page(first=True)

    d.section(f"DOCUMENTO VINCULADO ({tipo_doc})")
    d.row([("Chave de acesso", chave(ch) if not nfse else ch, 4, True)])
    if ic:
        d.row([("Modelo", f"{ic['mod']} - {MODELOS.get(ic['mod'], '')}", 1),
               ("Série", ic["serie"], 1), ("Número", ic["numero"], 1),
               ("Ano/Mês de emissão", ic["aamm"], 1)])
        d.row([("CNPJ do emitente", cnpj_cpf(ic["cnpj"]), 2), ("UF", ic["uf"], 1),
               ("Tipo de emissão", ic["tpEmis"], 1)])

    d.section("DADOS DO EVENTO")
    autor = t(inf, "CNPJ") or t(inf, "CPF") or t(root, ".//CNPJAutor") or t(root, ".//CPFAutor")
    d.row([("Tipo de evento", f"{tp} - {nome_ev}", 2),
           ("Sequência", t(inf, "nSeqEvento") or t(root, ".//nPedRegEvento") or "1", 1),
           ("Versão", t(inf, "verEvento") or root.get("versao", ""), 1)])
    org = t(inf, "cOrgao")
    d.row([("Autor do evento", cnpj_cpf(autor), 2),
           ("Órgão", f"{org} - {UF_COD.get(org, '')}" if org else "-", 1),
           ("Ambiente", {"1": "Produção", "2": "Homologação"}.get(t(inf, "tpAmb"), t(inf, "tpAmb")), 1)])
    d.row([("Data e hora do evento", dt_br(t(inf, "dhEvento") or t(root, ".//dhEvento")), 2),
           ("Identificador", (inf.get("Id", "") if inf is not None else ""), 2)])

    if det is not None:
        d.section("DETALHES DO EVENTO")
        for k, v in leaves(det):
            lab = LABELS.get(k.split("/")[-1], k)
            if k.endswith("xCondUso"):
                d.row([(lab, v, 4)])
                continue
            if k.endswith("nProt") or k.endswith("descEvento"):
                d.row([(lab, v, 4, k.endswith("nProt"))])
            else:
                d.row([(lab, v, 4)])

    d.section("RETORNO / REGISTRO")
    if ret is not None:
        d.row([("Situação", f"{t(ret, 'cStat')} - {t(ret, 'xMotivo')}", 2, True),
               ("Protocolo do evento", t(ret, "nProt"), 1, True),
               ("Data de registro", dt_br(t(ret, "dhRegEvento")), 1)])
        if t(ret, "CNPJDest") or t(ret, "emailDest"):
            d.row([("Destinatário", cnpj_cpf(t(ret, "CNPJDest") or t(ret, "CPFDest")), 2),
                   ("E-mail", t(ret, "emailDest"), 2)])
    else:
        extra = [(k, v) for k, v in leaves(root) if k.split("/")[-1] in
                 ("nProt", "dhProc", "dhRegEvento", "cStat", "xMotivo", "nDFe", "verAplic")]
        if extra:
            for k, v in extra:
                d.row([(LABELS.get(k.split("/")[-1], k.split("/")[-1]), v, 4)])
        else:
            d.note("XML sem grupo de retorno (protocolo) do evento.")
    footer(d.pen, d.page)
    c.showPage()
    return d.page
