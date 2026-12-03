"""Primitivas de desenho em mm com origem no topo da pagina (estilo DANFE)."""
from __future__ import annotations

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import code128
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import Color, black, white
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth

from .utils import clean

F = "Helvetica"
FB = "Helvetica-Bold"
GRAY = Color(0.92, 0.92, 0.92)
DARK = Color(0.25, 0.25, 0.25)


def sw(s: str, font: str, size: float) -> float:
    """Largura do texto em mm."""
    return stringWidth(s, font, size) / mm


def wrap(text: str, font: str, size: float, width_mm: float) -> list[str]:
    """Quebra de linha por palavras (respeita \\n)."""
    text = clean(text)
    lines = []
    for para in text.split("\n"):
        words = para.split(" ")
        cur = ""
        for w in words:
            if not w:
                continue
            cand = f"{cur} {w}" if cur else w
            if sw(cand, font, size) <= width_mm:
                cur = cand
                continue
            if cur:
                lines.append(cur)
            # palavra maior que a largura: quebra no caractere
            while sw(w, font, size) > width_mm and len(w) > 1:
                cut = len(w)
                while cut > 1 and sw(w[:cut], font, size) > width_mm:
                    cut -= 1
                lines.append(w[:cut])
                w = w[cut:]
            cur = w
        lines.append(cur)
    while lines and lines[-1] == "":
        lines.pop()
    return lines or [""]


class Pen:
    """Canvas com coordenadas em mm a partir do canto superior esquerdo."""

    def __init__(self, c, page_h_mm: float, measure: bool = False):
        self.c = c
        self.ph = page_h_mm
        self.measure = measure  # em modo medicao nada e desenhado

    def Y(self, y):
        return (self.ph - y) * mm

    # -------------------------------------------------- formas
    def rect(self, x, y, w, h, fill=None, stroke=True, lw=0.5):
        if self.measure:
            return
        c = self.c
        c.setLineWidth(lw)
        if fill is not None:
            c.setFillColor(fill)
        c.rect(x * mm, self.Y(y + h), w * mm, h * mm, stroke=1 if stroke else 0,
               fill=1 if fill is not None else 0)
        c.setFillColor(black)

    def rrect(self, x, y, w, h, r=1.2, fill=None, lw=0.5):
        if self.measure:
            return
        c = self.c
        c.setLineWidth(lw)
        if fill is not None:
            c.setFillColor(fill)
        c.roundRect(x * mm, self.Y(y + h), w * mm, h * mm, r * mm, stroke=1,
                    fill=1 if fill is not None else 0)
        c.setFillColor(black)

    def line(self, x1, y1, x2, y2, lw=0.5, dash=None):
        if self.measure:
            return
        c = self.c
        c.setLineWidth(lw)
        if dash:
            c.setDash(*dash)
        c.line(x1 * mm, self.Y(y1), x2 * mm, self.Y(y2))
        if dash:
            c.setDash()

    # -------------------------------------------------- texto
    def text(self, x, y, s, size=7, bold=False, align="left", color=None):
        """y = linha de base."""
        if self.measure:
            return
        s = clean(s)
        c = self.c
        c.setFont(FB if bold else F, size)
        if color is not None:
            c.setFillColor(color)
        if align == "center":
            c.drawCentredString(x * mm, self.Y(y), s)
        elif align == "right":
            c.drawRightString(x * mm, self.Y(y), s)
        else:
            c.drawString(x * mm, self.Y(y), s)
        if color is not None:
            c.setFillColor(black)

    def fit(self, x, y, w, s, size=7, bold=False, align="left", min_size=4.5):
        """Texto em uma linha reduzindo a fonte para caber na largura w."""
        s = clean(s)
        font = FB if bold else F
        while size > min_size and sw(s, font, size) > w:
            size -= 0.25
        if sw(s, font, size) > w:
            while s and sw(s + "...", font, size) > w:
                s = s[:-1]
            s += "..."
        xx = x if align == "left" else (x + w / 2 if align == "center" else x + w)
        self.text(xx, y, s, size, bold, align)
        return size

    def para(self, x, y, w, s, size=7, bold=False, lh=None, align="left", max_lines=None):
        """Paragrafo com quebra; y = topo. Retorna altura usada (mm)."""
        font = FB if bold else F
        lh = lh or size * 0.3528 * 1.18
        lines = wrap(s, font, size, w)
        if max_lines and len(lines) > max_lines:
            lines = lines[:max_lines]
            last = lines[-1]
            while last and sw(last + "...", font, size) > w:
                last = last[:-1]
            lines[-1] = last + "..."
        yy = y + size * 0.3528
        for ln in lines:
            xx = x if align == "left" else (x + w / 2 if align == "center" else x + w)
            self.text(xx, yy, ln, size, bold, align)
            yy += lh
        return len(lines) * lh

    # -------------------------------------------------- campos DANFE
    def field(self, x, y, w, h, label, value="", size=8, bold=False, align="left",
              border=True, label_size=5.2):
        if border:
            self.rect(x, y, w, h)
        self.fit(x + 0.8, y + 2.1, w - 1.6, label, label_size, False, "left", 3.8)
        if value not in (None, ""):
            self.fit(x + 0.8, y + h - 1.2, w - 1.6, str(value), size, bold, align, 4.5)

    def title(self, x, y, s, size=6.2):
        self.text(x, y + 2.6, s, size, True)

    # -------------------------------------------------- codigos
    def barcode128(self, x, y, w, h, data):
        if self.measure or not data:
            return
        probe = code128.Code128(data, barWidth=1, barHeight=h * mm, quiet=0)
        modules = probe.width
        bw = (w * mm) / modules
        bc = code128.Code128(data, barWidth=bw, barHeight=h * mm, quiet=0)
        bc.drawOn(self.c, x * mm, self.Y(y + h))

    def qrcode(self, x, y, size_mm, data):
        if self.measure or not data:
            return
        wdg = QrCodeWidget(data)
        wdg.barLevel = "M"
        b = wdg.getBounds()
        bw, bh = b[2] - b[0], b[3] - b[1]
        s = size_mm * mm
        d = Drawing(s, s, transform=[s / bw, 0, 0, s / bh, 0, 0])
        d.add(wdg)
        renderPDF.draw(d, self.c, x * mm, self.Y(y + size_mm))

    # -------------------------------------------------- marca d'agua
    def watermark(self, text, page_w_mm, size=70, color=(0.85, 0.1, 0.1), alpha=0.18):
        if self.measure or not text:
            return
        c = self.c
        c.saveState()
        c.setFillColor(Color(*color))
        try:
            c.setFillAlpha(alpha)
        except Exception:  # noqa
            pass
        c.translate(page_w_mm / 2 * mm, self.ph / 2 * mm)
        c.rotate(52 if self.ph > page_w_mm * 1.2 else 30)
        fs = size
        while stringWidth(text, FB, fs) > self.ph * mm * 0.95 and fs > 12:
            fs -= 2
        c.setFont(FB, fs)
        c.drawCentredString(0, -fs / 3, clean(text))
        c.restoreState()


__all__ = ["Pen", "wrap", "sw", "F", "FB", "GRAY", "DARK", "white", "black"]
