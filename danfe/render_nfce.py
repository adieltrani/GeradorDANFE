"""DANFE NFC-e (modelo 65) - leiaute bobina 80 mm (ou centralizado em A4)."""
from __future__ import annotations

from datetime import datetime

from reportlab.lib.units import mm

from .base import Pen, wrap, sw, F, FB
from .fiscal import aliq_totals
from .parser import find_infnfe
from .utils import (t, f, money, num_flex, cnpj_cpf, cep, fone, chave, dt_br, T_PAG,
                    only_digits)

RW = 80.0          # largura da bobina
M = 3.0            # margem
CW = RW - 2 * M    # largura util


class Flow:
    """Escrita sequencial (de cima para baixo) - mede e desenha com o mesmo codigo."""

    def __init__(self, pen):
        self.p = pen
        self.y = M

    def gap(self, h=1.2):
        self.y += h

    def sep(self, dashed=True):
        self.y += 1.0
        self.p.line(M, self.y, M + CW, self.y, 0.4, dash=(1.2, 1.0) if dashed else None)
        self.y += 1.6

    def text(self, s, size=7, bold=False, align="left", lh=None):
        lh = lh or size * 0.3528 * 1.25
        for ln in wrap(s, FB if bold else F, size, CW):
            self.y += lh
            x = M if align == "left" else (M + CW / 2 if align == "center" else M + CW)
            self.p.text(x, self.y - lh * 0.22, ln, size, bold, align)

    def lr(self, left, right, size=7, bold=False):
        """Texto a esquerda e valor a direita na mesma linha."""
        lh = size * 0.3528 * 1.3
        rw = sw(right, FB if bold else F, size) + 2
        lines = wrap(left, FB if bold else F, size, CW - rw)
        for i, ln in enumerate(lines):
            self.y += lh
            self.p.text(M, self.y - lh * 0.22, ln, size, bold)
            if i == 0:
                self.p.text(M + CW, self.y - lh * 0.22, right, size, bold, "right")

    def cols(self, values, widths, aligns, size=6.5, bold=False):
        lh = size * 0.3528 * 1.3
        self.y += lh
        x = M
        for v, w, a in zip(values, widths, aligns):
            self.p.fit(x, self.y - lh * 0.22, w - 0.6, v, size, bold, a, 4.5)
            x += w

    def qr(self, data, size=32):
        self.y += 1
        self.p.qrcode(M + (CW - size) / 2, self.y, size, data)
        self.y += size + 1


def _draw(fl, root, inf, opts, cancelada):
    em = inf.find("emit")
    ed = em.find("enderEmit") if em is not None else None
    tpamb = t(inf, "ide/tpAmb")
    tpemis = t(inf, "ide/tpEmis")

    # --- cabecalho
    fl.text(t(em, "xNome"), 8.5, True, "center")
    if t(em, "xFant") and t(em, "xFant") != t(em, "xNome"):
        fl.text(t(em, "xFant"), 7, False, "center")
    fl.text(f"CNPJ: {cnpj_cpf(t(em, 'CNPJ') or t(em, 'CPF'))}   IE: {t(em, 'IE')}", 6.8, False, "center")
    end = f"{t(ed, 'xLgr')}, {t(ed, 'nro')} {t(ed, 'xCpl')} - {t(ed, 'xBairro')} - " \
          f"{t(ed, 'xMun')}/{t(ed, 'UF')} CEP {cep(t(ed, 'CEP'))}"
    if t(ed, "fone"):
        end += f" Fone: {fone(t(ed, 'fone'))}"
    fl.text(end, 6.5, False, "center")
    fl.sep(False)
    fl.text("DANFE NFC-e - Documento Auxiliar da Nota Fiscal de Consumidor Eletrônica",
            7, True, "center")
    if tpemis == "9":
        fl.text("EMITIDA EM CONTINGÊNCIA", 8, True, "center")
        fl.text("Pendente de autorização", 7, False, "center")
    if tpamb == "2":
        fl.text("EMITIDA EM AMBIENTE DE HOMOLOGAÇÃO - SEM VALOR FISCAL", 7.5, True, "center")
    if cancelada:
        fl.text("*** DOCUMENTO CANCELADO ***", 9, True, "center")
    fl.sep()

    # --- itens
    W4 = [24, 10, 20, 20]
    A4 = ["right", "center", "right", "right"]
    fl.text("#  CÓDIGO  DESCRIÇÃO", 6.3, True)
    fl.cols(["QTDE", "UN", "VL. UNIT.", "VL. TOTAL"], W4, A4, 6.3, True)
    fl.gap(0.6)
    for det in inf.findall("det"):
        p = det.find("prod")
        fl.text(f"{det.get('nItem', '').zfill(3)}  {t(p, 'cProd')}  {t(p, 'xProd')}", 6.5)
        fl.cols([money(t(p, "qCom"), 3), t(p, "uCom"), num_flex(t(p, "vUnCom"), 2, 4),
                 money(t(p, "vProd"))], W4, A4, 6.5)
        if f(p, "vDesc"):
            fl.lr("   desconto", f"-{money(t(p, 'vDesc'))}", 6.2)
        if opts.get("detalhar_itens", True) and t(det, "infAdProd"):
            fl.text(t(det, "infAdProd"), 5.8)
    fl.sep()

    # --- totais
    tot = inf.find("total/ICMSTot")
    n_itens = len(inf.findall("det"))
    fl.lr("Qtde. total de itens", str(n_itens), 7)
    fl.lr("Valor total R$", money(t(tot, "vProd")), 7)
    if f(tot, "vDesc"):
        fl.lr("Desconto R$", money(t(tot, "vDesc")), 7)
    acresc = f(tot, "vFrete") + f(tot, "vSeg") + f(tot, "vOutro")
    if acresc:
        fl.lr("Acréscimos (frete/seguro/outros) R$", money(acresc), 7)
    fl.lr("Valor a Pagar R$", money(t(tot, "vNF")), 8, True)
    fl.gap(0.8)
    fl.lr("FORMA DE PAGAMENTO", "VALOR PAGO R$", 6.5, True)
    for dp in inf.findall("pag/detPag"):
        tp = t(dp, "tPag")
        fl.lr(t(dp, "xPag") or T_PAG.get(tp, tp), money(t(dp, "vPag")), 7)
    if f(inf, "pag/vTroco"):
        fl.lr("Troco R$", money(t(inf, "pag/vTroco")), 7)
    fl.sep()

    # --- tributos
    if f(tot, "vTotTrib"):
        fl.lr("Informação dos Tributos Totais Incidentes (Lei Federal 12.741/2012) R$",
              money(t(tot, "vTotTrib")), 6.3)
    ib = inf.find("total/IBSCBSTot")
    if ib is not None:
        fl.lr("IBS R$", money(t(ib, "gIBS/vIBS") or "0"), 6.3)
        fl.lr("CBS R$", money(t(ib, "gCBS/vCBS") or "0"), 6.3)
    if f(tot, "vTotTrib") or ib is not None:
        fl.sep()

    # --- consulta
    ch = only_digits(inf.get("Id", ""))
    url = t(root, ".//infNFeSupl/urlChave") or "o site da SEFAZ autorizadora"
    fl.text("Consulte pela Chave de Acesso em", 6.8, True, "center")
    fl.text(url, 6.5, False, "center")
    fl.text(chave(ch), 7.2, True, "center")
    fl.sep()

    # --- consumidor
    d = inf.find("dest")
    if d is None:
        fl.text("CONSUMIDOR NÃO IDENTIFICADO", 7, True, "center")
    else:
        doc = t(d, "CNPJ") or t(d, "CPF")
        lab = "CNPJ" if t(d, "CNPJ") else ("CPF" if t(d, "CPF") else "ID Estrangeiro")
        fl.text(f"CONSUMIDOR - {lab}: {cnpj_cpf(doc) if doc else t(d, 'idEstrangeiro')}",
                7, True, "center")
        if t(d, "xNome"):
            fl.text(t(d, "xNome"), 6.8, False, "center")
        e = d.find("enderDest")
        if e is not None:
            fl.text(f"{t(e, 'xLgr')}, {t(e, 'nro')} {t(e, 'xBairro')} - {t(e, 'xMun')}/{t(e, 'UF')}",
                    6.5, False, "center")
    fl.sep()

    # --- identificacao
    fl.text(f"NFC-e nº {t(inf, 'ide/nNF').zfill(9)}  Série {t(inf, 'ide/serie').zfill(3)}  "
            f"{dt_br(t(inf, 'ide/dhEmi'))}", 7, True, "center")
    prot = root.find(".//protNFe/infProt")
    if prot is not None:
        fl.text(f"Protocolo de autorização: {t(prot, 'nProt')}", 6.8, False, "center")
        fl.text(f"Data de autorização: {dt_br(t(prot, 'dhRecbto'))}", 6.8, False, "center")
    elif tpemis == "9":
        fl.text("Via consumidor - EMITIDA EM CONTINGÊNCIA", 6.8, True, "center")
    qr = t(root, ".//infNFeSupl/qrCode")
    if qr:
        fl.qr(qr, 32)
    fl.sep()

    # --- totalizador por aliquota de ICMS
    if (opts.get("totalizador") or "nao") != "nao":
        fl.text("TOTAL POR ALÍQUOTA DE ICMS", 6.8, True, "center")
        fl.lr("Alíquota (itens)", "Total R$ / ICMS R$", 6.3, True)
        st, si = 0.0, 0.0
        for g in aliq_totals(inf):
            fl.lr(f"{g['aliq']} ({g['itens']})", f"{money(g['total'])} / {money(g['icms'])}", 6.5)
            st += g["total"]
            si += g["icms"]
        fl.lr("TOTAL", f"{money(st)} / {money(si)}", 6.8, True)
        fl.sep()

    # --- informacoes adicionais
    ad = inf.find("infAdic")
    if t(ad, "infCpl"):
        fl.text("INFORMAÇÕES COMPLEMENTARES", 6.5, True)
        fl.text(t(ad, "infCpl"), 6.2)
    if t(ad, "infAdFisco"):
        fl.text("DE INTERESSE DO FISCO", 6.5, True)
        fl.text(t(ad, "infAdFisco"), 6.2)
    for o in (ad.findall("obsCont") if ad is not None else []):
        fl.text(f"{o.get('xCampo', '')}: {t(o, 'xTexto')}", 6.2)
    fl.gap(1.5)
    fl.text(f"Impresso em {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}", 5.5, False, "center")
    fl.gap(M)


def render_nfce(c, root, opts, cancelada=False):
    inf = find_infnfe(root)
    # 1) medir altura
    m = Flow(Pen(c, 1000, measure=True))
    _draw(m, root, inf, opts, cancelada)
    h = m.y
    wm = "CANCELADA" if cancelada else ("SEM VALOR FISCAL" if t(inf, "ide/tpAmb") == "2" else "")
    prot = root.find(".//protNFe/infProt")
    if not wm and t(prot, "cStat") in ("101", "151", "135", "155"):
        wm = "CANCELADA"

    if opts.get("nfce_a4"):
        pw, ph = 210.0, 297.0
        c.setPageSize((pw * mm, ph * mm))
        scale = min(1.0, (ph - 16) / h)
        c.saveState()
        ox = (pw - RW * scale) / 2
        oy = 8 + h * scale  # topo do recibo a 8 mm do topo
        c.translate(ox * mm, (ph - oy) * mm)
        c.scale(scale, scale)
        pen = Pen(c, h)
        pen.rect(0, 0, RW, h, lw=0.3)
        _draw(Flow(pen), root, inf, opts, cancelada)
        pen.watermark(wm, RW, size=30)
        c.restoreState()
    else:
        c.setPageSize((RW * mm, h * mm))
        pen = Pen(c, h)
        _draw(Flow(pen), root, inf, opts, cancelada)
        pen.watermark(wm, RW, size=30)
    c.showPage()
    return 1
