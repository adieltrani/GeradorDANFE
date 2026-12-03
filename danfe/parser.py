"""Identificacao dos documentos fiscais e leitura das fontes (pastas, zip, texto)."""
from __future__ import annotations

import os
import re
import zipfile

from .utils import parse_xml, t, f, only_digits, info_chave, MODELOS, T_EVENTO

KIND_LABEL = {
    "nfe": "NF-e", "nfce": "NFC-e", "nfse": "NFS-e",
    "evento": "Evento", "evento_nfse": "Evento NFS-e",
}

CANCEL_EVENTS = {"110111", "110112", "101101", "105102"}


# ---------------------------------------------------------------- deteccao

def find_infnfe(root):
    if root.tag == "infNFe":
        return root
    return root.find(".//infNFe")


def detect(root) -> str:
    tag = root.tag
    if tag in ("nfeProc", "NFe", "infNFe") or root.find(".//infNFe") is not None:
        inf = find_infnfe(root)
        if inf is not None:
            return "nfce" if t(inf, "ide/mod") == "65" else "nfe"
    if tag in ("NFSe", "infNFSe") or root.find(".//infNFSe") is not None:
        return "nfse"
    if root.find(".//chNFSe") is not None and root.find(".//infEvento") is not None:
        return "evento_nfse"
    if root.find(".//infEvento") is not None and root.find(".//chNFe") is not None:
        return "evento"
    return ""


def summarize(root, kind: str) -> dict:
    """Resumo usado na lista da interface, no relatorio e na ordenacao."""
    s = {"kind": kind, "tipo": KIND_LABEL.get(kind, kind), "numero": "", "serie": "",
         "emissao": "", "emitente": "", "emit_doc": "", "destinatario": "",
         "valor": 0.0, "chave": "", "situacao": "", "ref_chave": "", "evento": ""}

    if kind in ("nfe", "nfce"):
        inf = find_infnfe(root)
        s["chave"] = only_digits(inf.get("Id", ""))
        s["numero"] = t(inf, "ide/nNF")
        s["serie"] = t(inf, "ide/serie")
        s["emissao"] = t(inf, "ide/dhEmi") or t(inf, "ide/dEmi")
        s["emitente"] = t(inf, "emit/xNome")
        s["emit_doc"] = t(inf, "emit/CNPJ") or t(inf, "emit/CPF")
        s["destinatario"] = t(inf, "dest/xNome") or (
            "CONSUMIDOR NÃO IDENTIFICADO" if kind == "nfce" else "")
        s["valor"] = f(inf, "total/ICMSTot/vNF")
        prot = root.find(".//protNFe/infProt")
        cstat = t(prot, "cStat")
        if t(inf, "ide/tpAmb") == "2":
            s["situacao"] = "Homologacao"
        elif cstat in ("100", "150"):
            s["situacao"] = "Autorizada"
        elif cstat in ("101", "151", "135", "155"):
            s["situacao"] = "Cancelada"
        elif cstat in ("110", "301", "302", "303"):
            s["situacao"] = "Denegada"
        elif t(inf, "ide/tpEmis") in ("9", "4", "5"):
            s["situacao"] = "Contingencia"
        else:
            s["situacao"] = "Sem protocolo"

    elif kind == "nfse":
        inf = root if root.tag == "infNFSe" else root.find(".//infNFSe")
        dps = inf.find(".//infDPS")
        s["chave"] = only_digits(inf.get("Id", ""))
        s["numero"] = t(inf, "nNFSe")
        s["serie"] = t(dps, "serie")
        s["emissao"] = t(dps, "dhEmi") or t(inf, "dhProc")
        s["emitente"] = t(inf, "emit/xNome") or t(dps, "prest/xNome")
        s["emit_doc"] = t(inf, "emit/CNPJ") or t(inf, "emit/CPF")
        s["destinatario"] = t(dps, "toma/xNome")
        s["valor"] = f(dps, "valores/vServPrest/vServ")
        st = t(inf, "cStat")
        s["situacao"] = "Homologacao" if t(dps, "tpAmb") == "2" else (
            "Autorizada" if st in ("100", "101", "102", "103", "") else f"cStat {st}")

    elif kind == "evento":
        inf = root.find(".//evento/infEvento")
        if inf is None:
            inf = root.find(".//infEvento")
        ch = t(inf, "chNFe")
        ic = info_chave(ch)
        tp = t(inf, "tpEvento")
        s["chave"] = only_digits(inf.get("Id", "")) or ch
        s["ref_chave"] = ch
        s["evento"] = tp
        s["tipo"] = f"Evento {MODELOS.get(ic.get('mod', ''), '')}".strip()
        s["numero"] = ic.get("numero", "")
        s["serie"] = ic.get("serie", "")
        s["emissao"] = t(inf, "dhEvento")
        s["emit_doc"] = ic.get("cnpj", "") or t(inf, "CNPJ")
        s["emitente"] = f"CNPJ {s['emit_doc']}"
        s["destinatario"] = T_EVENTO.get(tp, t(inf, "detEvento/descEvento") or tp)
        ret = root.find(".//retEvento/infEvento")
        cst = t(ret, "cStat")
        s["situacao"] = "Registrado" if cst in ("135", "136", "155") else (
            f"cStat {cst}" if cst else "Sem retorno")

    elif kind == "evento_nfse":
        inf = root.find(".//infEvento")
        ch = t(root, ".//chNFSe")
        tp = ""
        ped = root.find(".//infPedReg")
        if ped is not None:
            for ch_el in ped:
                if re.match(r"^e\d{6}$", ch_el.tag):
                    tp = ch_el.tag[1:]
        s["chave"] = only_digits((inf.get("Id", "") if inf is not None else "")) or ch
        s["ref_chave"] = ch
        s["evento"] = tp
        s["tipo"] = "Evento NFS-e"
        s["emissao"] = t(root, ".//dhEvento") or t(root, ".//dhProc")
        s["emit_doc"] = t(root, ".//infPedReg/CNPJAutor") or t(root, ".//CNPJAutor")
        s["emitente"] = f"CNPJ {s['emit_doc']}" if s["emit_doc"] else ""
        s["destinatario"] = T_EVENTO.get(tp, t(root, ".//xDesc") or tp)
        s["situacao"] = "Registrado"
    return s


# ---------------------------------------------------------------- fontes

def read_source(src) -> bytes:
    kind = src[0]
    if kind == "file":
        with open(src[1], "rb") as fh:
            return fh.read()
    if kind == "zip":
        with zipfile.ZipFile(src[1]) as z:
            return z.read(src[2])
    return src[1]  # ("bytes", data)


def iter_path(path: str, recursive: bool = True):
    """Gera (source, nome) para cada XML de uma pasta/arquivo, incluindo dentro de .zip."""
    if os.path.isfile(path):
        low = path.lower()
        if low.endswith(".xml"):
            yield ("file", path), os.path.basename(path)
        elif low.endswith(".zip"):
            try:
                with zipfile.ZipFile(path) as z:
                    for m in z.namelist():
                        if m.lower().endswith(".xml"):
                            yield ("zip", path, m), os.path.basename(m)
            except zipfile.BadZipFile:
                return
        return
    if not os.path.isdir(path):
        return
    if recursive:
        for dirpath, _dirs, files in os.walk(path):
            for fn in sorted(files):
                yield from iter_path(os.path.join(dirpath, fn), False)
    else:
        for fn in sorted(os.listdir(path)):
            full = os.path.join(path, fn)
            if os.path.isfile(full):
                yield from iter_path(full, False)


_ROOT_RE = re.compile(
    r"<(?:[\w]+:)?(nfeProc|NFe|NFSe|procEventoNFe|evento|procEventoNFSe)[\s>]")


def _split_body(body: str) -> list[str]:
    out, pos = [], 0
    while True:
        m = _ROOT_RE.search(body, pos)
        if not m:
            break
        name = m.group(1)
        open_re = re.compile(rf"<(?:\w+:)?{name}[\s>]")
        close_re = re.compile(rf"</(?:\w+:)?{name}\s*>")
        depth, scan = 1, m.end()
        while depth > 0:
            o = open_re.search(body, scan)
            c = close_re.search(body, scan)
            if not c:
                break
            if o and o.start() < c.start():
                depth += 1
                scan = o.end()
            else:
                depth -= 1
                scan = c.end()
        if depth > 0:
            out.append(body[m.start():])
            break
        out.append(body[m.start():scan])
        pos = scan
    return out


def split_xml_text(text: str) -> list[str]:
    """Separa um texto colado que pode conter varios XMLs concatenados."""
    text = text.strip().lstrip("\ufeff")
    if not text or "<" not in text:
        return []
    out = []
    for p in re.split(r"(?=<\?xml)", text):
        body = re.sub(r"^<\?xml[^>]*\?>", "", p.strip()).strip()
        if not body:
            continue
        docs = _split_body(body)
        out.extend(docs if docs else [body])
    return [x.strip() for x in out if x.strip()]


def load_bytes(data: bytes, src, name: str):
    """Retorna (root, kind, resumo) ou levanta ValueError."""
    try:
        root = parse_xml(data)
    except Exception as e:  # noqa
        raise ValueError(f"XML invalido: {e}")
    kind = detect(root)
    if not kind:
        raise ValueError(f"Tipo de documento nao suportado (raiz <{root.tag}>)")
    s = summarize(root, kind)
    s["source"] = src
    s["nome"] = name
    return s
