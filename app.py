"""
Gerador de DANFE / DANFSe a partir de XML
NF-e (55), NFC-e (65), NFS-e Padrao Nacional e eventos (cancelamento, CC-e...).

Execucao:  python app.py
"""
from __future__ import annotations

import json
import multiprocessing
import os
import queue
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import traceback
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk

from danfe import engine
from danfe.excel import export_excel
from danfe.parser import KIND_LABEL
from danfe.utils import money, date_br

APP_NAME = "Gerador de DANFE"
TOTALIZADOR = {"Não gerar": "nao", "No cabeçalho da nota": "cabecalho", "Página no fim da nota": "final"}
VERSION = "1.0"

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(sys.executable)
    RES_DIR = getattr(sys, "_MEIPASS", APP_DIR)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    RES_DIR = APP_DIR
ICON_ICO = os.path.join(RES_DIR, "icone.ico")
ICON_PNG = os.path.join(RES_DIR, "icone.png")


def _config_dir():
    if os.access(APP_DIR, os.W_OK):
        return APP_DIR
    d = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "GeradorDANFE")
    os.makedirs(d, exist_ok=True)
    return d


CONFIG_PATH = os.path.join(_config_dir(), "config.json")
LOG_PATH = os.path.join(_config_dir(), "erros.log")

DEFAULTS = {
    "tema": "Dark", "pasta_xml": "", "pasta_pdf": "", "pasta_logos": "",
    "modo": "Consolidado", "ordem": "Data de emissão", "nome": "Tipo_Número_Emitente",
    "subpastas": True, "sub_emit": False, "eventos": True, "detalhar": True,
    "nfce_a4": False, "relatorio": True, "abrir": True, "duplicados": True,
    "cores": True, "totalizador": "Não gerar",
    "geometry": "1280x780",
}

# ---------------------------------------------------------------- drag & drop opcional
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    class _Base(ctk.CTk, TkinterDnD.DnDWrapper):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.TkdndVersion = TkinterDnD._require(self)

    HAS_DND = True
except Exception:  # noqa
    _Base = ctk.CTk
    HAS_DND = False


# ---------------------------------------------------------------- area de transferencia (Windows)
def clipboard_files() -> list[str]:
    """Arquivos copiados no Explorer (Ctrl+C) - formato CF_HDROP."""
    if os.name != "nt":
        return []
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        user32.OpenClipboard.argtypes = [wintypes.HWND]
        user32.OpenClipboard.restype = wintypes.BOOL
        user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
        user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
        user32.GetClipboardData.argtypes = [wintypes.UINT]
        user32.GetClipboardData.restype = wintypes.HANDLE
        user32.CloseClipboard.restype = wintypes.BOOL
        shell32.DragQueryFileW.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR,
                                           wintypes.UINT]
        shell32.DragQueryFileW.restype = wintypes.UINT
        CF_HDROP = 15
        if not user32.IsClipboardFormatAvailable(CF_HDROP):
            return []
        if not user32.OpenClipboard(None):
            return []
        try:
            h = user32.GetClipboardData(CF_HDROP)
            if not h:
                return []
            n = shell32.DragQueryFileW(h, 0xFFFFFFFF, None, 0)
            out = []
            for i in range(n):
                ln = shell32.DragQueryFileW(h, i, None, 0)
                buf = ctypes.create_unicode_buffer(ln + 1)
                shell32.DragQueryFileW(h, i, buf, ln + 1)
                out.append(buf.value)
            return out
        finally:
            user32.CloseClipboard()
    except Exception:  # noqa
        return []


def open_path(p):
    try:
        if os.name == "nt":
            os.startfile(p)  # noqa
        elif sys.platform == "darwin":
            subprocess.Popen(["open", p])
        else:
            subprocess.Popen(["xdg-open", p])
    except Exception as e:  # noqa
        messagebox.showerror(APP_NAME, f"Não foi possível abrir:\n{p}\n\n{e}")


def log_error(text):
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(f"\n[{datetime.now():%d/%m/%Y %H:%M:%S}]\n{text}\n")
    except OSError:
        pass


# ====================================================================== aplicacao

class App(_Base):
    COLS = [("tipo", "Tipo", 108, "w"), ("numero", "Número", 78, "e"), ("serie", "Série", 52, "center"),
            ("emissao", "Emissão", 86, "center"), ("emitente", "Emitente", 250, "w"),
            ("destinatario", "Destinatário / Tomador / Evento", 230, "w"),
            ("valor", "Valor (R$)", 100, "e"), ("situacao", "Situação", 100, "center")]

    def __init__(self):
        self.cfg = dict(DEFAULTS)
        try:
            with open(CONFIG_PATH, encoding="utf-8") as fh:
                self.cfg.update(json.load(fh))
        except (OSError, ValueError):
            pass
        ctk.set_appearance_mode(self.cfg["tema"])
        ctk.set_default_color_theme("blue")
        super().__init__()
        self.title(f"{APP_NAME} {VERSION}")
        self._set_icon()
        self.geometry(self.cfg.get("geometry") or DEFAULTS["geometry"])
        self.minsize(1080, 640)

        self.items: list[dict] = []
        self.keys: set = set()
        self.q: queue.Queue = queue.Queue()
        self.cancel_ev = threading.Event()
        self.busy = False
        self.sort_state = (None, False)

        self.f_title = ctk.CTkFont(family="Segoe UI", size=20, weight="bold")
        self.f_h = ctk.CTkFont(family="Segoe UI", size=13, weight="bold")
        self.f = ctk.CTkFont(family="Segoe UI", size=12)
        self.f_small = ctk.CTkFont(family="Segoe UI", size=11)

        self._build()
        self._style_tree()
        self.bind_all("<Control-v>", self._on_ctrl_v)
        self.bind_all("<Control-V>", self._on_ctrl_v)
        self.bind_all("<Control-o>", lambda e: self.add_files())
        self.bind_all("<Control-g>", lambda e: self.generate())
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        if HAS_DND:
            try:
                self.drop_target_register(DND_FILES)
                self.dnd_bind("<<Drop>>", self._on_drop)
            except Exception:  # noqa
                pass
        self.after(80, self._poll)

    # ------------------------------------------------------------------ UI
    def _set_icon(self):
        def apply():
            try:
                if os.name == "nt" and os.path.isfile(ICON_ICO):
                    self.iconbitmap(ICON_ICO)
                elif os.path.isfile(ICON_PNG):
                    self._icon_img = tk.PhotoImage(file=ICON_PNG)
                    self.iconphoto(True, self._icon_img)
            except Exception:  # noqa
                pass
        apply()
        self.after(300, apply)  # o CustomTkinter troca o icone logo apos abrir

    def _card(self, parent, **grid):
        fr = ctk.CTkFrame(parent, corner_radius=10)
        fr.grid(**grid)
        return fr

    def _build(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)
        self.grid_rowconfigure(2, weight=1)
        pad = 12

        # ---------- topo
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.grid(row=0, column=0, columnspan=2, sticky="ew", padx=pad, pady=(pad, 4))
        top.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(top, text="Gerador de DANFE", font=self.f_title).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(top, text="   NF-e  ·  NFC-e  ·  NFS-e Nacional  ·  Eventos",
                     font=self.f, text_color=("gray40", "gray60")).grid(row=0, column=1, sticky="w")
        self.sw_theme = ctk.CTkSwitch(top, text="Modo noturno", font=self.f, command=self._toggle_theme)
        self.sw_theme.grid(row=0, column=2, sticky="e")
        if ctk.get_appearance_mode() == "Dark":
            self.sw_theme.select()

        # ---------- origem
        org = self._card(self, row=1, column=0, columnspan=2, sticky="ew", padx=pad, pady=4)
        org.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(org, text="Local dos XMLs", font=self.f_h).grid(row=0, column=0, padx=(14, 8), pady=12)
        self.e_xml = ctk.CTkEntry(org, font=self.f, placeholder_text="Pasta com os XMLs (aceita .zip)")
        self.e_xml.grid(row=0, column=1, sticky="ew", pady=12)
        if self.cfg["pasta_xml"]:
            self.e_xml.insert(0, self.cfg["pasta_xml"])
        self.e_xml.bind("<Return>", lambda e: self.load_folder())
        ctk.CTkButton(org, text="Procurar", width=90, font=self.f,
                      command=self._pick_xml_dir).grid(row=0, column=2, padx=(8, 4))
        ctk.CTkButton(org, text="Recarregar", width=110, font=self.f,
                      command=self.load_folder).grid(row=0, column=3, padx=4)
        self.cb_sub = ctk.CTkCheckBox(org, text="Subpastas", font=self.f, width=20)
        self.cb_sub.grid(row=0, column=4, padx=8)
        if self.cfg["subpastas"]:
            self.cb_sub.select()
        sep = ctk.CTkFrame(org, width=2, height=26, fg_color=("gray80", "gray30"))
        sep.grid(row=0, column=5, padx=6)
        ctk.CTkButton(org, text="+ Arquivos", width=96, font=self.f, fg_color="transparent",
                      border_width=1, text_color=("gray10", "gray90"),
                      command=self.add_files).grid(row=0, column=6, padx=4)
        ctk.CTkButton(org, text="Colar  Ctrl+V", width=110, font=self.f, fg_color="transparent",
                      border_width=1, text_color=("gray10", "gray90"),
                      command=self.paste_xml).grid(row=0, column=7, padx=(4, 14))

        # ---------- lista
        lst = self._card(self, row=2, column=0, sticky="nsew", padx=(pad, 6), pady=4)
        lst.grid_columnconfigure(0, weight=1)
        lst.grid_rowconfigure(1, weight=1)
        bar = ctk.CTkFrame(lst, fg_color="transparent")
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(10, 6))
        bar.grid_columnconfigure(1, weight=1)
        self.e_filter = ctk.CTkEntry(bar, width=240, font=self.f, placeholder_text="Filtrar (número, emitente, valor...)")
        self.e_filter.grid(row=0, column=0, sticky="w")
        self.e_filter.bind("<KeyRelease>", lambda e: self._refresh_tree())
        self.lb_stats = ctk.CTkLabel(bar, text="Nenhum documento carregado", font=self.f_small,
                                     text_color=("gray35", "gray65"))
        self.lb_stats.grid(row=0, column=1, sticky="e", padx=(10, 0))

        tree_fr = tk.Frame(lst, bd=0, highlightthickness=0)
        tree_fr.grid(row=1, column=0, sticky="nsew", padx=(10, 0), pady=0)
        tree_fr.grid_rowconfigure(0, weight=1)
        tree_fr.grid_columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(tree_fr, columns=[c[0] for c in self.COLS], show="headings",
                                 style="D.Treeview", selectmode="extended")
        for key, title, w, anchor in self.COLS:
            self.tree.heading(key, text=title, command=lambda k=key: self._sort_by(k))
            self.tree.column(key, width=w, minwidth=40, anchor=anchor,
                             stretch=key in ("emitente", "destinatario"))
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree_fr = tree_fr
        sb = ctk.CTkScrollbar(lst, command=self.tree.yview)
        sb.grid(row=1, column=1, sticky="ns", padx=(2, 6))
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<Double-1>", lambda e: self.preview())
        self.tree.bind("<Delete>", lambda e: self.remove_selected())
        self.tree.bind("<Control-a>", lambda e: self.tree.selection_set(self.tree.get_children()))
        self.tree.bind("<Return>", lambda e: self.preview())

        acts = ctk.CTkFrame(lst, fg_color="transparent")
        acts.grid(row=2, column=0, columnspan=2, sticky="ew", padx=10, pady=10)
        ghost = dict(fg_color="transparent", border_width=1, text_color=("gray10", "gray90"),
                     font=self.f_small, height=28)
        ctk.CTkButton(acts, text="Visualizar (duplo clique)", width=160, command=self.preview,
                      **ghost).pack(side="left")
        ctk.CTkButton(acts, text="Remover selecionados", width=150, command=self.remove_selected,
                      **ghost).pack(side="left", padx=6)
        ctk.CTkButton(acts, text="Limpar lista", width=100, command=self.clear,
                      **ghost).pack(side="left")
        ctk.CTkButton(acts, text="Exportar lista (CSV)", width=140, command=self.export_list,
                      **ghost).pack(side="right")
        hint = "Dica: arraste arquivos/pastas para a janela" if HAS_DND else \
            "Dica: copie XMLs no Explorer e use Ctrl+V aqui"
        ctk.CTkLabel(acts, text=hint, font=self.f_small, text_color=("gray45", "gray55")).pack(
            side="right", padx=12)

        # ---------- painel direito
        side = ctk.CTkScrollableFrame(self, corner_radius=10, width=318)
        side.grid(row=2, column=1, sticky="nsew", padx=(6, pad), pady=4)
        side.grid_columnconfigure(0, weight=1)
        r = 0

        def head(text):
            nonlocal r
            ctk.CTkLabel(side, text=text, font=self.f_h).grid(row=r, column=0, sticky="w", padx=8,
                                                              pady=(12 if r else 6, 2))
            r += 1

        head("Salvar PDFs em")
        dst = ctk.CTkFrame(side, fg_color="transparent")
        dst.grid(row=r, column=0, sticky="ew", padx=6)
        dst.grid_columnconfigure(0, weight=1)
        r += 1
        self.e_out = ctk.CTkEntry(dst, font=self.f, placeholder_text="Pasta de destino")
        self.e_out.grid(row=0, column=0, sticky="ew")
        if self.cfg["pasta_pdf"]:
            self.e_out.insert(0, self.cfg["pasta_pdf"])
        ctk.CTkButton(dst, text="...", width=34, font=self.f,
                      command=lambda: self._pick_dir(self.e_out)).grid(row=0, column=1, padx=(6, 0))
        ctk.CTkButton(dst, text="Abrir", width=50, font=self.f, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"),
                      command=lambda: self.e_out.get() and open_path(self.e_out.get())).grid(
            row=0, column=2, padx=(6, 0))

        head("Exportação")
        self.seg_mode = ctk.CTkSegmentedButton(side, values=["Consolidado", "Separado"], font=self.f,
                                               command=lambda v: self._mode_changed())
        self.seg_mode.grid(row=r, column=0, sticky="ew", padx=6)
        self.seg_mode.set(self.cfg["modo"] if self.cfg["modo"] in ("Consolidado", "Separado") else "Consolidado")
        r += 1
        self.lb_mode = ctk.CTkLabel(side, text="", font=self.f_small, text_color=("gray40", "gray60"),
                                    justify="left", wraplength=280)
        self.lb_mode.grid(row=r, column=0, sticky="w", padx=8, pady=(2, 0))
        r += 1

        def opt_row(label, values, current):
            nonlocal r
            fr = ctk.CTkFrame(side, fg_color="transparent")
            fr.grid(row=r, column=0, sticky="ew", padx=6, pady=(8, 0))
            fr.grid_columnconfigure(1, weight=1)
            ctk.CTkLabel(fr, text=label, font=self.f, width=110, anchor="w").grid(row=0, column=0, sticky="w")
            om = ctk.CTkOptionMenu(fr, values=values, font=self.f, dropdown_font=self.f)
            om.grid(row=0, column=1, sticky="ew")
            om.set(current if current in values else values[0])
            r += 1
            return om

        self.om_sort = opt_row("Ordenar por", list(engine.SORTS.keys()), self.cfg["ordem"])
        self.om_name = opt_row("Nome do arquivo", engine.NAME_PATTERNS, self.cfg["nome"])
        self.om_tot = opt_row("Totalizador ICMS", list(TOTALIZADOR), self.cfg.get("totalizador", "Não gerar"))

        head("Opções")
        self.cbs = {}
        opts = [("cores", "Cores pastel por alíquota de ICMS nos itens"),
                ("sub_emit", "Subpasta por emitente (separado)"),
                ("eventos", "Gerar comprovante dos eventos"),
                ("detalhar", "Detalhar lote, PIS/COFINS e IBS/CBS por item"),
                ("nfce_a4", "NFC-e em página A4 (padrão: bobina 80mm)"),
                ("duplicados", "Ignorar XML duplicado (mesma chave)"),
                ("relatorio", "Gerar relatório CSV do lote"),
                ("abrir", "Abrir pasta ao concluir")]
        for key, label in opts:
            cb = ctk.CTkCheckBox(side, text=label, font=self.f_small, checkbox_width=18, checkbox_height=18)
            cb.grid(row=r, column=0, sticky="w", padx=8, pady=2)
            if self.cfg.get(key):
                cb.select()
            self.cbs[key] = cb
            r += 1
        self.cb_only_sel = ctk.CTkCheckBox(side, text="Somente os selecionados na lista", font=self.f_small,
                                           checkbox_width=18, checkbox_height=18)
        self.cb_only_sel.grid(row=r, column=0, sticky="w", padx=8, pady=2)
        r += 1

        head("Logotipos (opcional)")
        lg = ctk.CTkFrame(side, fg_color="transparent")
        lg.grid(row=r, column=0, sticky="ew", padx=6)
        lg.grid_columnconfigure(0, weight=1)
        r += 1
        self.e_logo = ctk.CTkEntry(lg, font=self.f_small, placeholder_text="Pasta com <CNPJ>.png / .jpg")
        self.e_logo.grid(row=0, column=0, sticky="ew")
        if self.cfg["pasta_logos"]:
            self.e_logo.insert(0, self.cfg["pasta_logos"])
        ctk.CTkButton(lg, text="...", width=34, font=self.f,
                      command=lambda: self._pick_dir(self.e_logo)).grid(row=0, column=1, padx=(6, 0))

        # ---------- rodape
        bot = self._card(self, row=3, column=0, columnspan=2, sticky="ew", padx=pad, pady=(4, pad))
        bot.grid_columnconfigure(0, weight=1)
        self.pb = ctk.CTkProgressBar(bot, height=8)
        self.pb.grid(row=0, column=0, sticky="ew", padx=(16, 12), pady=(14, 2))
        self.pb.set(0)
        self.lb_status = ctk.CTkLabel(bot, text="Pronto.", font=self.f_small, anchor="w",
                                      text_color=("gray35", "gray65"))
        self.lb_status.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 10))
        self.bt_cancel = ctk.CTkButton(bot, text="Cancelar", width=100, font=self.f, state="disabled",
                                       fg_color="transparent", border_width=1,
                                       text_color=("gray10", "gray90"), command=self.cancel)
        self.bt_cancel.grid(row=0, column=1, rowspan=2, padx=6, pady=12)
        self.bt_xls = ctk.CTkButton(bot, text="Gerar Excel", width=130, height=40, font=self.f_h,
                                    fg_color=("#2e7d4f", "#2e7d4f"), hover_color=("#256940", "#256940"),
                                    command=self.export_excel)
        self.bt_xls.grid(row=0, column=2, rowspan=2, padx=6, pady=12)
        self.bt_go = ctk.CTkButton(bot, text="Gerar PDFs", width=170, height=40,
                                   font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
                                   command=self.generate)
        self.bt_go.grid(row=0, column=3, rowspan=2, padx=(6, 16), pady=12)
        self._mode_changed()

    def _style_tree(self):
        dark = ctk.get_appearance_mode() == "Dark"
        bg = "#1e1f22" if dark else "#ffffff"
        alt = "#25262a" if dark else "#f6f7f9"
        fg = "#e4e6eb" if dark else "#1c1e21"
        hbg = "#2b2d31" if dark else "#eceef1"
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure("D.Treeview", background=bg, fieldbackground=bg, foreground=fg, rowheight=26,
                     borderwidth=0, relief="flat", font=("Segoe UI", 10))
        st.configure("D.Treeview.Heading", background=hbg, foreground=fg, relief="flat", borderwidth=0,
                     font=("Segoe UI", 10, "bold"), padding=(6, 6))
        st.map("D.Treeview", background=[("selected", "#1f6aa5")], foreground=[("selected", "#ffffff")])
        st.map("D.Treeview.Heading", background=[("active", hbg)])
        st.layout("D.Treeview", [("D.Treeview.treearea", {"sticky": "nswe"})])
        self.tree.tag_configure("odd", background=alt)
        self.tree.tag_configure("even", background=bg)
        self.tree.tag_configure("canc", foreground="#ff6b6b" if dark else "#c0392b")
        self.tree.tag_configure("homol", foreground="#f0a500" if dark else "#b9770e")
        self.tree.tag_configure("evento", foreground="#9aa0a6" if dark else "#6b7280")
        self.tree_fr.configure(bg=bg)

    def _toggle_theme(self):
        mode = "Dark" if self.sw_theme.get() else "Light"
        ctk.set_appearance_mode(mode)
        self.cfg["tema"] = mode
        self._style_tree()

    def _mode_changed(self):
        sep = self.seg_mode.get() == "Separado"
        self.lb_mode.configure(text="Um arquivo PDF por nota." if sep else
                               "Um único PDF com todas as notas, uma após a outra.")
        self.om_name.configure(state="normal" if sep else "disabled")

    def _pick_dir(self, entry):
        d = filedialog.askdirectory(initialdir=entry.get() or os.path.expanduser("~"))
        if d:
            entry.delete(0, "end")
            entry.insert(0, os.path.normpath(d))

    def _pick_xml_dir(self):
        d = filedialog.askdirectory(initialdir=self.e_xml.get() or os.path.expanduser("~"))
        if d:
            self.e_xml.delete(0, "end")
            self.e_xml.insert(0, os.path.normpath(d))
            self.load_folder()

    def _status(self, text):
        self.lb_status.configure(text=text)

    # ------------------------------------------------------------------ carga
    def load_folder(self):
        p = self.e_xml.get().strip().strip('"')
        if not p or not os.path.exists(p):
            messagebox.showwarning(APP_NAME, "Informe uma pasta de XMLs válida.")
            return
        self._load_async([p], replace=True)

    def add_files(self):
        fs = filedialog.askopenfilenames(title="Selecione XMLs ou ZIPs",
                                         filetypes=[("XML / ZIP", "*.xml *.zip"), ("Todos", "*.*")])
        if fs:
            self._load_async(list(fs))

    def _load_async(self, paths, replace=False):
        if self.busy:
            return
        self._set_busy(True, "Lendo XMLs...")
        rec = bool(self.cb_sub.get())

        def work():
            try:
                items, errs = engine.load_paths(
                    paths, rec, self.cancel_ev,
                    progress=lambda i, n: self.q.put(("load_prog", i, n)))
                self.q.put(("loaded", items, errs, replace))
            except Exception:  # noqa
                self.q.put(("error", traceback.format_exc()))
        threading.Thread(target=work, daemon=True).start()

    def _on_ctrl_v(self, event=None):
        w = self.focus_get()
        if isinstance(w, (tk.Entry, tk.Text)):
            return None  # colagem normal dentro de campos de texto
        self.paste_xml()
        return "break"

    def paste_xml(self):
        if self.busy:
            return
        files = clipboard_files()
        if files:
            self._load_async(files)
            return
        try:
            txt = self.clipboard_get()
        except tk.TclError:
            txt = ""
        txt = (txt or "").strip()
        if not txt:
            self._status("Área de transferência vazia. Copie XMLs (arquivos ou conteúdo) e tente de novo.")
            return
        lines = [ln.strip().strip('"') for ln in txt.splitlines() if ln.strip()]
        if lines and all(os.path.exists(ln) for ln in lines):
            self._load_async(lines)
            return
        items, errs = engine.load_text(txt)
        if not items and not errs:
            self._status("O conteúdo colado não parece ser um XML de documento fiscal.")
            return
        self._add_items(items, errs, origem="colados")

    def _on_drop(self, event):
        paths = list(self.tk.splitlist(event.data))
        if paths:
            self._load_async(paths)

    def _add_items(self, items, errs, origem="carregados"):
        skip = 0
        dedup = bool(self.cbs["duplicados"].get())
        for s in items:
            key = (s["kind"], s["chave"]) if s["chave"] else None
            if dedup and key and key in self.keys:
                skip += 1
                continue
            if key:
                self.keys.add(key)
            s["uid"] = f"i{len(self.items)}_{id(s)}"
            self.items.append(s)
        canc = engine.mark_cancellations(self.items)
        self._refresh_tree()
        msg = f"{len(items) - skip} documento(s) {origem}."
        if skip:
            msg += f"  {skip} duplicado(s) ignorado(s)."
        if canc:
            msg += f"  {canc} nota(s) marcada(s) como CANCELADA pelo evento no lote."
        if errs:
            msg += f"  {len(errs)} arquivo(s) com problema (ver erros.log)."
            log_error("Falha ao ler XML:\n" + "\n".join(f"{n}: {e}" for n, e in errs))
        self._status(msg)

    # ------------------------------------------------------------------ lista
    def _visible(self):
        flt = self.e_filter.get().strip().lower() if hasattr(self, "e_filter") else ""
        if not flt:
            return self.items
        out = []
        for s in self.items:
            hay = " ".join(str(s.get(k, "")) for k in ("tipo", "numero", "serie", "emitente", "emit_doc",
                                                         "destinatario", "situacao", "chave", "nome"))
            hay += " " + money(s["valor"]) + " " + date_br(s["emissao"])
            if flt in hay.lower():
                out.append(s)
        return out

    def _refresh_tree(self):
        self.tree.delete(*self.tree.get_children())
        for i, s in enumerate(self._visible()):
            tags = ["odd" if i % 2 else "even"]
            if s.get("cancelada") or s["situacao"] == "Cancelada":
                tags.append("canc")
            elif s["situacao"] == "Homologacao":
                tags.append("homol")
            elif s["kind"] in ("evento", "evento_nfse"):
                tags.append("evento")
            sit = {"Homologacao": "Homologação", "Contingencia": "Contingência"}.get(s["situacao"], s["situacao"])
            self.tree.insert("", "end", iid=s["uid"], tags=tags, values=(
                s["tipo"], s["numero"], s["serie"], date_br(s["emissao"]), s["emitente"],
                s["destinatario"], money(s["valor"]) if s["kind"] in ("nfe", "nfce", "nfse") else "",
                sit))
        cnt = {}
        tot = 0.0
        for s in self.items:
            cnt[s["kind"]] = cnt.get(s["kind"], 0) + 1
            if s["kind"] in ("nfe", "nfce", "nfse") and not s.get("cancelada"):
                tot += s["valor"]
        if not self.items:
            self.lb_stats.configure(text="Nenhum documento carregado")
            return
        parts = [f"{len(self.items):,}".replace(",", ".") + " documentos"]
        for k in ("nfe", "nfce", "nfse"):
            if cnt.get(k):
                parts.append(f"{KIND_LABEL[k]} {cnt[k]}")
        ev = cnt.get("evento", 0) + cnt.get("evento_nfse", 0)
        if ev:
            parts.append(f"Eventos {ev}")
        parts.append(f"Total R$ {money(tot)}")
        self.lb_stats.configure(text="   |   ".join(parts))

    def _sort_by(self, key):
        last, rev = self.sort_state
        rev = not rev if last == key else False
        self.sort_state = (key, rev)

        def k(s):
            if key == "valor":
                return s["valor"]
            if key in ("numero", "serie"):
                return str(s[key]).zfill(12)
            if key == "emissao":
                return s["emissao"][:19]
            return str(s.get(key, "")).upper()
        self.items.sort(key=k, reverse=rev)
        self.om_sort.set("Ordem de carregamento")
        self._refresh_tree()
        self._status("Lista reordenada - a geração seguirá esta ordem ('Ordem de carregamento').")

    def _selected_items(self):
        sel = set(self.tree.selection())
        return [s for s in self.items if s["uid"] in sel]

    def remove_selected(self):
        sel = set(self.tree.selection())
        if not sel:
            return
        keep = []
        for s in self.items:
            if s["uid"] in sel:
                self.keys.discard((s["kind"], s["chave"]))
            else:
                keep.append(s)
        self.items = keep
        self._refresh_tree()
        self._status(f"{len(sel)} documento(s) removido(s).")

    def clear(self):
        if self.busy:
            return
        self.items, self.keys = [], set()
        self._refresh_tree()
        self.pb.set(0)
        self._status("Lista limpa.")

    def export_list(self):
        if not self.items:
            return
        p = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")],
                                         initialfile=f"lista_xml_{datetime.now():%Y%m%d_%H%M}.csv")
        if p:
            for i, s in enumerate(self.items):
                s["idx"] = i
            engine.write_report(self.items, p)
            self._status(f"Lista exportada: {p}")

    def _opts(self):
        return {"detalhar_itens": bool(self.cbs["detalhar"].get()),
                "nfce_a4": bool(self.cbs["nfce_a4"].get()),
                "logos_dir": self.e_logo.get().strip() or None,
                "cores_aliq": bool(self.cbs["cores"].get()),
                "totalizador": TOTALIZADOR.get(self.om_tot.get(), "nao")}

    def preview(self):
        sel = self._selected_items()
        if not sel:
            return
        s = sel[0]
        try:
            path = os.path.join(tempfile.gettempdir(),
                                f"danfe_preview_{engine.build_name(s, 'Tipo_Número_Emitente')[:60]}.pdf")
            engine.render_preview({**s, "cancelada": s.get("cancelada", False)}, self._opts(), path)
            open_path(path)
        except PermissionError:
            messagebox.showwarning(APP_NAME, "Feche a visualização anterior deste documento e tente de novo.")
        except Exception as e:  # noqa
            log_error(traceback.format_exc())
            messagebox.showerror(APP_NAME, f"Erro ao gerar visualização:\n{e}")

    # ------------------------------------------------------------------ geracao
    def generate(self):
        if self.busy:
            return
        if not self.items:
            messagebox.showinfo(APP_NAME, "Carregue XMLs primeiro (pasta, + Arquivos ou Ctrl+V).")
            return
        out = self.e_out.get().strip().strip('"')
        if not out:
            messagebox.showwarning(APP_NAME, "Informe a pasta onde os PDFs serão salvos.")
            return
        try:
            os.makedirs(out, exist_ok=True)
        except OSError as e:
            messagebox.showerror(APP_NAME, f"Não foi possível usar a pasta de destino:\n{e}")
            return

        base = self._selected_items() if self.cb_only_sel.get() else list(self.items)
        if not base:
            messagebox.showinfo(APP_NAME, "Nenhum documento selecionado.")
            return
        if not self.cbs["eventos"].get():
            base = [s for s in base if s["kind"] not in ("evento", "evento_nfse")]
        sort = engine.SORTS.get(self.om_sort.get())
        if sort:
            base = sorted(base, key=sort)
        if not base:
            messagebox.showinfo(APP_NAME, "Não há documentos para gerar com as opções atuais.")
            return
        for i, s in enumerate(base):
            s["idx"] = i
        mode = "separado" if self.seg_mode.get() == "Separado" else "consolidado"
        if mode == "separado":
            engine.plan_outputs(base, out, self.om_name.get(), bool(self.cbs["sub_emit"].get()))
        opts = self._opts()
        self._save_cfg()
        self._set_busy(True, f"Gerando {len(base)} documento(s)...")
        self.pb.set(0)
        self._t0 = datetime.now()

        def work():
            try:
                res = engine.run_batch(
                    base, opts, out, mode, cancel=self.cancel_ev,
                    progress=lambda d, n, m="": self.q.put(("gen_prog", d, n, m)))
                rep = None
                if self.cbs["relatorio"].get() and not res["cancelado"]:
                    rep = os.path.join(out, f"relatorio_DANFE_{datetime.now():%Y%m%d_%H%M%S}.csv")
                    try:
                        engine.write_report(base, rep, res["results"])
                    except OSError:
                        rep = None
                self.q.put(("done", res, out, rep, mode))
            except Exception:  # noqa
                self.q.put(("error", traceback.format_exc()))
        threading.Thread(target=work, daemon=True).start()

    def export_excel(self):
        if self.busy:
            return
        notas = [s for s in self.items if s["kind"] in ("nfe", "nfce")]
        if not notas:
            messagebox.showinfo(APP_NAME, "Carregue NF-e ou NFC-e para gerar o Excel.")
            return
        sel = [s for s in self._selected_items() if s["kind"] in ("nfe", "nfce")]
        if not sel:
            vis = [s for s in self._visible() if s["kind"] in ("nfe", "nfce")]
            if not messagebox.askyesno(APP_NAME, f"Nenhuma NF-e/NFC-e selecionada na lista.\n\n"
                                                 f"Gerar o Excel com todas as {len(vis)} nota(s) da lista?"):
                return
            sel = vis
        nome = (f"Relatorio_{sel[0]['tipo']}_{sel[0]['numero']}" if len(sel) == 1
                else f"Relatorio_Notas_{datetime.now():%Y-%m-%d_%H%M%S}")
        path = filedialog.asksaveasfilename(
            title="Salvar Excel", defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
            initialdir=self.e_out.get().strip() or None, initialfile=nome + ".xlsx")
        if not path:
            return
        self._set_busy(True, f"Gerando Excel de {len(sel)} nota(s)...")
        self.pb.set(0)

        def work():
            try:
                res = export_excel(sel, path, cancel=self.cancel_ev,
                                   progress=lambda i, n: self.q.put(("xls_prog", i, n)))
                self.q.put(("xls_done", path, res))
            except PermissionError:
                self.q.put(("xls_err", "O arquivo está aberto no Excel. Feche-o e tente de novo."))
            except Exception:  # noqa
                self.q.put(("error", traceback.format_exc()))
        threading.Thread(target=work, daemon=True).start()

    def cancel(self):
        self.cancel_ev.set()
        self._status("Cancelando...")

    def _set_busy(self, busy, text=None):
        self.busy = busy
        self.bt_go.configure(state="disabled" if busy else "normal")
        self.bt_xls.configure(state="disabled" if busy else "normal")
        self.bt_cancel.configure(state="normal" if busy else "disabled")
        if busy:
            self.cancel_ev.clear()
        if text:
            self._status(text)

    def _poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                kind = msg[0]
                if kind == "load_prog":
                    _, i, n = msg
                    self.pb.set(i / max(n, 1))
                    self._status(f"Lendo XMLs... {i}/{n}")
                elif kind == "loaded":
                    _, items, errs, replace = msg
                    self._set_busy(False)
                    self.pb.set(0)
                    if replace:
                        self.items, self.keys = [], set()
                    self._add_items(items, errs)
                    if not items and not errs:
                        self._status("Nenhum XML encontrado no local informado.")
                elif kind == "gen_prog":
                    _, d, n, m = msg
                    self.pb.set(d / max(n, 1))
                    el = (datetime.now() - self._t0).total_seconds()
                    rate = d / el if el > 0 else 0
                    eta = (n - d) / rate if rate > 0 else 0
                    self._status(m or f"Gerando {d}/{n}  ({d * 100 // max(n, 1)}%)  -  "
                                      f"{rate:.0f} doc/s  -  restante ~{eta:.0f}s")
                elif kind == "xls_prog":
                    _, i, n = msg
                    self.pb.set(i / max(n, 1))
                    self._status(f"Gerando Excel... {i}/{n}")
                elif kind == "xls_done":
                    _, path, (nn, nl, _ign) = msg
                    self._set_busy(False)
                    self.pb.set(1)
                    self._status(f"Excel gerado: {nn} nota(s), {nl} item(ns)  ->  {path}")
                    if self.cbs["abrir"].get():
                        open_path(path)
                elif kind == "xls_err":
                    self._set_busy(False)
                    messagebox.showwarning(APP_NAME, msg[1])
                    self._status(msg[1])
                elif kind == "done":
                    self._finish(*msg[1:])
                elif kind == "error":
                    self._set_busy(False)
                    log_error(msg[1])
                    messagebox.showerror(APP_NAME, f"Erro inesperado:\n\n{msg[1][-900:]}")
                    self._status("Erro - detalhes em erros.log")
        except queue.Empty:
            pass
        self.after(80, self._poll)

    def _finish(self, res, out, rep, mode):
        self._set_busy(False)
        self.pb.set(1 if not res["cancelado"] else self.pb.get())
        n_err = len(res["erros"])
        if n_err:
            log_error("Falhas na geração:\n" + "\n".join(f"{a}: {b}" for a, b in res["erros"]))
        if res["cancelado"]:
            self._status(f"Cancelado. {res['ok']} documento(s) gerado(s) antes do cancelamento.")
            return
        txt = f"{res['ok']} documento(s) gerado(s) em {res['tempo']:.1f}s"
        if mode == "consolidado" and res["arquivos"]:
            txt += f"  ->  {os.path.basename(res['arquivos'][0])}"
        if n_err:
            txt += f"   |   {n_err} com erro (ver erros.log)"
        if rep:
            txt += "   |   relatório CSV salvo"
        self._status(txt)
        if n_err:
            messagebox.showwarning(APP_NAME, f"{n_err} documento(s) não puderam ser gerados.\n"
                                              f"Detalhes em:\n{LOG_PATH}")
        if self.cbs["abrir"].get():
            open_path(out)

    # ------------------------------------------------------------------ config
    def _save_cfg(self):
        self.cfg.update({
            "pasta_xml": self.e_xml.get().strip(), "pasta_pdf": self.e_out.get().strip(),
            "pasta_logos": self.e_logo.get().strip(), "modo": self.seg_mode.get(),
            "ordem": self.om_sort.get(), "nome": self.om_name.get(),
            "totalizador": self.om_tot.get(),
            "subpastas": bool(self.cb_sub.get()), "geometry": self.geometry(),
        })
        for k, cb in self.cbs.items():
            self.cfg[k] = bool(cb.get())
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
                json.dump(self.cfg, fh, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def _on_close(self):
        if self.busy and not messagebox.askyesno(APP_NAME, "Há um processamento em andamento. Sair mesmo assim?"):
            return
        self.cancel_ev.set()
        self._save_cfg()
        self.destroy()

    def report_callback_exception(self, exc, val, tb):  # noqa
        txt = "".join(traceback.format_exception(exc, val, tb))
        log_error(txt)
        messagebox.showerror(APP_NAME, f"Erro inesperado:\n{val}\n\nDetalhes em erros.log")


def main():
    multiprocessing.freeze_support()
    if os.name == "nt":
        try:  # icone proprio na barra de tarefas (em vez do icone do Python)
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GeradorDANFE.App")
        except Exception:  # noqa
            pass
    if len(sys.argv) > 1:
        from cli import main as cli_main
        sys.exit(cli_main(sys.argv[1:]))
    App().mainloop()


if __name__ == "__main__":
    main()
