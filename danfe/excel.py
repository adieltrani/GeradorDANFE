"""Exportacao das notas (NF-e / NFC-e) para Excel - uma linha por item (layout FSist)."""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .fiscal import icms_group
from .parser import find_infnfe, read_source
from .utils import parse_xml, t, cnpj_cpf, parse_dt, only_digits

TXT, DT, MOEDA, MOEDA4, QTD, ALIQ = "txt", "dt", "moeda", "moeda4", "qtd", "aliq"
FMT = {
    DT: "dd/mm/yyyy hh:mm:ss",
    MOEDA: '"R$" #,##0.00',
    MOEDA4: '"R$" #,##0.00##',
    QTD: "#,##0.00##",
    ALIQ: "0.00##",
}

# (titulo, tipo, largura)
COLUNAS = [
    ("Chave", TXT, 47), ("Número", TXT, 10), ("Emissão", DT, 19),
    ("Emitente CNPJ/CPF", TXT, 19), ("Emitente", TXT, 38),
    ("Destinatário CNPJ/CPF", TXT, 19), ("Destinatário", TXT, 38),
    ("Transportador CNPJ/CPF", TXT, 19), ("Transportador", TXT, 30),
    ("Total BC do ICMS", MOEDA, 15), ("Total ICMS", MOEDA, 13), ("Total BC do ICMS ST", MOEDA, 15),
    ("Total ICMS ST", MOEDA, 13), ("Total produtos e serviços", MOEDA, 16),
    ("Total Desconto", MOEDA, 13), ("Total NF-e", MOEDA, 15),
    ("Item", TXT, 6), ("Código do produto", TXT, 16), ("Código de Barras", TXT, 15),
    ("Descrição do produto", TXT, 45), ("Qtd", QTD, 10), ("Valor Unitário", MOEDA4, 14),
    ("Valor Produto", MOEDA, 14), ("Valor Desconto", MOEDA, 13), ("ICMS CST", TXT, 9),
    ("ICMS Valor da BC", MOEDA, 14), ("ICMS Alíquota", ALIQ, 11), ("ICMS Valor", MOEDA, 13),
    ("IPI Valor", MOEDA, 12), ("PIS Valor", MOEDA, 12), ("COFINS Valor", MOEDA, 12),
    ("IBS/CBS CST", TXT, 11), ("IBS/CBS Valor BC", MOEDA, 14), ("IBS Alíquota UF", ALIQ, 12),
    ("Valor IBS UF", MOEDA, 12), ("IBS Alíquota Municipal", ALIQ, 14),
    ("Valor IBS Municipal", MOEDA, 13), ("Valor Total IBS", MOEDA, 13), ("CBS Alíquota", ALIQ, 11),
    ("Valor CBS", MOEDA, 12),
]


def _num(el, path):
    v = t(el, path)
    if v == "":
        return None
    try:
        return float(v)
    except ValueError:
        return None


def _rows_from_xml(root):
    inf = find_infnfe(root)
    em, de = inf.find("emit"), inf.find("dest")
    ta = inf.find("transp/transporta")
    tot = inf.find("total/ICMSTot")
    dt = parse_dt(t(inf, "ide/dhEmi") or t(inf, "ide/dEmi"))
    if dt is not None and dt.tzinfo is not None:
        dt = dt.replace(tzinfo=None)
    head = [
        only_digits(inf.get("Id", "")), t(inf, "ide/nNF"), dt,
        cnpj_cpf(t(em, "CNPJ") or t(em, "CPF")), t(em, "xNome"),
        cnpj_cpf(t(de, "CNPJ") or t(de, "CPF")) or t(de, "idEstrangeiro"), t(de, "xNome"),
        cnpj_cpf(t(ta, "CNPJ") or t(ta, "CPF")), t(ta, "xNome"),
        _num(tot, "vBC"), _num(tot, "vICMS"), _num(tot, "vBCST"), _num(tot, "vST"),
        _num(tot, "vProd"), _num(tot, "vDesc"), _num(tot, "vNF"),
    ]
    for det in inf.findall("det"):
        p = det.find("prod")
        imp = det.find("imposto")
        g = icms_group(det)
        pis = imp.find("PIS") if imp is not None else None
        cof = imp.find("COFINS") if imp is not None else None
        pg = pis[0] if pis is not None and len(pis) else None
        cg = cof[0] if cof is not None and len(cof) else None
        ib = imp.find("IBSCBS") if imp is not None else None
        gi = ib.find("gIBSCBS") if ib is not None else None
        yield head + [
            det.get("nItem", "").zfill(3), t(p, "cProd"), t(p, "cEAN"), t(p, "xProd"),
            _num(p, "qCom"), _num(p, "vUnCom"), _num(p, "vProd"), _num(p, "vDesc"),
            t(g, "CST") or t(g, "CSOSN"), _num(g, "vBC"), _num(g, "pICMS"), _num(g, "vICMS"),
            _num(imp, "IPI/IPITrib/vIPI") if imp is not None else None,
            _num(pg, "vPIS"), _num(cg, "vCOFINS"),
            t(ib, "CST"), _num(gi, "vBC"), _num(gi, "gIBSUF/pIBSUF"), _num(gi, "gIBSUF/vIBSUF"),
            _num(gi, "gIBSMun/pIBSMun"), _num(gi, "gIBSMun/vIBSMun"), _num(gi, "vIBS"),
            _num(gi, "gCBS/pCBS"), _num(gi, "gCBS/vCBS"),
        ]


def export_excel(items, path, progress=None, cancel=None):
    """items: resumos da lista (dict com kind/source). Retorna (notas, linhas, ignorados)."""
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Notas")
    for i, (_n, _tp, w) in enumerate(COLUNAS, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"

    hfont = Font(bold=True, color="FFFFFF")
    hfill = PatternFill("solid", fgColor="1F6AA5")
    thin = Side(style="thin", color="D0D5DB")
    border = Border(bottom=thin)
    header = []
    for name, _tp, _w in COLUNAS:
        c = WriteOnlyCell(ws, value=name)
        c.font, c.fill, c.border = hfont, hfill, border
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        header.append(c)
    ws.append(header)

    notas = linhas = ignorados = 0
    total = len(items)
    for k, s in enumerate(items, 1):
        if cancel is not None and cancel.is_set():
            break
        if s["kind"] not in ("nfe", "nfce"):
            ignorados += 1
            continue
        try:
            root = parse_xml(read_source(s["source"]))
        except Exception:  # noqa
            ignorados += 1
            continue
        notas += 1
        for row in _rows_from_xml(root):
            cells = []
            for v, (_n, tp, _w) in zip(row, COLUNAS):
                c = WriteOnlyCell(ws, value=v)
                if tp in FMT and v is not None:
                    c.number_format = FMT[tp]
                cells.append(c)
            ws.append(cells)
            linhas += 1
        if progress and (k % 20 == 0 or k == total):
            progress(k, total)
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUNAS))}{max(linhas + 1, 2)}"
    wb.save(path)
    return notas, linhas, ignorados
