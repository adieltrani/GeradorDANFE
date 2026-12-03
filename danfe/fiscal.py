"""Calculos fiscais auxiliares: agrupamento por aliquota de ICMS e cores."""
from __future__ import annotations

from reportlab.lib.colors import Color

from .utils import t, f, money

# tons pasteis (fundo das linhas por aliquota)
PASTEIS = [
    (0.85, 0.93, 1.00),  # azul
    (1.00, 0.89, 0.80),  # pessego
    (0.86, 0.96, 0.86),  # verde
    (0.96, 0.88, 0.98),  # lilas
    (1.00, 0.97, 0.80),  # amarelo
    (0.84, 0.95, 0.95),  # agua
    (0.99, 0.87, 0.90),  # rosa
    (0.92, 0.92, 0.86),  # areia
    (0.88, 0.90, 0.98),  # lavanda
    (0.93, 0.97, 0.84),  # lima
]
SEM_ALIQ = "Sem alíquota"


def icms_group(det):
    imp = det.find("imposto")
    icms = imp.find("ICMS") if imp is not None else None
    if icms is not None and len(icms):
        return icms[0]
    return None


def item_aliq(det) -> str:
    """Chave de agrupamento: '12,00%' ou 'Sem alíquota'."""
    g = icms_group(det)
    p = t(g, "pICMS")
    if p == "":
        return SEM_ALIQ
    return f"{money(p)}%"


def _aliq_sort(k):
    if k == SEM_ALIQ:
        return -1.0
    try:
        return float(k.replace("%", "").replace(".", "").replace(",", "."))
    except ValueError:
        return 0.0


def color_map(inf) -> dict:
    """Aliquota -> cor pastel (ordem crescente de aliquota dentro da nota)."""
    keys = sorted({item_aliq(d) for d in inf.findall("det")}, key=_aliq_sort)
    return {k: Color(*PASTEIS[i % len(PASTEIS)]) for i, k in enumerate(keys)}


def aliq_totals(inf) -> list[dict]:
    """Totais por aliquota de ICMS (valores ja com frete, seguro, outras, desconto, IPI e ST)."""
    groups = {}
    for d in inf.findall("det"):
        p = d.find("prod")
        g = icms_group(d)
        imp = d.find("imposto")
        k = item_aliq(d)
        r = groups.setdefault(k, {"aliq": k, "itens": 0, "prod": 0.0, "frete": 0.0, "seg": 0.0,
                                  "outro": 0.0, "desc": 0.0, "ipi": 0.0, "st": 0.0, "ii": 0.0,
                                  "bc": 0.0, "icms": 0.0})
        r["itens"] += 1
        if t(p, "indTot") != "0":
            r["prod"] += f(p, "vProd")
        r["frete"] += f(p, "vFrete")
        r["seg"] += f(p, "vSeg")
        r["outro"] += f(p, "vOutro")
        r["desc"] += f(p, "vDesc")
        if imp is not None:
            r["ipi"] += f(imp, "IPI/IPITrib/vIPI")
            r["ii"] += f(imp, "II/vII")
        if g is not None:
            r["st"] += f(g, "vICMSST") + f(g, "vFCPST")
            r["bc"] += f(g, "vBC")
            r["icms"] += f(g, "vICMS")
    out = []
    for k in sorted(groups, key=_aliq_sort):
        r = groups[k]
        r["total"] = r["prod"] + r["frete"] + r["seg"] + r["outro"] - r["desc"] + r["ipi"] + r["st"] + r["ii"]
        out.append(r)
    return out
