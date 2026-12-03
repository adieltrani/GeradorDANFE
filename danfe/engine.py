"""Processamento em lote: gera PDFs em paralelo (consolidado ou separado)."""
from __future__ import annotations

import csv
import os
import shutil
import tempfile
import threading
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime

from reportlab.pdfgen import canvas as rl_canvas

from .parser import read_source, load_bytes, iter_path, split_xml_text, CANCEL_EVENTS
from .render_evento import render_evento
from .render_nfce import render_nfce
from .render_nfe import render_nfe
from .render_nfse import render_nfse
from .utils import parse_xml, safe_filename, date_br, money, parse_dt

RENDERERS = {
    "nfe": render_nfe, "nfce": render_nfce, "nfse": render_nfse,
    "evento": render_evento, "evento_nfse": render_evento,
}

SORTS = {
    "Ordem de carregamento": None,
    "Data de emissão": lambda s: (parse_dt(s["emissao"]) and parse_dt(s["emissao"]).replace(tzinfo=None)
                                  or datetime.min, s["numero"].zfill(12)),
    "Número": lambda s: (s["tipo"], s["emit_doc"], s["serie"].zfill(5), s["numero"].zfill(12)),
    "Emitente": lambda s: (s["emitente"].upper(), s["numero"].zfill(12)),
    "Tipo de documento": lambda s: (s["tipo"], s["numero"].zfill(12)),
    "Valor": lambda s: (s["valor"],),
}

NAME_PATTERNS = ["Tipo_Número_Emitente", "Chave de acesso", "Nome do XML original",
                 "Emitente_Número"]


# ====================================================================== carga

def load_paths(paths, recursive=True, cancel=None, progress=None):
    """Carrega XMLs de arquivos/pastas/zips. Retorna (itens, erros)."""
    srcs = []
    for p in paths:
        srcs.extend(iter_path(p, recursive))
    items, errors = [], []
    total = len(srcs)
    for i, (src, name) in enumerate(srcs, 1):
        if cancel is not None and cancel.is_set():
            break
        try:
            data = read_source(src)
            items.append(load_bytes(data, src, name))
        except Exception as e:  # noqa
            errors.append((name, str(e)))
        if progress and (i % 25 == 0 or i == total):
            progress(i, total)
    return items, errors


def load_text(text: str):
    items, errors = [], []
    for k, chunk in enumerate(split_xml_text(text), 1):
        data = chunk.encode("utf-8")
        name = f"colado_{datetime.now().strftime('%H%M%S')}_{k}.xml"
        try:
            items.append(load_bytes(data, ("bytes", data), name))
        except Exception as e:  # noqa
            errors.append((name, str(e)))
    return items, errors


def mark_cancellations(items):
    """Marca como canceladas as notas que possuem evento de cancelamento no lote."""
    canc = {s["ref_chave"] for s in items
            if s["kind"] in ("evento", "evento_nfse") and s["evento"] in CANCEL_EVENTS
            and s["situacao"] in ("Registrado",)}
    n = 0
    for s in items:
        if s["kind"] in ("nfe", "nfce", "nfse"):
            if s["chave"] in canc or s["situacao"] == "Cancelada":
                if not s.get("cancelada"):
                    n += 1
                s["cancelada"] = True
                s["situacao"] = "Cancelada"
    return n


# ====================================================================== render (workers)

def _reset_page(c):
    code = getattr(c, "_code", None)
    if isinstance(code, list):
        del code[:]


def render_into(c, item, opts):
    data = read_source(item["source"])
    root = parse_xml(data)
    return RENDERERS[item["kind"]](c, root, opts, cancelada=item.get("cancelada", False))


def _worker_separate(batch, opts):
    out = []
    for item in batch:
        path = item["out"]
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            c = rl_canvas.Canvas(path, pageCompression=1)
            c.setAuthor("Gerador DANFE")
            c.setTitle(os.path.splitext(os.path.basename(path))[0])
            render_into(c, item, opts)
            c.save()
            out.append((item["idx"], True, path))
        except Exception as e:  # noqa
            out.append((item["idx"], False, f"{e}"))
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass
    return out


def _worker_chunk(batch, opts, tmp_path):
    c = rl_canvas.Canvas(tmp_path, pageCompression=1)
    res = []
    pages = 0
    for item in batch:
        try:
            pages += render_into(c, item, opts) or 0
            res.append((item["idx"], True, ""))
        except Exception as e:  # noqa
            _reset_page(c)
            res.append((item["idx"], False, f"{e}"))
    if pages == 0:
        c.showPage()
    c.save()
    return tmp_path, res, pages


# ====================================================================== nomes

def build_name(s, pattern):
    tipo = s["tipo"].replace(" ", "")
    if pattern == "Chave de acesso" and s["chave"]:
        base = s["chave"]
    elif pattern == "Nome do XML original":
        base = os.path.splitext(os.path.basename(s["nome"]))[0]
    elif pattern == "Emitente_Número":
        base = f"{s['emitente'][:60]}_{tipo}_{s['numero']}"
    else:
        base = f"{tipo}_{s['numero']}_{s['emitente'][:60]}"
        if s["kind"] in ("evento", "evento_nfse"):
            base = f"{tipo}_{s['destinatario']}_{s['numero']}_{s['ref_chave'][-8:]}"
    return safe_filename(base)


def plan_outputs(items, out_dir, pattern, subfolder_emit=False):
    used = set()
    for s in items:
        folder = out_dir
        if subfolder_emit:
            folder = os.path.join(out_dir, safe_filename(f"{s['emit_doc']} {s['emitente']}"[:80]))
        base = build_name(s, pattern)
        cand = os.path.join(folder, base + ".pdf")
        k = 2
        while cand.lower() in used:
            cand = os.path.join(folder, f"{base} ({k}).pdf")
            k += 1
        used.add(cand.lower())
        s["out"] = cand


# ====================================================================== relatorio

def write_report(items, path, results=None):
    results = results or {}
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["Tipo", "Número", "Série", "Emissão", "Emitente", "CNPJ/CPF Emitente",
                    "Destinatário / Tomador / Evento", "Valor", "Situação", "Chave",
                    "Chave referenciada", "Arquivo XML", "PDF gerado", "Erro"])
        for s in items:
            ok, info = results.get(s["idx"], (None, ""))
            w.writerow([s["tipo"], s["numero"], s["serie"], date_br(s["emissao"]), s["emitente"],
                        s["emit_doc"], s["destinatario"], money(s["valor"]), s["situacao"],
                        s["chave"], s["ref_chave"], s["nome"],
                        s.get("out", "") if ok else "", "" if ok in (None, True) else info])


# ====================================================================== lote

def run_batch(items, opts, out_dir, mode="consolidado", workers=None, progress=None,
              cancel: threading.Event | None = None, file_name=None):
    """
    items: lista de resumos (dict com kind, source, cancelada, idx, out...).
    mode: 'consolidado' ou 'separado'.
    progress(feitos, total, mensagem)
    Retorna dict(ok, erros, arquivos, tempo, paginas, cancelado).
    """
    t0 = time.time()
    total = len(items)
    os.makedirs(out_dir, exist_ok=True)
    workers = workers or max(1, min(8, (os.cpu_count() or 2) - 1))
    cancel = cancel or threading.Event()
    results, files, pages_total = {}, [], 0
    done = 0

    def tick(n, msg=""):
        nonlocal done
        done += n
        if progress:
            progress(done, total, msg)

    payload = [{k: s[k] for k in ("idx", "kind", "source", "cancelada", "out", "nome") if k in s}
               for s in items]
    for p in payload:
        p.setdefault("cancelada", False)

    use_pool = workers > 1 and total >= 12

    if mode == "separado":
        size = max(1, min(25, total // (workers * 4) or 1))
        batches = [payload[i:i + size] for i in range(0, total, size)]
        if use_pool:
            with ProcessPoolExecutor(max_workers=workers) as ex:
                futs = [ex.submit(_worker_separate, b, opts) for b in batches]
                for fu in as_completed(futs):
                    if cancel.is_set():
                        for x in futs:
                            x.cancel()
                        break
                    try:
                        res = fu.result()
                    except Exception as e:  # noqa
                        res = []
                        tick(0, f"falha em lote: {e}")
                    for idx, ok, info in res:
                        results[idx] = (ok, info)
                        if ok:
                            files.append(info)
                    tick(len(res))
        else:
            for b in batches:
                if cancel.is_set():
                    break
                res = _worker_separate(b, opts)
                for idx, ok, info in res:
                    results[idx] = (ok, info)
                    if ok:
                        files.append(info)
                tick(len(res))
    else:
        name = file_name or f"DANFE_consolidado_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        final = os.path.join(out_dir, name)
        tmpdir = tempfile.mkdtemp(prefix="danfe_", dir=out_dir if os.access(out_dir, os.W_OK) else None)
        try:
            if not use_pool:
                _tmp, res, pg = _worker_chunk(payload, opts, final)
                pages_total += pg
                for idx, ok, info in res:
                    results[idx] = (ok, info)
                tick(len(res))
                if any(ok for ok, _ in results.values()):
                    files.append(final)
                elif os.path.exists(final):
                    os.remove(final)
            else:
                size = max(10, min(60, total // (workers * 3) or 10))
                batches = [payload[i:i + size] for i in range(0, total, size)]
                parts = [None] * len(batches)
                with ProcessPoolExecutor(max_workers=workers) as ex:
                    fmap = {ex.submit(_worker_chunk, b, opts, os.path.join(tmpdir, f"p{k:05d}.pdf")): k
                            for k, b in enumerate(batches)}
                    for fu in as_completed(fmap):
                        if cancel.is_set():
                            for x in fmap:
                                x.cancel()
                            break
                        k = fmap[fu]
                        try:
                            tmp, res, pg = fu.result()
                            parts[k] = tmp if any(ok for _, ok, _ in res) else None
                            pages_total += pg
                        except Exception as e:  # noqa
                            res = [(it["idx"], False, f"falha no lote: {e}") for it in batches[k]]
                        for idx, ok, info in res:
                            results[idx] = (ok, info)
                        tick(len(res))
                if not cancel.is_set():
                    if progress:
                        progress(done, total, "Unindo PDF consolidado...")
                    from pypdf import PdfWriter
                    writer = PdfWriter()
                    for ppath in parts:
                        if ppath:
                            writer.append(ppath)
                    writer.add_metadata({"/Author": "Gerador DANFE", "/Title": "DANFE consolidado"})
                    with open(final, "wb") as fh:
                        writer.write(fh)
                    files.append(final)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    erros = [(s["nome"], results[s["idx"]][1]) for s in items
             if s["idx"] in results and not results[s["idx"]][0]]
    return {
        "ok": sum(1 for v in results.values() if v[0]),
        "erros": erros,
        "arquivos": files,
        "tempo": time.time() - t0,
        "paginas": pages_total,
        "cancelado": cancel.is_set(),
        "results": results,
    }


def render_preview(item, opts, path):
    """Gera o PDF de um unico documento (visualizacao rapida)."""
    c = rl_canvas.Canvas(path, pageCompression=1)
    render_into(c, item, opts)
    c.save()
    return path


def format_exc():
    return traceback.format_exc()
