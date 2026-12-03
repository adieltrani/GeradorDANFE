"""Funcoes de formatacao e acesso a XML."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime

UF_COD = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL",
    "28": "SE", "29": "BA", "31": "MG", "32": "ES", "33": "RJ", "35": "SP", "41": "PR",
    "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF",
    "90": "SUFRAMA", "91": "AMBIENTE NACIONAL",
}

MOD_FRETE = {
    "0": "0-Por conta do Remetente (CIF)",
    "1": "1-Por conta do Destinatário (FOB)",
    "2": "2-Por conta de Terceiros",
    "3": "3-Próprio por conta do Remetente",
    "4": "4-Próprio por conta do Destinatário",
    "9": "9-Sem Ocorrência de Transporte",
}

T_PAG = {
    "01": "Dinheiro", "02": "Cheque", "03": "Cartão de Crédito", "04": "Cartão de Débito",
    "05": "Crédito Loja", "10": "Vale Alimentação", "11": "Vale Refeição",
    "12": "Vale Presente", "13": "Vale Combustivel", "14": "Duplicata Mercantil",
    "15": "Boleto Bancário", "16": "Depósito Bancário", "17": "PIX Dinâmico",
    "18": "Transferência / Carteira Digital", "19": "Fidelidade / Cashback / Crédito Virtual",
    "20": "PIX Estático", "21": "Crédito em Loja", "22": "Pagamento Eletrônico não Informado",
    "90": "Sem Pagamento", "99": "Outros",
}

T_EVENTO = {
    "110110": "Carta de Correção",
    "110111": "Cancelamento",
    "110112": "Cancelamento por Substituição",
    "110140": "EPEC",
    "110130": "Comprovante de Entrega",
    "110131": "Cancelamento do Comprovante de Entrega",
    "210200": "Confirmação da Operação",
    "210210": "Ciência da Operação",
    "210220": "Desconhecimento da Operação",
    "210240": "Operação não Realizada",
    "101101": "Cancelamento de NFS-e",
    "105102": "Cancelamento de NFS-e por Substituição",
    "202201": "Confirmação do Prestador",
    "203202": "Confirmação do Tomador",
    "205208": "Rejeição do Tomador",
}

MODELOS = {"55": "NF-e", "65": "NFC-e", "57": "CT-e", "58": "MDF-e", "67": "CT-e OS"}

# caracteres "bonitos" que nao existem nas fontes padrao -> equivalentes
_TRANS = str.maketrans({
    "–": "-", "—": "-", "‘": "'", "’": "'", "“": '"',
    "”": '"', "•": "*", "…": "...", " ": " ", "\t": " ",
    "\r": " ",
})


def clean(s) -> str:
    """Remove caracteres que a fonte Helvetica (cp1252) nao suporta."""
    if s is None:
        return ""
    s = str(s).translate(_TRANS)
    try:
        s.encode("cp1252")
        return s
    except UnicodeEncodeError:
        return s.encode("cp1252", "replace").decode("cp1252").replace("?", " ")


# ---------------------------------------------------------------- XML

def parse_xml(data: bytes) -> ET.Element:
    """Faz o parse e remove namespaces (tag 'NFe' em vez de '{ns}NFe')."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    data = data.lstrip(b"\xef\xbb\xbf \r\n\t")
    root = ET.fromstring(data)
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def t(el, path: str, default: str = "") -> str:
    """Texto do caminho (ex.: 'emit/enderEmit/xMun')."""
    if el is None:
        return default
    node = el.find(path) if path else el
    if node is None or node.text is None:
        return default
    return node.text.strip()


def f(el, path: str) -> float:
    v = t(el, path)
    try:
        return float(v) if v else 0.0
    except ValueError:
        return 0.0


def has(el, path: str) -> bool:
    return el is not None and el.find(path) is not None


def leaves(el, prefix=""):
    """Lista (caminho, valor) de todos os nos folha - usado em blocos genericos."""
    out = []
    if el is None:
        return out
    for ch in el:
        if ch.tag == "Signature":
            continue
        name = f"{prefix}{ch.tag}"
        if len(ch):
            out.extend(leaves(ch, name + "/"))
        elif ch.text and ch.text.strip():
            out.append((name, ch.text.strip()))
    return out


# ---------------------------------------------------------------- formatos

def money(v, dec: int = 2, blank_zero: bool = False) -> str:
    if v in (None, ""):
        return ""
    try:
        v = float(v)
    except ValueError:
        return str(v)
    if blank_zero and v == 0:
        return ""
    s = f"{v:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def num_flex(v, min_dec: int = 2, max_dec: int = 4) -> str:
    """Numero com casas decimais variaveis (ex.: valor unitario)."""
    if v in (None, ""):
        return ""
    try:
        x = float(v)
    except ValueError:
        return str(v)
    s = f"{x:.{max_dec}f}"
    inteiro, dec = s.split(".")
    dec = dec.rstrip("0")
    if len(dec) < min_dec:
        dec = dec.ljust(min_dec, "0")
    return money(float(f"{inteiro}.{dec or '0'}"), len(dec))


def only_digits(s) -> str:
    return re.sub(r"\D", "", s or "")


def cnpj_cpf(s: str) -> str:
    d = only_digits(s)
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return s or ""


def cep(s: str) -> str:
    d = only_digits(s)
    return f"{d[:5]}-{d[5:]}" if len(d) == 8 else (s or "")


def fone(s: str) -> str:
    d = only_digits(s)
    if len(d) == 11:
        return f"({d[:2]}) {d[2:7]}-{d[7:]}"
    if len(d) == 10:
        return f"({d[:2]}) {d[2:6]}-{d[6:]}"
    return s or ""


def chave(s: str) -> str:
    d = only_digits(s)
    return " ".join(d[i:i + 4] for i in range(0, len(d), 4))


def nnf(s: str) -> str:
    d = only_digits(s).rjust(9, "0")
    return f"{d[:3]}.{d[3:6]}.{d[6:]}"


def parse_dt(s: str):
    if not s:
        return None
    s = s.strip()
    try:
        return datetime.fromisoformat(s[:25] if "T" in s else s[:10])
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(s[:19] if "T" in s else s[:10])
    except ValueError:
        return None


def date_br(s: str) -> str:
    d = parse_dt(s)
    return d.strftime("%d/%m/%Y") if d else (s or "")


def time_br(s: str) -> str:
    d = parse_dt(s)
    return d.strftime("%H:%M:%S") if d and "T" in (s or "") else ""


def dt_br(s: str) -> str:
    d = parse_dt(s)
    if not d:
        return s or ""
    return d.strftime("%d/%m/%Y %H:%M:%S") if "T" in s else d.strftime("%d/%m/%Y")


def safe_filename(s: str, maxlen: int = 150) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", s or "")
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s[:maxlen] or "documento"


def info_chave(ch: str) -> dict:
    """Decompoe a chave de acesso de 44 digitos."""
    d = only_digits(ch)
    if len(d) != 44:
        return {}
    return {
        "uf": UF_COD.get(d[:2], d[:2]), "aamm": f"{d[4:6]}/20{d[2:4]}",
        "cnpj": d[6:20], "mod": d[20:22], "serie": str(int(d[22:25])),
        "numero": str(int(d[25:34])), "tpEmis": d[34],
    }
