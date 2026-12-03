"""DANFSe - Documento Auxiliar da NFS-e (Padrao Nacional, leiaute v1.0)."""
from __future__ import annotations

from datetime import datetime

from reportlab.lib.colors import Color
from reportlab.lib.units import mm

from .base import Pen, wrap, F, FB
from .utils import (t, f, money, num_flex, cnpj_cpf, cep, fone, dt_br, date_br, only_digits,
                    UF_COD, leaves)

PW, PH = 210.0, 297.0
X0, W = 8.0, 194.0
COLW = W / 4
BAR = Color(0.90, 0.90, 0.90)
LAB = Color(0.30, 0.30, 0.30)
LINE = Color(0.70, 0.70, 0.70)

OP_SN = {"1": "Não Optante", "2": "Optante - Microempreendedor Individual (MEI)",
         "3": "Optante - Microempresa ou Empresa de Pequeno Porte (ME/EPP)"}
REG_AP_SN = {
    "1": "Regime de apuração dos tributos federais e municipal pelo SN",
    "2": "Tributos federais pelo SN e ISSQN pela NFS-e conforme legislação municipal",
    "3": "Tributos federais e municipal pela NFS-e conforme legislações de cada tributo",
}
REG_ESP = {"0": "Nenhum", "1": "Ato Cooperado (Cooperativa)", "2": "Estimativa",
           "3": "Microempresa Municipal", "4": "Notário ou Registrador",
           "5": "Profissional Autônomo", "6": "Sociedade de Profissionais", "9": "Outros"}
TRIB_ISS = {"1": "Operação Tributável", "2": "Imunidade", "3": "Exportação de Serviço",
            "4": "Não Incidência"}
RET_ISS = {"1": "Não Retido", "2": "Retido pelo Tomador", "3": "Retido pelo Intermediário"}
IMUN = {"0": "Imunidade (tipo não informado)", "1": "Patrimônio, renda ou serviços entre entes",
        "2": "Templos de qualquer culto", "3": "Partidos, sindicatos, educação e assistência social",
        "4": "Livros, jornais, periódicos e papel", "5": "Fonogramas e videofonogramas"}
SUSP = {"1": "Decisão Judicial", "2": "Processo Administrativo"}
CST_PC = {"00": "Nenhum", "01": "Alíquota Básica", "02": "Alíquota Diferenciada",
          "03": "Alíquota por Unidade de Medida", "04": "Monofásica (Revenda a Alíquota Zero)",
          "05": "Substituição Tributária", "06": "Alíquota Zero", "07": "Isenta",
          "08": "Sem Incidência", "09": "Com Suspensão"}
RET_PC = {"0": "PIS/COFINS/CSLL não retidos", "1": "PIS/COFINS retidos",
          "2": "PIS/COFINS não retidos", "3": "PIS/COFINS/CSLL retidos",
          "4": "PIS/COFINS retidos, CSLL não retido", "5": "PIS retido, COFINS/CSLL não retidos",
          "6": "COFINS retido, PIS/CSLL não retidos", "7": "PIS não retido, COFINS/CSLL retidos",
          "8": "PIS/COFINS não retidos, CSLL retido", "9": "COFINS não retido, PIS/CSLL retidos"}


def _code(mp, v):
    if not v:
        return "-"
    return f"{v} - {mp[v]}" if v in mp else v


def _m(v):
    return f"R$ {money(v)}" if v not in (None, "") else "-"


class Doc:
    def __init__(self, c, header_fn, footer_fn, wm):
        self.c = c
        self.header_fn = header_fn
        self.footer_fn = footer_fn
        self.wm = wm
        self.page = 0
        self.pen = None
        self.y = 0
        self.bottom = PH - 12

    def new_page(self, first=False):
        if self.pen is not None:
            self.footer_fn(self.pen, self.page)
            self.c.showPage()
        self.page += 1
        self.c.setPageSize((PW * mm, PH * mm))
        self.pen = Pen(self.c, PH)
        self.pen.watermark(self.wm, PW)
        self.y = self.header_fn(self.pen, first)

    def ensure(self, h):
        if self.y + h > self.bottom:
            self.new_page()

    def section(self, title):
        self.ensure(12)
        p = self.pen
        p.rect(X0, self.y, W, 4.2, fill=BAR, stroke=False)
        p.text(X0 + 1.5, self.y + 3.0, title, 7, True)
        self.y += 5.0

    def note(self, s, size=7, bold=False):
        lines = wrap(s, FB if bold else F, size, W - 3)
        self.ensure(len(lines) * 3 + 1)
        self.y += self.pen.para(X0 + 1.5, self.y, W - 3, s, size, bold, lh=3.0) + 1

    def row(self, cells):
        """cells: lista de (rotulo, valor, span[, negrito])."""
        lay = []
        hmax = 0
        x = X0
        for cell in cells:
            lab, val, span = cell[:3]
            bold = cell[3] if len(cell) > 3 else False
            w = COLW * span
            if not lab and val in (None, ""):
                lines = []
            else:
                lines = wrap(val if val not in (None, "") else "-", FB if bold else F, 7.3, w - 3)
            h = 3.0 + len(lines) * 3.05 + 1.0
            hmax = max(hmax, h)
            lay.append((x, w, lab, lines, bold))
            x += w
        if self.y + hmax > self.bottom:
            self.new_page()
        p = self.pen
        for x, w, lab, lines, bold in lay:
            if lab:
                p.fit(x + 1.5, self.y + 2.4, w - 3, lab, 5.6, True, "left", 4)
            yy = self.y + 5.4
            for ln in lines:
                p.text(x + 1.5, yy, ln, 7.3, bold)
                yy += 3.05
        self.y += hmax
        p.c.setStrokeColor(LINE)
        p.line(X0, self.y, X0 + W, self.y, 0.25)
        p.c.setStrokeColor(Color(0, 0, 0))


def render_nfse(c, root, opts, cancelada=False):
    inf = root if root.tag == "infNFSe" else root.find(".//infNFSe")
    dps = inf.find(".//infDPS")
    em = inf.find("emit")
    prest = dps.find("prest") if dps is not None else None
    toma = dps.find("toma") if dps is not None else None
    interm = dps.find("interm") if dps is not None else None
    serv = dps.find("serv") if dps is not None else None
    vdps = dps.find("valores") if dps is not None else None
    vnf = inf.find("valores")
    trib = vdps.find("trib") if vdps is not None else None
    tm = trib.find("tribMun") if trib is not None else None
    tf = trib.find("tribFed") if trib is not None else None

    ch = only_digits(inf.get("Id", ""))
    tpamb = t(dps, "tpAmb")

    # mapa de municipios conhecidos no proprio XML
    mun = {}
    for code, name in ((t(inf, "cLocIncid"), t(inf, "xLocIncid")),
                       (t(dps, "cLocEmi"), t(inf, "xLocEmi")),
                       (t(serv, "locPrest/cLocPrestacao"), t(inf, "xLocPrestacao"))):
        if code and name:
            mun[code] = name

    def mun_name(code, uf=""):
        if not code:
            return "-"
        uf = uf or UF_COD.get(code[:2], "")
        nm = mun.get(code)
        return f"{nm} - {uf}" if nm else f"{code} - {uf}"

    wm = "CANCELADA" if cancelada else ("SEM VALOR FISCAL" if tpamb == "2" else "")
    qr_data = f"https://www.nfse.gov.br/ConsultaPublica/?tpc=1&chave={ch}"

    def header(pen, first):
        y = 8
        # logotipo textual NFS-e
        pen.rrect(X0, y, 30, 15, 2, fill=Color(0.12, 0.30, 0.55), lw=0)
        pen.text(X0 + 15, y + 9.2, "NFS-e", 15, True, "center", color=Color(1, 1, 1))
        pen.text(X0 + 15, y + 13, "Nota Fiscal de Serviço", 5.2, False, "center", color=Color(1, 1, 1))
        pen.text(X0 + 82, y + 6, "DANFSe v1.0", 13, True, "center")
        pen.text(X0 + 82, y + 11, "Documento Auxiliar da NFS-e", 8.5, False, "center")
        pen.text(X0 + 82, y + 15, f"Município emissor: {t(inf, 'xLocEmi') or '-'}", 7, False, "center",
                 color=LAB)
        pen.qrcode(X0 + W - 24, y - 2, 24, qr_data)
        pen.para(X0 + 128, y, 41, "A autenticidade desta NFS-e pode ser verificada pela leitura "
                 "deste código QR ou pela consulta da chave de acesso no portal nacional da NFS-e",
                 5.6, align="right", lh=2.3)
        y += 24
        if not first:
            pen.text(X0, y - 1, f"NFS-e nº {t(inf, 'nNFSe')} - Chave {ch} (continuação)", 6.5)
            y += 2
        return y

    def footer(pen, page):
        pen.text(X0, PH - 6, f"Impresso em {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}", 5.5,
                 color=LAB)
        pen.text(X0 + W, PH - 6, f"Gerador DANFE - página {page}", 5.5, align="right", color=LAB)

    d = Doc(c, header, footer, wm)
    d.new_page(first=True)

    # ---------------------------------------------------------- identificacao
    d.row([("Chave de Acesso da NFS-e", ch, 3, True),
           ("Situação", "CANCELADA" if cancelada else "Gerada", 1, True)])
    d.row([("Número da NFS-e", t(inf, "nNFSe"), 1, True),
           ("Competência da NFS-e", date_br(t(dps, "dCompet")), 1),
           ("Data e Hora da emissão da NFS-e", dt_br(t(inf, "dhProc")), 1),
           ("Número do DFS-e", t(inf, "nDFSe"), 1)])
    d.row([("Número da DPS", t(dps, "nDPS"), 1),
           ("Série da DPS", t(dps, "serie"), 1),
           ("Data e Hora da emissão da DPS", dt_br(t(dps, "dhEmi")), 1),
           ("Ambiente", "Produção" if tpamb == "1" else "Homologação", 1)])
    sub = dps.find("subst") if dps is not None else None
    if sub is not None:
        d.row([("NFS-e substituída", t(sub, "chSubstda"), 2),
               ("Motivo", f"{t(sub, 'cMotivo')} {t(sub, 'xMotivo')}", 2)])

    # ---------------------------------------------------------- prestador
    def pessoa(titulo, node):
        d.section(titulo)
        doc = t(node, "CNPJ") or t(node, "CPF")
        docv = cnpj_cpf(doc) if doc else (f"NIF {t(node, 'NIF')}" if t(node, "NIF") else "-")
        d.row([("CNPJ / CPF / NIF", docv, 1), ("Inscrição Municipal", t(node, "IM"), 1),
               ("Telefone", fone(t(node, "fone")), 1), ("", "", 1)])
        d.row([("Nome / Nome Empresarial", t(node, "xNome"), 2),
               ("E-mail", t(node, "email"), 2)])
        e = node.find("end")
        if e is not None:
            en = e.find("endNac")
            ex = e.find("endExt")
            lg = t(e, "xLgr")
            addr = ", ".join(x for x in (lg, t(e, "nro"), t(e, "xCpl"), t(e, "xBairro")) if x)
            if en is not None or t(e, "cMun"):
                cm = t(en, "cMun") if en is not None else t(e, "cMun")
                cp = t(en, "CEP") if en is not None else t(e, "CEP")
                d.row([("Endereço", addr, 2), ("Município", mun_name(cm, t(e, "UF")), 1),
                       ("CEP", cep(cp), 1)])
            elif ex is not None:
                d.row([("Endereço", addr, 2),
                       ("Cidade / Estado (exterior)", f"{t(ex, 'xCidade')} {t(ex, 'xEstProvReg')}", 1),
                       ("País / Cód. postal", f"{t(ex, 'cPais')} {t(ex, 'cEndPost')}", 1)])
            else:
                d.row([("Endereço", addr, 4)])

    rt = prest.find("regTrib") if prest is not None else None
    sn_row = [("Simples Nacional na Data de Competência", _code(OP_SN, t(rt, "opSimpNac")), 2),
              ("Regime de Apuração Tributária pelo SN", _code(REG_AP_SN, t(rt, "regApTribSN")), 2)]
    pnode = em if em is not None else prest
    d.section("EMITENTE DA NFS-e - PRESTADOR DO SERVIÇO")
    doc = t(pnode, "CNPJ") or t(pnode, "CPF") or t(prest, "CNPJ") or t(prest, "CPF")
    d.row([("CNPJ / CPF / NIF", cnpj_cpf(doc) if doc else t(prest, "NIF"), 1),
           ("Inscrição Municipal", t(pnode, "IM") or t(prest, "IM"), 1),
           ("Telefone", fone(t(pnode, "fone") or t(prest, "fone")), 1),
           ("Regime Especial de Tributação", _code(REG_ESP, t(rt, "regEspTrib")), 1)])
    d.row([("Nome / Nome Empresarial", t(pnode, "xNome") or t(prest, "xNome"), 2),
           ("E-mail", t(pnode, "email") or t(prest, "email"), 2)])
    ee = em.find("enderNac") if em is not None else None
    if ee is not None:
        addr = ", ".join(x for x in (t(ee, "xLgr"), t(ee, "nro"), t(ee, "xCpl"), t(ee, "xBairro")) if x)
        d.row([("Endereço", addr, 2), ("Município", mun_name(t(ee, "cMun"), t(ee, "UF")), 1),
               ("CEP", cep(t(ee, "CEP")), 1)])
    elif prest is not None and prest.find("end") is not None:
        e = prest.find("end")
        addr = ", ".join(x for x in (t(e, "xLgr"), t(e, "nro"), t(e, "xCpl"), t(e, "xBairro")) if x)
        d.row([("Endereço", addr, 2), ("Município", mun_name(t(e, "endNac/cMun")), 1),
               ("CEP", cep(t(e, "endNac/CEP")), 1)])
    d.row(sn_row)

    # ---------------------------------------------------------- tomador / intermediario
    if toma is not None:
        pessoa("TOMADOR DO SERVIÇO", toma)
    else:
        d.section("TOMADOR DO SERVIÇO")
        d.note("TOMADOR DO SERVIÇO NÃO IDENTIFICADO NA NFS-e")
    if interm is not None:
        pessoa("INTERMEDIÁRIO DO SERVIÇO", interm)
    else:
        d.section("INTERMEDIÁRIO DO SERVIÇO")
        d.note("INTERMEDIÁRIO DO SERVIÇO NÃO IDENTIFICADO NA NFS-e")

    # ---------------------------------------------------------- servico
    d.section("SERVIÇO PRESTADO")
    cs = serv.find("cServ") if serv is not None else None
    ctn = t(cs, "cTribNac")
    ctn_f = f"{ctn[:2]}.{ctn[2:4]}.{ctn[4:]}" if len(ctn) == 6 else ctn
    d.row([("Código de Tributação Nacional", f"{ctn_f} - {t(inf, 'xTribNac')}", 2),
           ("Código de Tributação Municipal",
            f"{t(cs, 'cTribMun')} {t(inf, 'xTribMun')}".strip(), 1),
           ("Local da Prestação", t(inf, "xLocPrestacao") or
            mun_name(t(serv, "locPrest/cLocPrestacao")), 1)])
    d.row([("País da Prestação", t(serv, "locPrest/cPaisPrestacao") or "Brasil", 1),
           ("Código NBS", f"{t(cs, 'cNBS')} - {t(inf, 'xNBS')}" if t(cs, "cNBS") else "", 2),
           ("Código Interno do Contribuinte", t(cs, "cIntContrib"), 1)])
    d.row([("Descrição do Serviço", t(cs, "xDescServ"), 4)])
    for grp, titulo in (("comExt", "Comércio Exterior"), ("obra", "Obra"),
                        ("atvEvento", "Atividade / Evento"), ("lsadppu", "Locação / Sublocação")):
        g = serv.find(grp) if serv is not None else None
        if g is not None:
            items = leaves(g)
            txt = "; ".join(f"{k}: {v}" for k, v in items)
            d.row([(titulo, txt, 4)])

    # ---------------------------------------------------------- tributacao municipal
    d.section("TRIBUTAÇÃO MUNICIPAL")
    tr_iss = t(tm, "tribISSQN")
    d.row([("Tributação do ISSQN", _code(TRIB_ISS, tr_iss), 1),
           ("País Resultado da Prestação do Serviço", t(tm, "cPaisResult") or "-", 1),
           ("Município de Incidência do ISSQN", t(inf, "xLocIncid") or mun_name(t(inf, "cLocIncid")), 1),
           ("Regime Especial de Tributação", _code(REG_ESP, t(rt, "regEspTrib")), 1)])
    es = tm.find("exigSusp") if tm is not None else None
    bm = tm.find("BM") if tm is not None else None
    d.row([("Tipo de Imunidade", _code(IMUN, t(tm, "tpImunidade")), 1),
           ("Suspensão da Exigibilidade do ISSQN", _code(SUSP, t(es, "tpSusp")) if es is not None else "Não", 1),
           ("Número Processo Suspensão", t(es, "nProcesso"), 1),
           ("Benefício Municipal", t(bm, "nBM") or "-", 1)])
    vserv = t(vdps, "vServPrest/vServ")
    d.row([("Valor do Serviço", _m(vserv), 1),
           ("Desconto Incondicionado", _m(t(vdps, "vDescCondIncond/vDescIncond")) if t(vdps, "vDescCondIncond/vDescIncond") else "-", 1),
           ("Total Deduções / Reduções", _m(t(vnf, "vCalcDR") or t(vdps, "vDedRed/vDR")) if (t(vnf, "vCalcDR") or t(vdps, "vDedRed/vDR")) else "-", 1),
           ("Cálculo do BM", _m(t(vnf, "vCalcBM")) if t(vnf, "vCalcBM") else "-", 1)])
    aliq = t(vnf, "pAliqAplic") or t(tm, "pAliq")
    d.row([("BC ISSQN", _m(t(vnf, "vBC")) if t(vnf, "vBC") else "-", 1),
           ("Alíquota Aplicada", f"{num_flex(aliq, 2, 4)}%" if aliq else "-", 1),
           ("Retenção do ISSQN", _code(RET_ISS, t(tm, "tpRetISSQN")), 1),
           ("ISSQN Apurado", _m(t(vnf, "vISSQN")) if t(vnf, "vISSQN") else "-", 1)])

    # ---------------------------------------------------------- tributacao federal
    d.section("TRIBUTAÇÃO FEDERAL")
    pc = tf.find("piscofins") if tf is not None else None
    d.row([("IRRF", _m(t(tf, "vRetIRRF")) if t(tf, "vRetIRRF") else "-", 1),
           ("Contribuição Previdenciária - Retida", _m(t(tf, "vRetCP")) if t(tf, "vRetCP") else "-", 1),
           ("CSLL - Retida", _m(t(tf, "vRetCSLL")) if t(tf, "vRetCSLL") else "-", 1),
           ("Retenção PIS/COFINS/CSLL", _code(RET_PC, t(pc, "tpRetPisCofins")), 1)])
    d.row([("CST PIS/COFINS", _code(CST_PC, t(pc, "CST")), 1),
           ("Base de Cálculo PIS/COFINS", _m(t(pc, "vBCPisCofins")) if t(pc, "vBCPisCofins") else "-", 1),
           ("PIS", (f"{num_flex(t(pc, 'pAliqPis'), 2, 4)}% - " if t(pc, "pAliqPis") else "") +
            (_m(t(pc, "vPis")) if t(pc, "vPis") else "-"), 1),
           ("COFINS", (f"{num_flex(t(pc, 'pAliqCofins'), 2, 4)}% - " if t(pc, "pAliqCofins") else "") +
            (_m(t(pc, "vCofins")) if t(pc, "vCofins") else "-"), 1)])

    # ---------------------------------------------------------- IBS / CBS (reforma)
    ibs_nodes = [n for n in (vdps.find("IBSCBS") if vdps is not None else None,
                             dps.find("IBSCBS") if dps is not None else None,
                             inf.find("IBSCBS"), vnf.find("IBSCBS") if vnf is not None else None)
                 if n is not None]
    if ibs_nodes:
        d.section("IBS / CBS (REFORMA TRIBUTÁRIA)")
        cells = []
        seen = set()
        for n in ibs_nodes:
            for k, v in leaves(n):
                key = (k, v)
                if key in seen:
                    continue
                seen.add(key)
                lab = k.split("/")[-1]
                val = v
                if lab.startswith("v") and lab[1:2].isupper():
                    val = _m(v)
                elif lab.startswith("p") and lab[1:2].isupper():
                    val = f"{num_flex(v, 2, 4)}%"
                cells.append((k.replace("/", " > "), val, 1))
        for i in range(0, len(cells), 4):
            chunk = cells[i:i + 4]
            while len(chunk) < 4:
                chunk.append(("", "", 1))
            d.row(chunk)

    # ---------------------------------------------------------- totais
    d.section("VALOR TOTAL DA NFS-e")
    iss_ret = t(vnf, "vISSQN") if t(tm, "tpRetISSQN") in ("2", "3") else ""
    d.row([("Valor do Serviço", _m(vserv), 1),
           ("Desconto Condicionado", _m(t(vdps, "vDescCondIncond/vDescCond")) if t(vdps, "vDescCondIncond/vDescCond") else "-", 1),
           ("Desconto Incondicionado", _m(t(vdps, "vDescCondIncond/vDescIncond")) if t(vdps, "vDescCondIncond/vDescIncond") else "-", 1),
           ("ISSQN Retido", _m(iss_ret) if iss_ret else "-", 1)])
    fed = f(tf, "vRetIRRF") + f(tf, "vRetCP") + f(tf, "vRetCSLL")
    d.row([("Total das Retenções (NFS-e)", _m(t(vnf, "vTotalRet")) if t(vnf, "vTotalRet") else "-", 1),
           ("IRRF + CP + CSLL Retidos", _m(fed) if fed else "-", 1),
           ("PIS/COFINS - Débito Apur. Própria",
            _m(f(pc, "vPis") + f(pc, "vCofins")) if (t(pc, "vPis") or t(pc, "vCofins")) else "-", 1),
           ("Valor Líquido da NFS-e", _m(t(vnf, "vLiq")), 1, True)])

    # ---------------------------------------------------------- tributos aproximados
    tt = trib.find("totTrib") if trib is not None else None
    if tt is not None:
        d.section("TOTAIS APROXIMADOS DOS TRIBUTOS")
        if t(tt, "pTotTribSN"):
            d.row([("Simples Nacional (alíquota aproximada)", f"{num_flex(t(tt, 'pTotTribSN'), 2, 2)}%", 2),
                   ("Valor aproximado", _m(f(vdps, "vServPrest/vServ") * f(tt, "pTotTribSN") / 100), 2)])
        elif tt.find("vTotTrib") is not None:
            g = tt.find("vTotTrib")
            d.row([("Federais", _m(t(g, "vTotTribFed")), 1), ("Estaduais", _m(t(g, "vTotTribEst")), 1),
                   ("Municipais", _m(t(g, "vTotTribMun")), 1), ("", "", 1)])
        elif tt.find("pTotTrib") is not None:
            g = tt.find("pTotTrib")
            d.row([("Federais", f"{num_flex(t(g, 'pTotTribFed'), 2, 2)}%", 1),
                   ("Estaduais", f"{num_flex(t(g, 'pTotTribEst'), 2, 2)}%", 1),
                   ("Municipais", f"{num_flex(t(g, 'pTotTribMun'), 2, 2)}%", 1), ("", "", 1)])
        else:
            d.row([("Indicador", t(tt, "indTotTrib") or "-", 4)])

    # ---------------------------------------------------------- informacoes complementares
    d.section("INFORMAÇÕES COMPLEMENTARES")
    info = []
    ic = serv.find("infoCompl") if serv is not None else None
    if t(ic, "xInfComp"):
        info.append(t(ic, "xInfComp"))
    if t(ic, "idDocTec"):
        info.append(f"Documento técnico: {t(ic, 'idDocTec')}")
    if t(ic, "docRef"):
        info.append(f"Documento de referência: {t(ic, 'docRef')}")
    if t(vnf, "xOutInf"):
        info.append(t(vnf, "xOutInf"))
    if ctn:
        info.append(f"NBS: {t(cs, 'cNBS')} - {t(inf, 'xNBS')}" if t(cs, "cNBS") else "")
    info.append(f"Aplicativo: {t(inf, 'verAplic')}  |  Ambiente gerador: "
                f"{ {'1': 'Prefeitura', '2': 'Sefin Nacional NFS-e'}.get(t(inf, 'ambGer'), t(inf, 'ambGer'))}")
    d.note("\n".join(x for x in info if x) or "-", 7)

    footer(d.pen, d.page)
    c.showPage()
    return d.page
