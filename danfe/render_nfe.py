"""DANFE da NF-e (modelo 55) - leiaute retrato A4 conforme MOC Anexo II."""
from __future__ import annotations

import os
from datetime import datetime

from reportlab.lib.colors import Color
from reportlab.lib.units import mm

from .base import Pen, wrap, F, GRAY
from .fiscal import aliq_totals, color_map, item_aliq
from .parser import find_infnfe
from .utils import (t, f, money, num_flex, cnpj_cpf, cep, fone, chave, nnf, date_br,
                    time_br, dt_br, MOD_FRETE, T_PAG, only_digits)

PW, PH = 210.0, 297.0
X0, W = 5.0, 200.0
FOOT = 4.0
TITLE_H = 3.6
LH_DESC = 2.45      # altura de linha da descricao (6pt)
LH_DET = 2.15       # altura de linha dos detalhes (5.2pt)
LH_INFO = 2.55      # dados adicionais

COLS = [  # (titulo, largura, alinhamento)
    ("CÓDIGO PRODUTO", 15, "left"), ("DESCRIÇÃO DO PRODUTO / SERVIÇO", 52, "left"),
    ("NCM/SH", 12, "center"), ("O/CST", 8, "center"), ("CFOP", 8, "center"),
    ("UN", 7, "center"), ("QUANT.", 13, "right"), ("VALOR UNIT.", 14, "right"),
    ("VALOR TOTAL", 14, "right"), ("VALOR DESC.", 11, "right"),
    ("B.CÁLC. ICMS", 13, "right"), ("VALOR ICMS", 11, "right"),
    ("VALOR IPI", 10, "right"), ("ALÍQ. ICMS", 6, "right"), ("ALÍQ. IPI", 6, "right"),
]


def _join(*parts, sep=" "):
    return sep.join(p for p in parts if p)


# ====================================================================== dados

def _item(det, crt, detalhar):
    p = det.find("prod")
    imp = det.find("imposto")
    icms_grp = None
    icms = imp.find("ICMS") if imp is not None else None
    if icms is not None and len(icms):
        icms_grp = icms[0]
    ipi = imp.find("IPI/IPITrib") if imp is not None else None
    orig = t(icms_grp, "orig")
    cst = t(icms_grp, "CST") or t(icms_grp, "CSOSN")
    if crt in ("1", "4") and t(icms_grp, "CSOSN"):
        cst = t(icms_grp, "CSOSN")

    dets = []
    if detalhar:
        if t(p, "cEAN") and t(p, "cEAN").upper() != "SEM GTIN":
            dets.append(f"EAN: {t(p, 'cEAN')}")
        for tag, lab in (("CEST", "CEST"), ("cBenef", "cBenef"), ("EXTIPI", "EX TIPI"),
                         ("nFCI", "FCI"), ("xPed", "Pedido"), ("nItemPed", "Item ped.")):
            if t(p, tag):
                dets.append(f"{lab}: {t(p, tag)}")
        for r in p.findall("rastro"):
            dets.append(_join(f"Lote: {t(r, 'nLote')}", f"Qtd: {num_flex(t(r, 'qLote'), 0, 3)}",
                              f"Fab: {date_br(t(r, 'dFab'))}", f"Val: {date_br(t(r, 'dVal'))}"))
        med = p.find("med")
        if med is not None:
            dets.append(_join(f"ANVISA: {t(med, 'cProdANVISA')}",
                              f"PMC: R$ {money(t(med, 'vPMC'))}" if t(med, "vPMC") else ""))
        comb = p.find("comb")
        if comb is not None:
            dets.append(_join(f"ANP: {t(comb, 'cProdANP')} {t(comb, 'descANP')}",
                              f"UF cons.: {t(comb, 'UFCons')}" if t(comb, "UFCons") else ""))
        veic = p.find("veicProd")
        if veic is not None:
            dets.append(_join(f"Chassi: {t(veic, 'chassi')}", f"Cor: {t(veic, 'xCor')}",
                              f"Ano: {t(veic, 'anoMod')}/{t(veic, 'anoFab')}"))
        for tag, lab in (("vFrete", "Frete"), ("vSeg", "Seguro"), ("vOutro", "Outras")):
            if f(p, tag):
                dets.append(f"{lab}: R$ {money(t(p, tag))}")
        if icms_grp is not None:
            if f(icms_grp, "vICMSST") or f(icms_grp, "vBCST"):
                dets.append(f"BC ST: {money(t(icms_grp, 'vBCST'))} ICMS ST "
                            f"{money(t(icms_grp, 'pICMSST'))}%: {money(t(icms_grp, 'vICMSST'))}")
            if f(icms_grp, "vFCP") or f(icms_grp, "vFCPST"):
                dets.append(_join(f"FCP: {money(t(icms_grp, 'vFCP'))}" if f(icms_grp, "vFCP") else "",
                                  f"FCP ST: {money(t(icms_grp, 'vFCPST'))}" if f(icms_grp, "vFCPST") else ""))
            if f(icms_grp, "vICMSDeson"):
                dets.append(f"ICMS desonerado: {money(t(icms_grp, 'vICMSDeson'))} "
                            f"(mot. {t(icms_grp, 'motDesICMS')})")
            if f(icms_grp, "pRedBC"):
                dets.append(f"Red. BC ICMS: {money(t(icms_grp, 'pRedBC'))}%")
            if f(icms_grp, "vCredICMSSN"):
                dets.append(f"Cred. ICMS SN {money(t(icms_grp, 'pCredSN'))}%: "
                            f"{money(t(icms_grp, 'vCredICMSSN'))}")
        if imp is not None:
            ufd = imp.find("ICMSUFDest")
            if ufd is not None:
                dets.append(f"DIFAL: UF dest. {money(t(ufd, 'vICMSUFDest'))} "
                            f"UF rem. {money(t(ufd, 'vICMSUFRemet'))} FCP {money(t(ufd, 'vFCPUFDest'))}")
            pis = imp.find("PIS")
            cof = imp.find("COFINS")
            pg = pis[0] if pis is not None and len(pis) else None
            cg = cof[0] if cof is not None and len(cof) else None
            if pg is not None or cg is not None:
                dets.append(_join(
                    f"PIS CST {t(pg, 'CST')} BC {money(t(pg, 'vBC'))} {money(t(pg, 'pPIS'))}% "
                    f"{money(t(pg, 'vPIS'))}" if pg is not None else "",
                    f"| COFINS CST {t(cg, 'CST')} BC {money(t(cg, 'vBC'))} "
                    f"{money(t(cg, 'pCOFINS'))}% {money(t(cg, 'vCOFINS'))}" if cg is not None else ""))
            ibs = imp.find("IBSCBS")
            if ibs is not None:
                g = ibs.find("gIBSCBS")
                txt = f"IBS/CBS CST {t(ibs, 'CST')} cClassTrib {t(ibs, 'cClassTrib')}"
                if g is not None:
                    txt += (f" BC {money(t(g, 'vBC'))} | IBS UF {num_flex(t(g, 'gIBSUF/pIBSUF'), 2, 4)}% "
                            f"{money(t(g, 'gIBSUF/vIBSUF'))} | IBS Mun {num_flex(t(g, 'gIBSMun/pIBSMun'), 2, 4)}% "
                            f"{money(t(g, 'gIBSMun/vIBSMun'))} | CBS {num_flex(t(g, 'gCBS/pCBS'), 2, 4)}% "
                            f"{money(t(g, 'gCBS/vCBS'))}")
                dets.append(txt)
            is_ = imp.find("IS")
            if is_ is not None:
                dets.append(f"IS CST {t(is_, 'CSTIS')} BC {money(t(is_, 'vBCIS'))} "
                            f"{money(t(is_, 'pIS'))}% {money(t(is_, 'vIS'))}")
            iss = imp.find("ISSQN")
            if iss is not None:
                dets.append(f"ISSQN BC {money(t(iss, 'vBC'))} {money(t(iss, 'vAliq'))}% "
                            f"{money(t(iss, 'vISSQN'))} LC116: {t(iss, 'cListServ')}")

    return {
        "aliq": item_aliq(det),
        "cod": t(p, "cProd"),
        "desc": t(p, "xProd"),
        "adic": t(det, "infAdProd"),
        "dets": dets,
        "ncm": t(p, "NCM"),
        "cst": f"{orig}{cst}",
        "cfop": t(p, "CFOP"),
        "un": t(p, "uCom"),
        "qtd": money(t(p, "qCom"), 4),
        "vun": num_flex(t(p, "vUnCom"), 2, 4),
        "vtot": money(t(p, "vProd")),
        "vdesc": money(t(p, "vDesc") or "0"),
        "bc": money(t(icms_grp, "vBC") or "0"),
        "vicms": money(t(icms_grp, "vICMS") or "0"),
        "vipi": money(t(ipi, "vIPI") or "0"),
        "picms": money(t(icms_grp, "pICMS") or "0"),
        "pipi": money(t(ipi, "pIPI") or "0"),
    }


def _item_layout(it):
    wdesc = COLS[1][1] - 1.2
    main = wrap(it["desc"], F, 6, wdesc)
    det_txt = " | ".join(x for x in ([it["adic"]] + it["dets"]) if x)
    det = wrap(det_txt, F, 5.2, wdesc) if det_txt else []
    cod = wrap(it["cod"], F, 6, COLS[0][1] - 1.2)
    h_desc = len(main) * LH_DESC + len(det) * LH_DET
    h = max(h_desc, len(cod) * LH_DESC) + 1.2
    it["_main"], it["_det"], it["_cod"], it["_h"] = main, det, cod, h
    return it


def _info_text(inf, root):
    parts = []
    ad = inf.find("infAdic")
    if t(ad, "infCpl"):
        parts.append(t(ad, "infCpl"))
    for o in (ad.findall("obsCont") if ad is not None else []):
        parts.append(f"{o.get('xCampo', '')}: {t(o, 'xTexto')}")
    refs = []
    for r in inf.findall("ide/NFref"):
        if t(r, "refNFe"):
            refs.append(f"NF-e {chave(t(r, 'refNFe'))}")
        elif t(r, "refNFeSig"):
            refs.append(f"NF-e {chave(t(r, 'refNFeSig'))}")
        elif t(r, "refCTe"):
            refs.append(f"CT-e {chave(t(r, 'refCTe'))}")
        elif r.find("refECF") is not None:
            refs.append(f"ECF {t(r, 'refECF/nECF')} COO {t(r, 'refECF/nCOO')}")
        elif r.find("refNF") is not None:
            refs.append(f"NF {t(r, 'refNF/nNF')} série {t(r, 'refNF/serie')} CNPJ {cnpj_cpf(t(r, 'refNF/CNPJ'))}")
        elif r.find("refNFP") is not None:
            refs.append(f"NF produtor {t(r, 'refNFP/nNF')} série {t(r, 'refNFP/serie')}")
    if refs:
        parts.append("DOCUMENTOS REFERENCIADOS: " + "; ".join(refs))
    tpemis = t(inf, "ide/tpEmis")
    if tpemis not in ("", "1"):
        parts.append(f"EMITIDA EM CONTINGÊNCIA (tpEmis {tpemis}) desde {dt_br(t(inf, 'ide/dhCont'))}: "
                     f"{t(inf, 'ide/xJust')}")
    comp = inf.find("compra")
    if comp is not None:
        parts.append(_join(f"Nota de empenho: {t(comp, 'xNEmp')}" if t(comp, "xNEmp") else "",
                           f"Pedido: {t(comp, 'xPed')}" if t(comp, "xPed") else "",
                           f"Contrato: {t(comp, 'xCont')}" if t(comp, "xCont") else ""))
    exp = inf.find("exporta")
    if exp is not None:
        parts.append(f"Exportação: UF embarque {t(exp, 'UFSaidaPais')} local {t(exp, 'xLocExporta')} "
                     f"{t(exp, 'xLocDespacho')}")
    im = inf.find("infIntermed")
    if im is not None:
        parts.append(f"Intermediador: CNPJ {cnpj_cpf(t(im, 'CNPJ'))} ID {t(im, 'idCadIntTran')}")
    if f(inf, "total/ICMSTot/vTotTrib"):
        parts.append(f"Valor aproximado dos tributos: R$ {money(t(inf, 'total/ICMSTot/vTotTrib'))} "
                     "(Lei 12.741/2012)")
    if t(inf, "emit/IM") and inf.find("total/ISSQNtot") is None:
        parts.append(_join(f"Insc. Municipal: {t(inf, 'emit/IM')}",
                           f"CNAE: {t(inf, 'emit/CNAE')}" if t(inf, "emit/CNAE") else ""))
    auts = [cnpj_cpf(t(a, "CNPJ") or t(a, "CPF")) for a in inf.findall("autXML")]
    if auts:
        parts.append("Autorizados a obter o XML: " + ", ".join(auts))
    rt = inf.find("infRespTec")
    if rt is not None:
        parts.append(f"Resp. técnico: {cnpj_cpf(t(rt, 'CNPJ'))} {t(rt, 'xContato')}")
    parts = [p for p in parts if p]
    fisco = [t(ad, "infAdFisco")] if t(ad, "infAdFisco") else []
    for o in (ad.findall("obsFisco") if ad is not None else []):
        fisco.append(f"{o.get('xCampo', '')}: {t(o, 'xTexto')}")
    return "\n".join(parts), "\n".join(fisco)


# ====================================================================== blocos

def _canhoto(pen, inf, y):
    emit = t(inf, "emit/xNome")
    txt = (f"RECEBEMOS DE {emit} OS PRODUTOS E/OU SERVIÇOS CONSTANTES DA NOTA FISCAL "
           f"ELETRÔNICA INDICADA AO LADO. EMISSÃO: {date_br(t(inf, 'ide/dhEmi') or t(inf, 'ide/dEmi'))} "
           f"VALOR TOTAL: R$ {money(t(inf, 'total/ICMSTot/vNF'))} "
           f"DESTINATÁRIO: {t(inf, 'dest/xNome')} - {t(inf, 'dest/enderDest/xLgr')}, "
           f"{t(inf, 'dest/enderDest/nro')} {t(inf, 'dest/enderDest/xBairro')} "
           f"{t(inf, 'dest/enderDest/xMun')}-{t(inf, 'dest/enderDest/UF')}")
    pen.rect(X0, y, 160, 8)
    pen.para(X0 + 1, y + 0.8, 158, txt, 5.6, max_lines=3, lh=2.2)
    pen.field(X0, y + 8, 40, 8, "DATA DE RECEBIMENTO")
    pen.field(X0 + 40, y + 8, 120, 8, "IDENTIFICAÇÃO E ASSINATURA DO RECEBEDOR")
    pen.rect(X0 + 160, y, 40, 16)
    pen.text(X0 + 180, y + 5.5, "NF-e", 12, True, "center")
    pen.text(X0 + 180, y + 10.5, f"Nº {nnf(t(inf, 'ide/nNF'))}", 8, True, "center")
    pen.text(X0 + 180, y + 14, f"SÉRIE {t(inf, 'ide/serie').zfill(3)}", 8, True, "center")
    pen.line(X0, y + 18, X0 + W, y + 18, 0.4, dash=(2, 2))
    return y + 20


def _logo_path(opts, cnpj):
    d = opts.get("logos_dir")
    if not d or not cnpj:
        return None
    for ext in (".png", ".jpg", ".jpeg"):
        p = os.path.join(d, cnpj + ext)
        if os.path.isfile(p):
            return p
    return None


def _header(pen, inf, root, y, page, pages, opts):
    h = 32
    em = inf.find("emit")
    ed = em.find("enderEmit") if em is not None else None
    # emitente
    pen.rect(X0, y, 80, h)
    pen.text(X0 + 40, y + 2.6, "IDENTIFICAÇÃO DO EMITENTE", 5.2, False, "center")
    tx, tw = X0 + 1.5, 77
    logo = _logo_path(opts, t(em, "CNPJ"))
    if logo and not pen.measure:
        try:
            pen.c.drawImage(logo, (X0 + 1.5) * mm, pen.Y(y + h - 2), 22 * mm, 26 * mm,
                            preserveAspectRatio=True, anchor="c", mask="auto")
            tx, tw = X0 + 25, 53.5
        except Exception:  # noqa
            pass
    yy = y + 4.5
    yy += pen.para(tx, yy, tw, t(em, "xNome"), 9, True, align="center", max_lines=2, lh=3.6) + 0.8
    lines = [
        _join(f"{t(ed, 'xLgr')}, {t(ed, 'nro')}", t(ed, "xCpl")),
        _join(t(ed, "xBairro"), f"- CEP {cep(t(ed, 'CEP'))}" if t(ed, "CEP") else ""),
        f"{t(ed, 'xMun')} - {t(ed, 'UF')}",
        _join(f"Fone: {fone(t(ed, 'fone'))}" if t(ed, "fone") else ""),
    ]
    for ln in lines:
        if ln and yy < y + h - 1:
            yy += pen.para(tx, yy, tw, ln, 6.5, align="center", max_lines=2, lh=2.7)
    # DANFE
    x = X0 + 80
    pen.rect(x, y, 34, h)
    pen.text(x + 17, y + 5.2, "DANFE", 13, True, "center")
    pen.para(x + 1.5, y + 6.6, 31, "DOCUMENTO AUXILIAR DA NOTA FISCAL ELETRÔNICA", 6,
             align="center", lh=2.3)
    pen.text(x + 3, y + 16.3, "0 - ENTRADA", 6.5)
    pen.text(x + 3, y + 19.3, "1 - SAÍDA", 6.5)
    pen.rect(x + 24, y + 13.6, 6, 6.2)
    pen.text(x + 27, y + 18.2, t(inf, "ide/tpNF"), 10, True, "center")
    pen.text(x + 17, y + 24.2, f"Nº {nnf(t(inf, 'ide/nNF'))}", 8.5, True, "center")
    pen.text(x + 17, y + 27.6, f"SÉRIE {t(inf, 'ide/serie').zfill(3)}", 8, True, "center")
    pen.text(x + 17, y + 30.8, f"FOLHA {page}/{pages}", 7, False, "center")
    # chave
    x = X0 + 114
    ch = only_digits(inf.get("Id", ""))
    pen.rect(x, y, 86, 13)
    pen.barcode128(x + 3, y + 1.5, 80, 10, ch)
    pen.field(x, y + 13, 86, 8, "CHAVE DE ACESSO", chave(ch), 8, True, "center")
    pen.rect(x, y + 21, 86, 11)
    prot = root.find(".//protNFe/infProt")
    if prot is None and t(inf, "ide/tpEmis") not in ("1", ""):
        msg = "DANFE EM CONTINGÊNCIA - IMPRESSO EM DECORRÊNCIA DE PROBLEMAS TÉCNICOS"
    else:
        msg = ("Consulta de autenticidade no portal nacional da NF-e "
               "www.nfe.fazenda.gov.br/portal ou no site da Sefaz Autorizadora")
    pen.para(x + 2, y + 23.2, 82, msg, 7, align="center", lh=2.9)
    y += h
    # natureza / protocolo
    pen.field(X0, y, 114, 7, "NATUREZA DA OPERAÇÃO", t(inf, "ide/natOp"), 7.5)
    pv = ""
    if prot is not None and t(prot, "nProt"):
        pv = f"{t(prot, 'nProt')} - {dt_br(t(prot, 'dhRecbto'))}"
    pen.field(X0 + 114, y, 86, 7, "PROTOCOLO DE AUTORIZAÇÃO DE USO", pv, 7.5, True, "center")
    y += 7
    pen.field(X0, y, 67, 7, "INSCRIÇÃO ESTADUAL", t(em, "IE"), 7.5)
    pen.field(X0 + 67, y, 67, 7, "INSC. ESTADUAL DO SUBST. TRIBUT.", t(em, "IEST"), 7.5)
    pen.field(X0 + 134, y, 66, 7, "CNPJ / CPF", cnpj_cpf(t(em, "CNPJ") or t(em, "CPF")), 7.5)
    return y + 7


def _dest(pen, inf, y):
    d = inf.find("dest")
    e = d.find("enderDest") if d is not None else None
    pen.title(X0, y, "DESTINATÁRIO / REMETENTE")
    y += TITLE_H
    doc = t(d, "CNPJ") or t(d, "CPF")
    docv = cnpj_cpf(doc) if doc else (f"ID {t(d, 'idEstrangeiro')}" if t(d, "idEstrangeiro") else "")
    pen.field(X0, y, 118, 7, "NOME / RAZÃO SOCIAL", t(d, "xNome"), 7.5)
    pen.field(X0 + 118, y, 50, 7, "CNPJ / CPF", docv, 7.5, False, "center")
    pen.field(X0 + 168, y, 32, 7, "DATA DA EMISSÃO",
              date_br(t(inf, "ide/dhEmi") or t(inf, "ide/dEmi")), 7.5, True, "center")
    y += 7
    pen.field(X0, y, 98, 7, "ENDEREÇO", _join(f"{t(e, 'xLgr')}, {t(e, 'nro')}" if e is not None else "",
                                              t(e, "xCpl")), 7.5)
    pen.field(X0 + 98, y, 45, 7, "BAIRRO / DISTRITO", t(e, "xBairro"), 7.5)
    pen.field(X0 + 143, y, 25, 7, "CEP", cep(t(e, "CEP")), 7.5, False, "center")
    pen.field(X0 + 168, y, 32, 7, "DATA DA SAÍDA/ENTRADA",
              date_br(t(inf, "ide/dhSaiEnt") or t(inf, "ide/dSaiEnt")), 7.5, False, "center")
    y += 7
    pen.field(X0, y, 70, 7, "MUNICÍPIO", t(e, "xMun"), 7.5)
    pen.field(X0 + 70, y, 35, 7, "FONE / FAX", fone(t(e, "fone")), 7.5, False, "center")
    pen.field(X0 + 105, y, 10, 7, "UF", t(e, "UF"), 7.5, False, "center")
    ie = t(d, "IE") or ("ISENTO" if t(d, "indIEDest") == "2" else "")
    pen.field(X0 + 115, y, 53, 7, "INSCRIÇÃO ESTADUAL", ie, 7.5, False, "center")
    hs = t(inf, "ide/hSaiEnt") or time_br(t(inf, "ide/dhSaiEnt"))
    pen.field(X0 + 168, y, 32, 7, "HORA DA SAÍDA/ENTRADA", hs, 7.5, False, "center")
    return y + 7 + 0.8


def _local(pen, node, titulo, y):
    pen.title(X0, y, titulo)
    y += TITLE_H
    pen.field(X0, y, 118, 7, "NOME / RAZÃO SOCIAL", t(node, "xNome"), 7.5)
    pen.field(X0 + 118, y, 50, 7, "CNPJ / CPF", cnpj_cpf(t(node, "CNPJ") or t(node, "CPF")),
              7.5, False, "center")
    pen.field(X0 + 168, y, 32, 7, "INSCRIÇÃO ESTADUAL", t(node, "IE"), 7.5, False, "center")
    y += 7
    pen.field(X0, y, 74, 7, "ENDEREÇO", _join(f"{t(node, 'xLgr')}, {t(node, 'nro')}", t(node, "xCpl")), 7.5)
    pen.field(X0 + 74, y, 40, 7, "BAIRRO / DISTRITO", t(node, "xBairro"), 7.5)
    pen.field(X0 + 114, y, 40, 7, "MUNICÍPIO", t(node, "xMun"), 7.5)
    pen.field(X0 + 154, y, 8, 7, "UF", t(node, "UF"), 7.5, False, "center")
    pen.field(X0 + 162, y, 17, 7, "CEP", cep(t(node, "CEP")), 7, False, "center")
    pen.field(X0 + 179, y, 21, 7, "FONE", fone(t(node, "fone")), 6.5, False, "center")
    return y + 7 + 0.8


def _fatura(pen, inf, y):
    cob = inf.find("cobr")
    dups = cob.findall("dup") if cob is not None else []
    fat = cob.find("fat") if cob is not None else None
    pags = inf.findall("pag/detPag")
    if not dups and fat is None and not pags:
        return y
    pen.title(X0, y, "FATURA / DUPLICATAS")
    y += TITLE_H
    resumo = []
    if fat is not None:
        resumo.append(_join(f"Fatura: {t(fat, 'nFat')}",
                            f"Valor original: R$ {money(t(fat, 'vOrig'))}",
                            f"Desconto: R$ {money(t(fat, 'vDesc') or '0')}",
                            f"Valor líquido: R$ {money(t(fat, 'vLiq'))}", sep="   "))
    pg = []
    for p in pags:
        tp = t(p, "tPag")
        nome = t(p, "xPag") or T_PAG.get(tp, tp)
        ind = {"0": "À vista", "1": "A prazo"}.get(t(p, "indPag"), "")
        pg.append(_join(ind, f"{tp}-{nome}", f"R$ {money(t(p, 'vPag'))}"))
    if pg:
        resumo.append("Pagamento: " + "; ".join(pg))
    if f(inf, "pag/vTroco"):
        resumo.append(f"Troco: R$ {money(t(inf, 'pag/vTroco'))}")
    if resumo:
        pen.rect(X0, y, W, 5)
        pen.fit(X0 + 1, y + 3.6, W - 2, "   |   ".join(resumo), 6.5)
        y += 5
    if dups:
        per_row = 7
        cw = W / per_row
        for i, dp in enumerate(dups):
            r, cidx = divmod(i, per_row)
            x = X0 + cidx * cw
            yy = y + r * 8.5
            pen.rect(x, yy, cw, 8.5)
            pen.fit(x + 1, yy + 2.6, cw - 2, f"Num.: {t(dp, 'nDup')}", 6)
            pen.fit(x + 1, yy + 5.0, cw - 2, f"Venc.: {date_br(t(dp, 'dVenc'))}", 6)
            pen.fit(x + 1, yy + 7.5, cw - 2, f"Valor: R$ {money(t(dp, 'vDup'))}", 6, True)
        y += ((len(dups) - 1) // per_row + 1) * 8.5
    return y + 0.8


def _impostos(pen, inf, y):
    tot = inf.find("total/ICMSTot")
    pen.title(X0, y, "CÁLCULO DO IMPOSTO")
    y += TITLE_H
    g = lambda tag: money(t(tot, tag) or "0")  # noqa
    row1 = [("BASE DE CÁLC. DO ICMS", g("vBC")), ("VALOR DO ICMS", g("vICMS")),
            ("BASE DE CÁLC. ICMS S.T.", g("vBCST")), ("VALOR DO ICMS SUBST.", g("vST")),
            ("V. IMP. IMPORTAÇÃO", g("vII")), ("V. ICMS UF REMET.", g("vICMSUFRemet")),
            ("V. FCP UF DEST.", g("vFCPUFDest")), ("V. TOTAL FCP / FCP ST",
                                                    money(f(tot, "vFCP") + f(tot, "vFCPST"))),
            ("V. TOTAL PRODUTOS", g("vProd"))]
    row2 = [("VALOR DO FRETE", g("vFrete")), ("VALOR DO SEGURO", g("vSeg")),
            ("DESCONTO", g("vDesc")), ("OUTRAS DESPESAS", g("vOutro")),
            ("VALOR TOTAL IPI", g("vIPI")), ("V. ICMS UF DEST.", g("vICMSUFDest")),
            ("V. APROX. TRIBUTOS", g("vTotTrib")), ("VALOR DO PIS", g("vPIS")),
            ("VALOR DA COFINS", g("vCOFINS")), ("VALOR TOTAL DA NOTA", g("vNF"))]
    for row in (row1, row2):
        cw = W / len(row)
        for i, (lab, val) in enumerate(row):
            last = lab == "VALOR TOTAL DA NOTA"
            pen.field(X0 + i * cw, y, cw, 7, lab, val, 7.5, last, "right")
        y += 7
    ib = inf.find("total/IBSCBSTot")
    if ib is not None:
        row3 = [("BASE CÁLC. IBS/CBS", money(t(ib, "vBCIBSCBS") or "0")),
                ("V. IBS UF", money(t(ib, "gIBS/gIBSUF/vIBSUF") or "0")),
                ("V. IBS MUNICIPAL", money(t(ib, "gIBS/gIBSMun/vIBSMun") or "0")),
                ("V. TOTAL IBS", money(t(ib, "gIBS/vIBS") or "0")),
                ("V. TOTAL CBS", money(t(ib, "gCBS/vCBS") or "0")),
                ("CRED. PRES. IBS", money(t(ib, "gIBS/vCredPres") or "0")),
                ("CRED. PRES. CBS", money(t(ib, "gCBS/vCredPres") or "0")),
                ("V. IMPOSTO SELETIVO", money(t(inf, "total/ISTot/vIS") or "0")),
                ("V. TOTAL NF + IBS/CBS/IS", money(t(inf, "total/vNFTot") or "0")
                 if t(inf, "total/vNFTot") else "")]
        cw = W / len(row3)
        for i, (lab, val) in enumerate(row3):
            pen.field(X0 + i * cw, y, cw, 7, lab, val, 7.5, False, "right")
        y += 7
    return y + 0.8


def _transp(pen, inf, y):
    tr = inf.find("transp")
    ta = tr.find("transporta") if tr is not None else None
    vt = tr.find("veicTransp") if tr is not None else None
    pen.title(X0, y, "TRANSPORTADOR / VOLUMES TRANSPORTADOS")
    y += TITLE_H
    mf = t(tr, "modFrete")
    pen.field(X0, y, 62, 7, "NOME / RAZÃO SOCIAL", t(ta, "xNome"), 7.5)
    pen.field(X0 + 62, y, 32, 7, "FRETE POR CONTA", MOD_FRETE.get(mf, mf), 6.5)
    pen.field(X0 + 94, y, 22, 7, "CÓDIGO ANTT", t(vt, "RNTC"), 7.5, False, "center")
    pen.field(X0 + 116, y, 22, 7, "PLACA DO VEÍCULO", t(vt, "placa"), 7.5, False, "center")
    pen.field(X0 + 138, y, 10, 7, "UF", t(vt, "UF"), 7.5, False, "center")
    pen.field(X0 + 148, y, 52, 7, "CNPJ / CPF", cnpj_cpf(t(ta, "CNPJ") or t(ta, "CPF")), 7.5, False, "center")
    y += 7
    pen.field(X0, y, 94, 7, "ENDEREÇO", t(ta, "xEnder"), 7.5)
    pen.field(X0 + 94, y, 54, 7, "MUNICÍPIO", t(ta, "xMun"), 7.5)
    pen.field(X0 + 148, y, 10, 7, "UF", t(ta, "UF"), 7.5, False, "center")
    pen.field(X0 + 158, y, 42, 7, "INSCRIÇÃO ESTADUAL", t(ta, "IE"), 7.5, False, "center")
    y += 7
    vols = tr.findall("vol") if tr is not None else []
    if not vols:
        vols = [None]
    for v in vols[:4]:
        pen.field(X0, y, 22, 7, "QUANTIDADE", t(v, "qVol"), 7.5, False, "right")
        pen.field(X0 + 22, y, 34, 7, "ESPÉCIE", t(v, "esp"), 7.5)
        pen.field(X0 + 56, y, 34, 7, "MARCA", t(v, "marca"), 7.5)
        pen.field(X0 + 90, y, 38, 7, "NUMERAÇÃO", t(v, "nVol"), 7.5)
        pen.field(X0 + 128, y, 36, 7, "PESO BRUTO", money(t(v, "pesoB"), 3) if t(v, "pesoB") else "",
                  7.5, False, "right")
        pen.field(X0 + 164, y, 36, 7, "PESO LÍQUIDO", money(t(v, "pesoL"), 3) if t(v, "pesoL") else "",
                  7.5, False, "right")
        y += 7
    return y + 0.8


def _prod_header(pen, y, crt):
    pen.title(X0, y, "DADOS DOS PRODUTOS / SERVIÇOS")
    y += TITLE_H
    x = X0
    for name, w, _a in COLS:
        if name == "O/CST" and crt in ("1", "4"):
            name = "O/CSOSN"
        pen.rect(x, y, w, 6, fill=GRAY)
        lines = wrap(name, F, 5, w - 1)
        yy = y + (3.6 if len(lines) == 1 else 2.4)
        for ln in lines[:2]:
            pen.text(x + w / 2, yy, ln, 5, False, "center")
            yy += 2.2
        x += w
    return y + 6


def _prod_rows(pen, rows, y, y_end, colors=None):
    # fundo pastel por aliquota (desenhado antes das linhas)
    if colors:
        yy = y
        for it in rows:
            col = colors.get(it.get("aliq"))
            if col is not None:
                pen.rect(X0, yy, W, it["_h"], fill=col, stroke=False)
            yy += it["_h"]
    # moldura e divisoes verticais
    pen.rect(X0, y, W, y_end - y)
    x = X0
    for _n, w, _a in COLS[:-1]:
        x += w
        pen.line(x, y, x, y_end, 0.3)
    yy = y
    for idx, it in enumerate(rows):
        x = X0
        base = yy + 2.15
        vals = [None, None, it["ncm"], it["cst"], it["cfop"], it["un"], it["qtd"], it["vun"],
                it["vtot"], it["vdesc"], it["bc"], it["vicms"], it["vipi"], it["picms"], it["pipi"]]
        for ci, (_n, w, al) in enumerate(COLS):
            if ci == 0:
                b = base
                for ln in it["_cod"]:
                    pen.text(x + 0.6, b, ln, 6)
                    b += LH_DESC
            elif ci == 1:
                b = base
                for ln in it["_main"]:
                    pen.text(x + 0.6, b, ln, 6)
                    b += LH_DESC
                b -= 0.2
                for ln in it["_det"]:
                    pen.text(x + 0.6, b, ln, 5.2, color=Color(0.2, 0.2, 0.2))
                    b += LH_DET
            else:
                pen.fit(x + 0.5, base, w - 1, vals[ci], 6, False, al, 4)
            x += w
        yy += it["_h"]
        if idx < len(rows) - 1:
            pen.line(X0, yy, X0 + W, yy, 0.15, dash=(0.6, 0.8))


TOT_COLS = [("ALÍQ. ICMS", 15, "center"), ("ITENS", 9, "center"), ("VALOR PRODUTOS", 19, "right"),
            ("FRETE", 15, "right"), ("SEGURO", 14, "right"), ("OUTRAS DESP.", 16, "right"),
            ("DESCONTO", 16, "right"), ("IPI", 14, "right"), ("ICMS ST", 15, "right"),
            ("TOTAL", 21, "right"), ("BASE ICMS", 23, "right"), ("VALOR ICMS", 23, "right")]
TOT_ROW = 4.6


def _totalizador(pen, inf, y, colors=None, page_mode=False):
    grupos = aliq_totals(inf)
    pen.title(X0, y, "TOTALIZADOR POR ALÍQUOTA DE ICMS")
    y += TITLE_H
    x = X0
    for name, w, _a in TOT_COLS:
        pen.rect(x, y, w, 5, fill=GRAY)
        pen.fit(x + 0.5, y + 3.4, w - 1, name, 5.2, True, "center", 4)
        x += w
    y += 5
    keys = ("aliq", "itens", "prod", "frete", "seg", "outro", "desc", "ipi", "st", "total", "bc", "icms")
    soma = {k: 0.0 for k in keys[1:]}
    for g in grupos:
        col = colors.get(g["aliq"]) if colors else None
        if col is not None:
            pen.rect(X0, y, W, TOT_ROW, fill=col, stroke=False)
        x = X0
        for (name, w, al), k in zip(TOT_COLS, keys):
            v = g[k]
            txt = v if k == "aliq" else (str(v) if k == "itens" else money(v))
            pen.rect(x, y, w, TOT_ROW)
            pen.fit(x + 0.8, y + 3.2, w - 1.6, txt, 6.5, k in ("aliq", "total"), al, 4.5)
            if k != "aliq":
                soma[k] += v
            x += w
        y += TOT_ROW
    x = X0
    for (name, w, al), k in zip(TOT_COLS, keys):
        txt = "TOTAL" if k == "aliq" else (str(int(soma[k])) if k == "itens" else money(soma[k]))
        pen.rect(x, y, w, TOT_ROW, fill=GRAY)
        pen.fit(x + 0.8, y + 3.2, w - 1.6, txt, 6.5, True, al, 4.5)
        x += w
    y += TOT_ROW
    vnf = f(inf, "total/ICMSTot/vNF")
    dif = round(vnf - soma["total"], 2)
    if page_mode or abs(dif) >= 0.01:
        msg = f"Valor total da NF-e (XML): R$ {money(vnf)}"
        if abs(dif) >= 0.01:
            msg += (f"   |   Diferença: R$ {money(dif)} (ex.: ICMS desonerado, IPI devolvido, "
                    "serviços ou valores informados só no total)")
        pen.text(X0 + 0.5, y + 2.8, msg, 6)
        y += 3.6
    if page_mode:
        pen.para(X0 + 0.5, y + 1, W - 1, "Total = valor dos produtos + frete + seguro + outras "
                 "despesas - desconto + IPI + ICMS ST/FCP ST (+ II), agrupado pela alíquota de ICMS "
                 "de cada item. Itens sem alíquota (isentos, ST, Simples) ficam em 'Sem alíquota'.",
                 5.8, lh=2.5)
    return y + 0.8


def _issqn(pen, inf, y):
    iss = inf.find("total/ISSQNtot")
    pen.title(X0, y, "CÁLCULO DO ISSQN")
    y += TITLE_H
    pen.field(X0, y, 50, 7, "INSCRIÇÃO MUNICIPAL", t(inf, "emit/IM"), 7.5)
    pen.field(X0 + 50, y, 50, 7, "VALOR TOTAL DOS SERVIÇOS", money(t(iss, "vServ") or "0"), 7.5, False, "right")
    pen.field(X0 + 100, y, 50, 7, "BASE DE CÁLCULO DO ISSQN", money(t(iss, "vBC") or "0"), 7.5, False, "right")
    pen.field(X0 + 150, y, 50, 7, "VALOR DO ISSQN", money(t(iss, "vISS") or "0"), 7.5, False, "right")
    return y + 7 + 0.8


def _dados_adic(pen, y, h, info_lines, fisco_lines, titulo="DADOS ADICIONAIS"):
    pen.title(X0, y, titulo)
    y += TITLE_H
    pen.rect(X0, y, 130, h)
    pen.rect(X0 + 130, y, 70, h)
    pen.text(X0 + 0.8, y + 2.1, "INFORMAÇÕES COMPLEMENTARES", 5.2)
    pen.text(X0 + 130.8, y + 2.1, "RESERVADO AO FISCO", 5.2)
    yy = y + 4.6
    for ln in info_lines:
        pen.text(X0 + 1, yy, ln, 6)
        yy += LH_INFO
    yy = y + 4.6
    for ln in fisco_lines:
        pen.text(X0 + 131, yy, ln, 6)
        yy += LH_INFO
    return y + h


def _footer(pen, page, pages):
    now = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    pen.text(X0, PH - 1.8, f"Impresso em {now}", 5.5, color=Color(0.35, 0.35, 0.35))
    pen.text(X0 + W, PH - 1.8, f"Gerador DANFE - folha {page}/{pages}", 5.5, align="right",
             color=Color(0.35, 0.35, 0.35))


# ====================================================================== principal

def watermark_text(root, inf, cancelada):
    if cancelada:
        return "CANCELADA"
    if t(inf, "ide/tpAmb") == "2":
        return "SEM VALOR FISCAL"
    prot = root.find(".//protNFe/infProt")
    st = t(prot, "cStat")
    if st in ("101", "151", "135", "155"):
        return "CANCELADA"
    if st in ("110", "301", "302", "303"):
        return "DENEGADA"
    if prot is None and t(inf, "ide/tpEmis") in ("", "1"):
        return "SEM AUTORIZAÇÃO DE USO"
    return ""


def render_nfe(c, root, opts, cancelada=False):
    inf = find_infnfe(root)
    crt = t(inf, "emit/CRT")
    detalhar = opts.get("detalhar_itens", True)
    items = [_item_layout(_item(d, crt, detalhar)) for d in inf.findall("det")]
    colors = color_map(inf) if opts.get("cores_aliq") else None
    tot_mode = opts.get("totalizador") or "nao"   # nao | cabecalho | final

    info, fisco = _info_text(inf, root)
    info_lines = wrap(info, F, 6, 128) if info else []
    fisco_lines = wrap(fisco, F, 6, 68) if fisco else []
    n_lines = max(len(info_lines), len(fisco_lines))
    max_box = 62.0
    fit_lines = int((max_box - 5.5) / LH_INFO)
    box_h = max(22.0, min(max_box, n_lines * LH_INFO + 5.5))
    overflow_info = info_lines[fit_lines:] if len(info_lines) > fit_lines else []
    overflow_fisco = fisco_lines[fit_lines:] if len(fisco_lines) > fit_lines else []
    info_lines, fisco_lines = info_lines[:fit_lines], fisco_lines[:fit_lines]
    if overflow_info or overflow_fisco:
        info_lines[-1:] = [info_lines[-1] + " (continua na próxima folha)"] if info_lines else []

    has_iss = inf.find("total/ISSQNtot") is not None
    bottom1 = PH - FOOT - (TITLE_H + box_h) - ((TITLE_H + 7.8) if has_iss else 0) - 0.8

    def top_blocks(pen, y, page, pages):
        y = _canhoto(pen, inf, y)
        y = _header(pen, inf, root, y, page, pages, opts) + 0.8
        y = _dest(pen, inf, y)
        if inf.find("retirada") is not None:
            y = _local(pen, inf.find("retirada"), "INFORMAÇÕES DO LOCAL DE RETIRADA", y)
        if inf.find("entrega") is not None:
            y = _local(pen, inf.find("entrega"), "INFORMAÇÕES DO LOCAL DE ENTREGA", y)
        y = _fatura(pen, inf, y)
        y = _impostos(pen, inf, y)
        if tot_mode == "cabecalho":
            y = _totalizador(pen, inf, y, colors)
        y = _transp(pen, inf, y)
        return y

    # medir a primeira pagina
    m = Pen(c, PH, measure=True)
    y = top_blocks(m, 5, 1, 1)
    prod_top1 = y + TITLE_H + 6
    yh = _header(m, inf, root, 5, 1, 1, opts) + 0.8
    prod_topn = yh + TITLE_H + 6
    bottomn = PH - FOOT - 1

    # paginacao dos itens
    pages_items = []
    cur, avail = [], bottom1 - prod_top1
    for it in items:
        cap = (bottom1 - prod_top1) if not pages_items else (bottomn - prod_topn)
        if it["_h"] > cap:  # item gigante: corta detalhes
            keep = max(1, int((cap - 1.2 - len(it["_main"]) * LH_DESC) / LH_DET))
            it["_det"] = it["_det"][:keep]
            it["_h"] = min(cap, len(it["_main"]) * LH_DESC + len(it["_det"]) * LH_DET + 1.2)
        if it["_h"] > avail and cur:
            pages_items.append(cur)
            cur, avail = [], bottomn - prod_topn
        cur.append(it)
        avail -= it["_h"]
    pages_items.append(cur)

    # continuacao dos dados adicionais
    cont_pages = []
    if overflow_info or overflow_fisco:
        per = int((bottomn - yh - TITLE_H - 5.5) / LH_INFO)
        i = 0
        while i < max(len(overflow_info), len(overflow_fisco)):
            cont_pages.append((overflow_info[i:i + per], overflow_fisco[i:i + per]))
            i += per

    pages = len(pages_items) + len(cont_pages) + (1 if tot_mode == "final" else 0)
    wm = watermark_text(root, inf, cancelada)

    for pi, rows in enumerate(pages_items, 1):
        c.setPageSize((PW * mm, PH * mm))
        pen = Pen(c, PH)
        pen.watermark(wm, PW)
        if pi == 1:
            y = top_blocks(pen, 5, pi, pages)
            y = _prod_header(pen, y, crt)
            _prod_rows(pen, rows, y, bottom1, colors)
            y = bottom1 + 0.8
            if has_iss:
                y = _issqn(pen, inf, y)
            _dados_adic(pen, y, box_h, info_lines, fisco_lines)
        else:
            y = _header(pen, inf, root, 5, pi, pages, opts) + 0.8
            y = _prod_header(pen, y, crt)
            _prod_rows(pen, rows, y, bottomn, colors)
        _footer(pen, pi, pages)
        c.showPage()

    k = len(pages_items)
    for k, (il, fl) in enumerate(cont_pages, len(pages_items) + 1):
        c.setPageSize((PW * mm, PH * mm))
        pen = Pen(c, PH)
        pen.watermark(wm, PW)
        y = _header(pen, inf, root, 5, k, pages, opts) + 0.8
        h = max(len(il), len(fl)) * LH_INFO + 6
        _dados_adic(pen, y, h, il, fl, "DADOS ADICIONAIS (CONTINUAÇÃO)")
        _footer(pen, k, pages)
        c.showPage()

    if tot_mode == "final":
        k += 1
        c.setPageSize((PW * mm, PH * mm))
        pen = Pen(c, PH)
        pen.watermark(wm, PW)
        y = _header(pen, inf, root, 5, k, pages, opts) + 0.8
        _totalizador(pen, inf, y, colors, page_mode=True)
        _footer(pen, k, pages)
        c.showPage()
    return pages
