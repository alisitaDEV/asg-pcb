#!/usr/bin/env python3
import base64, copy, json, math, sys
from functools import lru_cache
from pathlib import Path
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt, QPointF, QRectF, QMarginsF, QSizeF, QLocale
from PySide6.QtGui import (QAction, QActionGroup, QColor, QFont, QIcon, QKeySequence, QPainter,
    QPainterPath, QPainterPathStroker, QImage, QPageSize, QPdfWriter, QPen, QTransform)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QFileDialog, QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QFormLayout, QMenu, QSpinBox, QProxyStyle, QStyle, QToolBar, QVBoxLayout, QWidget)

LIB_FILE = Path(__file__).resolve().parent / "library.json"
ICON_FILE = Path(__file__).resolve().parent / "asg-pcb.png"

def pad(x, y, shape="round", w=2.5, h=2.5, hole=0.8):
    return {"t": "pad", "shape": shape, "x": x, "y": y, "w": w, "h": h, "hole": hole}

def line(*pts):
    return {"t": "line", "pts": [list(p) for p in pts], "w": 0.25}

def box(x1, y1, x2, y2):
    return line((x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1))

def circle(cx, cy, r):
    return line(*[(cx + r * math.cos(a * math.pi / 16), cy + r * math.sin(a * math.pi / 16))
                  for a in range(33)])

def builtin():
    dip = [pad(x, i * 2.54, "rect" if (x, i) == (0, 0) else "round", 1.8, 1.8)
           for x in (0, 7.62) for i in range(4)]
    return {}

@lru_cache(maxsize=64)
def image_of(data, color):
    img = QImage.fromData(base64.b64decode(data)).convertToFormat(QImage.Format_ARGB32_Premultiplied)
    qp = QPainter(img)
    qp.setCompositionMode(QPainter.CompositionMode_SourceIn)
    qp.fillRect(img.rect(), QColor(color))
    qp.end()
    return img

def encode_image(img):
    """Ubah ke hitam-putih: bagian gelap tercetak, bagian terang transparan."""
    if img.width() > 1500 or img.height() > 1500:
        img = img.scaled(1500, 1500, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    flat = QImage(img.size(), QImage.Format_RGB32)
    flat.fill(QColor("white"))
    qp = QPainter(flat)
    qp.drawImage(0, 0, img)
    qp.end()
    mask = flat.convertToFormat(QImage.Format_Mono, Qt.MonoOnly | Qt.ThresholdDither)
    mask = mask.convertToFormat(QImage.Format_Grayscale8)
    mask.invertPixels()
    out = QImage(img.size(), QImage.Format_ARGB32)
    out.fill(QColor("black"))
    out.setAlphaChannel(mask)
    raw = QByteArray()
    buf = QBuffer(raw)
    buf.open(QIODevice.WriteOnly)
    out.save(buf, "PNG")
    return base64.b64encode(bytes(raw)).decode()

def glyphs(text, x, y, size, rot=0, mirror=False):
    """Bentuk huruf berpusat di (x, y); size kira-kira tinggi huruf (mm)."""
    font = QFont()
    font.setPixelSize(100)
    path = QPainterPath()
    path.addText(0, 0, font, text)
    c = path.boundingRect().center()
    k = size / 72
    t = QTransform().translate(x, y).rotate(rot).scale(-k if mirror else k, k).translate(-c.x(), -c.y())
    return t.map(path)

def text_glyphs(p):
    return glyphs(p["text"], p["x"], p["y"], p["size"], p["rot"], p["layer"] == "bottom")

def transform(it, fn, swap=False):
    """Geser/putar item apa pun; fn(x, y) -> (x, y)."""
    if it["t"] == "comp":
        for p in it["parts"]:
            transform(p, fn, swap)
    elif it["t"] == "pad":
        it["x"], it["y"] = fn(it["x"], it["y"])
        if swap:
            it["w"], it["h"] = it["h"], it["w"]
    elif it["t"] in ("img", "text"):
        it["x"], it["y"] = fn(it["x"], it["y"])
        if swap:
            it["rot"] = (it["rot"] + 90) % 360
    elif it["t"] == "arc":
        it["x"], it["y"] = fn(it["x"], it["y"])
        if swap:
            it["start"] = (it["start"] + 90) % 360
    else:
        it["pts"] = [list(fn(x, y)) for x, y in it["pts"]]

def parts(it):
    return it["parts"] if it["t"] == "comp" else [it]

def path_of(it):
    p = QPainterPath()
    if it["t"] == "text":
        p.addRect(text_glyphs(it).boundingRect())
    elif it["t"] == "img":
        w, h = (it["h"], it["w"]) if it["rot"] % 180 else (it["w"], it["h"])
        p.addRect(QRectF(it["x"] - w / 2, it["y"] - h / 2, w, h))
    elif it["t"] == "pad":
        r = QRectF(it["x"] - it["w"] / 2, it["y"] - it["h"] / 2, it["w"], it["h"])
        p.addEllipse(r) if it["shape"] == "round" else p.addRect(r)
    else:
        if it["t"] == "arc":
            n = max(2, int(it["span"] / 4))
            angles = [math.radians(it["start"] + it["span"] * k / n) for k in range(n + 1)]
            pts = [(it["x"] + it["r"] * math.cos(a), it["y"] + it["r"] * math.sin(a)) for a in angles]
        else:
            pts = it["pts"]
        p.moveTo(*pts[0])
        for pt in pts[1:]:
            p.lineTo(*pt)
    return p

def copper_shape(p):
    """Bentuk tembaga sebenarnya dari pad atau jalur."""
    if p["t"] == "pad":
        return path_of(p)
    s = QPainterPathStroker()
    s.setWidth(p["w"])
    s.setCapStyle(Qt.RoundCap)
    s.setJoinStyle(Qt.RoundJoin)
    return s.createStroke(path_of(p))

@lru_cache(maxsize=32)
def connected_cached(key):
    nodes, seeds = json.loads(key)
    shapes = [copper_shape(p) for p in nodes]
    found, todo = set(seeds), list(seeds)
    while todo:
        a = shapes[todo.pop()]
        for i, b in enumerate(shapes):
            if i not in found and a.boundingRect().intersects(b.boundingRect()) and a.intersects(b):
                found.add(i)
                todo.append(i)
    return frozenset(found)

def linked_to(all_parts, seeds):
    """Semua pad/jalur yang tersambung (langsung atau berantai) ke seeds."""
    nodes = [p for p in all_parts if p["t"] in ("pad", "track")]
    ids = {id(p) for p in seeds}
    start = [i for i, p in enumerate(nodes) if id(p) in ids]
    plain = [{k: v for k, v in p.items() if k != "gnd"} for p in nodes]
    return [nodes[i] for i in connected_cached(json.dumps([plain, start]))]

@lru_cache(maxsize=32)
def pour_cached(key):
    pts, gap, obstacles = json.loads(key)
    area = path_of({"t": "line", "pts": pts})
    area.closeSubpath()
    if gap <= 0:
        return area
    limit = area.boundingRect()
    for p in obstacles:
        if p["t"] == "pad":
            q = dict(p, w=p["w"] + 2 * gap, h=p["h"] + 2 * gap)
            cut = path_of(q)
        elif p["t"] == "track":
            s = QPainterPathStroker()
            s.setWidth(p["w"] + 2 * gap)
            s.setCapStyle(Qt.RoundCap)
            s.setJoinStyle(Qt.RoundJoin)
            cut = s.createStroke(path_of(p))
        else:  # teks / gambar di layer bottom
            cut = QPainterPath()
            cut.addRect(path_of(p).boundingRect().adjusted(-gap, -gap, gap, gap))
        if cut.boundingRect().intersects(limit):
            area = area.subtracted(cut)
    return area

def pour_path(poly, flat):
    """Area polygon dikurangi jarak isolasi di sekitar objek non-ground."""
    every = [p for p, _, _ in flat]
    ground = {id(p) for p in linked_to(every, [p for p in every if p.get("gnd")])}
    obstacles = []
    for p in every:
        if id(p) in ground or p.get("gnd"):
            continue
        if p["t"] in ("pad", "track") or (p["t"] in ("text", "img") and p["layer"] == "bottom"):
            obstacles.append({k: v for k, v in p.items() if k != "data"})
    return pour_cached(json.dumps([poly["pts"], poly["gap"], obstacles]))

def bounds(it):
    r = QRectF()
    for p in parts(it):
        r = r.united(path_of(p).boundingRect().adjusted(-.1, -.1, .1, .1))
    return r

def draw(qp, items, sel=(), tracks=True, pads=True, silk=True,
         copper="#000000", pad_color="#000000", ink="#000000", hole="#ffffff", labels=True, values=True,
         pour=None):
    flat = [(p, i in sel, it) for i, it in enumerate(items) for p in parts(it)]
    mark = lambda s, c: QColor("#ffd84d" if s else c)
    def stroke(p, color):
        qp.strokePath(path_of(p), QPen(color, p["w"], Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if tracks:
        for p, s, _ in flat:
            if p["t"] == "poly":
                qp.fillPath(pour_path(p, flat), mark(s, pour or copper))
    for p, s, _ in flat:  # gambar digambar paling bawah
        if p["t"] == "img" and (silk if p["layer"] == "top" else tracks):
            qp.save()
            qp.translate(p["x"], p["y"])
            qp.rotate(p["rot"])
            if p["layer"] == "bottom":
                qp.scale(-1, 1)
            area = QRectF(-p["w"] / 2, -p["h"] / 2, p["w"], p["h"])
            qp.setRenderHint(QPainter.SmoothPixmapTransform)
            qp.drawImage(area, image_of(p["data"], ink if p["layer"] == "top" else copper))
            if s:
                qp.setPen(QPen(QColor("#ffd84d"), 0))
                qp.setBrush(Qt.NoBrush)
                qp.drawRect(area)
            qp.restore()
    if tracks:
        for p, s, _ in flat:
            if p["t"] == "track":
                stroke(p, mark(s, copper))
    if pads:
        for p, s, _ in flat:
            if p["t"] == "pad":
                qp.fillPath(path_of(p), mark(s, pad_color))
        for p, _, _ in flat:
            if p["t"] == "pad" and p["hole"] > 0:
                path = QPainterPath()
                path.addEllipse(QPointF(p["x"], p["y"]), p["hole"] / 2, p["hole"] / 2)
                qp.fillPath(path, QColor(hole))
    if silk:
        for p, s, _ in flat:
            if p["t"] in ("line", "arc"):
                stroke(p, mark(s, ink))
        for i, it in enumerate(items):
            if it["t"] == "comp":
                r = bounds(it)
                x = r.center().x()
                if labels:
                    qp.fillPath(glyphs(it["name"], x, r.top() - 1, 1.2), mark(i in sel, ink))
                if values and it.get("value"):
                    qp.fillPath(glyphs(it["value"], x, r.bottom() + 1, 1.2), mark(i in sel, ink))
    for p, s, _ in flat:
        if p["t"] == "text" and (silk if p["layer"] == "top" else tracks):
            qp.fillPath(text_glyphs(p), mark(s, ink if p["layer"] == "top" else copper))

def draw_mask(qp, items, board, grow=0.1, negative=False):
    """Film soldermask: hanya bukaan pad (diperlebar sejauh grow), tanpa lubang."""
    if negative:
        qp.fillRect(QRectF(0, 0, *board), QColor("black"))
    color = QColor("white" if negative else "black")
    for it in items:
        for p in parts(it):
            if p["t"] == "pad":
                big = dict(p, w=p["w"] + 2 * grow, h=p["h"] + 2 * grow)
                qp.fillPath(path_of(big), color)

class NoAltMenu(QProxyStyle):
    def styleHint(self, hint, option=None, widget=None, data=None):
        if hint == QStyle.SH_MenuBar_AltKeyNavigation:
            return 0
        return super().styleHint(hint, option, widget, data)

class Canvas(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.items, self.undo_stack, self.redo_stack = [], [], []
        self.board = [50.0, 40.0]
        self.sel, self.path = set(), []
        self.tool, self.scale, self.off = "select", 10.0, QPointF(30, 30)
        self.cursor_mm, self.rot = QPointF(), 0
        self.drag = self.pan = self.band = None
        self.hfirst = True  # arah awal jalur: mendatar dulu atau tegak dulu
        self.floating = None  # (objek, titik acuan) hasil paste yang menempel di kursor
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

    def to_mm(self, pos):
        return (pos - self.off) / self.scale

    def step(self, mods=Qt.NoModifier):
        """Langkah snap: ALT ditekan = ALT snap, selain itu grid biasa."""
        return self.win.alt_value() if mods & Qt.AltModifier else self.win.grid_value()

    def snap(self, p, mods=Qt.NoModifier):
        g = self.step(mods)
        return QPointF(round(p.x() / g) * g, round(p.y() / g) * g)

    def push(self):
        self.undo_stack.append(copy.deepcopy((self.items, self.board)))
        self.redo_stack.clear()

    def history(self, src, dst):
        if src:
            dst.append(copy.deepcopy((self.items, self.board)))
            self.items, self.board = src.pop()
            self.sel.clear()
            self.win.sync_board()
            self.update()

    def route(self, end):
        """Titik-titik baru dari ujung jalur ke end, dengan belokan 45 derajat."""
        end = [end.x(), end.y()]
        if self.tool != "track" or not self.win.auto45:
            return [end]
        (x1, y1), (x2, y2) = self.path[-1], end
        dx, dy = x2 - x1, y2 - y1
        c = min(self.win.chamfer.value(), abs(dx), abs(dy))
        cx, cy = math.copysign(c, dx), math.copysign(c, dy)
        if self.hfirst:
            mid = [[x2 - cx, y1], [x2, y1 + cy]]
        else:
            mid = [[x1, y2 - cy], [x1 + cx, y2]]
        out = [self.path[-1]]
        for q in mid + [end]:
            if math.dist(q, out[-1]) > 1e-6:
                out.append(q)
        return out[1:]

    def follow_direction(self, at):
        """Ingat arah gerak mouse pertama dari ujung jalur."""
        if self.path:
            dx = abs(at.x() - self.path[-1][0])
            dy = abs(at.y() - self.path[-1][1])
            if (dx < 1e-6) != (dy < 1e-6):
                self.hfirst = dy < 1e-6

    def finish_path(self):
        if len(self.path) > (2 if self.tool == "poly" else 1):
            self.push()
            kind = self.tool
            w = self.win.width_box.value() if kind == "track" else 0.25
            item = {"t": kind, "pts": self.path, "w": w}
            if kind == "poly":
                item["gap"] = self.win.gap.value()
            self.items.append(item)
        self.path = []
        self.update()

    def hit(self, pt):
        best = (0, None)
        for i, it in enumerate(self.items):
            score = 0
            for p in parts(it):
                shape = path_of(p)
                if p["t"] == "poly":
                    shape.closeSubpath()
                elif p["t"] not in ("pad", "img", "text"):
                    s = QPainterPathStroker()
                    s.setWidth(max(p["w"], 0.8))
                    shape = s.createStroke(shape)
                if shape.contains(pt):
                    score = max(score, {"pad": 4, "track": 3, "line": 2, "arc": 2, "img": 1, "text": 2, "poly": 0.5}[p["t"]])
            if it["t"] == "comp" and bounds(it).contains(pt):
                score = max(score, 1)
            if score and score >= best[0]:
                best = (score, i)
        return best[1]

    def text_at(self, pt):
        """Indeks teks bebas paling atas di titik pt, atau None."""
        for i in reversed(range(len(self.items))):
            it = self.items[i]
            if it["t"] == "text" and path_of(it).contains(pt):
                return i
        return None

    def comp_label_at(self, pt):
        """Indeks komponen yang label atau nilainya ada di titik pt, atau None."""
        for i in reversed(range(len(self.items))):
            it = self.items[i]
            if it["t"] != "comp":
                continue
            r = bounds(it)
            x = r.center().x()
            shown = []
            if self.win.show_labels and it.get("name"):
                shown.append((it["name"], r.top() - 1))
            if self.win.show_vals and it.get("value"):
                shown.append((it["value"], r.bottom() + 1))
            if self.win.view != "Bottom":
                for text, y in shown:
                    if glyphs(text, x, y, 1.2).boundingRect().contains(pt):
                        return i
        return None

    def editable(self):
        """True jika tepat satu teks atau komponen terpilih."""
        return len(self.sel) == 1 and self.items[next(iter(self.sel))]["t"] in ("text", "comp")

    def new_comp(self, at):
        name = self.win.lib_box.currentText()
        entry = self.win.library[name]
        it = {"t": "comp", "name": "", "lib": name, "parts": copy.deepcopy(entry["parts"])}
        for _ in range(self.rot % 4):
            transform(it, lambda x, y: (-y, x), True)
        transform(it, lambda x, y: (x + at.x(), y + at.y()))
        it["name"] = self.free_name(entry["prefix"], {o.get("name") for o in self.items})
        return it

    def free_name(self, prefix, used):
        n = 1
        while f"{prefix}{n}" in used:
            n += 1
        return f"{prefix}{n}"

    def new_arc(self, edge):
        x, y = self.path[0]
        r = max(0.1, math.hypot(edge.x() - x, edge.y() - y))
        return {"t": "arc", "x": x, "y": y, "r": r, "start": self.win.start.value(),
                "span": self.win.span.value(), "w": 0.25}

    def paintEvent(self, _):
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        qp.fillRect(self.rect(), QColor("#1c2226"))
        qp.translate(self.off)
        qp.scale(self.scale, self.scale)
        w, h = self.board
        qp.fillRect(QRectF(0, 0, w, h), QColor("#14452f"))
        g = self.win.grid_value()
        if g * self.scale >= 6:
            qp.setPen(QPen(QColor("#5c8a72"), 0))
            # hanya titik yang terlihat di layar yang digambar
            lo = self.to_mm(QPointF(0, 0))
            hi = self.to_mm(QPointF(self.width(), self.height()))
            xs = range(max(0, math.ceil(lo.x() / g)), int(min(w, hi.x()) / g) + 1)
            ys = range(max(0, math.ceil(lo.y() / g)), int(min(h, hi.y()) / g) + 1)
            qp.drawPoints([QPointF(ix * g, iy * g) for ix in xs for iy in ys])
        view = self.win.view
        colors = dict(copper="#4f8fd9", pad_color="#d9a84b", ink="#f2f2f2", hole="#1c2226", pour="#356a9c")
        draw(qp, self.items, self.sel, tracks=view != "Top", silk=view != "Bottom",
             labels=self.win.show_labels, values=self.win.show_vals, **colors)
        if view != "Top":  # tanda pad/jalur yang tersambung ground
            qp.setBrush(Qt.NoBrush)
            qp.setPen(QPen(QColor("#5dff7a"), 0.25))
            for it in self.items:
                for p in parts(it):
                    if not p.get("gnd"):
                        continue
                    if p["t"] == "pad":
                        qp.drawPath(path_of(p))
                    else:
                        qp.strokePath(path_of(p), QPen(QColor("#5dff7a"), 0.2, Qt.DashLine))
        qp.setOpacity(0.5)
        if self.path and self.tool == "arc":
            draw(qp, [self.new_arc(self.cursor_mm)], **colors)
        elif self.path:
            pts = self.path + self.route(self.cursor_mm)
            width = self.win.width_box.value() if self.tool == "track" else 0.25
            if self.tool == "poly":
                pts.append(self.path[0])
            qp.strokePath(path_of({"t": "line", "pts": pts}),
                          QPen(QColor("white"), width, Qt.SolidLine, Qt.RoundCap))
        if self.tool == "comp":
            draw(qp, [self.new_comp(self.cursor_mm)], **colors)
        if self.floating:
            draw(qp, self.floating_items(self.cursor_mm), tracks=view != "Top", silk=view != "Bottom",
                 labels=self.win.show_labels, values=self.win.show_vals, **colors)
        if self.band:
            qp.setOpacity(1)
            qp.setPen(QPen(QColor("#ffd84d"), 0, Qt.DashLine))
            qp.setBrush(QColor(255, 216, 77, 40))
            qp.drawRect(QRectF(*self.band).normalized())

    def mousePressEvent(self, e):
        raw = self.to_mm(e.position())
        p = self.snap(raw, e.modifiers())
        if e.button() == Qt.MiddleButton:
            self.pan = e.position()
        elif self.floating:
            if e.button() == Qt.LeftButton:
                self.place_floating(p)
            elif e.button() == Qt.RightButton:
                self.floating = None
        elif e.button() == Qt.RightButton:
            if self.tool == "comp":
                self.win.set_tool("select")  # sama seperti tekan S
            elif self.tool in ("select", "text"):
                if not self.drag and not self.band:
                    if self.tool == "text":
                        self.win.set_tool("select")
                    # teks diutamakan, walau menimpa jalur atau pad
                    i = self.text_at(raw)
                    if i is None:
                        i = self.hit(raw)
                    if i is None:
                        i = self.comp_label_at(raw)
                    if i is not None and i not in self.sel:
                        self.sel = {i}
                    self.win.show_values()
                    self.update()
                    self.context_menu(p).exec(e.globalPosition().toPoint())
            else:
                self.finish_path()
        elif self.tool == "select":
            i = self.hit(raw)
            if i is None:
                i = self.comp_label_at(raw)
            if e.modifiers() & Qt.ShiftModifier:
                self.band = [raw, raw]  # klik = pilih satu, geser = blok
                self.update()
                return
            if i not in self.sel:
                self.sel = set() if i is None else {i}
            if i in self.sel:
                self.drag = (raw, copy.deepcopy((self.items, self.board)), False)
            self.win.show_values()
        elif self.tool == "text":
            i = self.text_at(raw)
            if i is not None:  # klik teks yang sudah ada = edit
                self.sel = {i}
                self.win.show_values()
                self.win.edit_text()
            else:
                text, ok = QInputDialog.getText(self, "Teks", "Isi teks:")
                if ok and text.strip():
                    self.push()
                    self.items.append({"t": "text", "x": p.x(), "y": p.y(), "text": text.strip(),
                                       "size": self.win.text_size.value(), "rot": 0,
                                       "layer": "bottom" if self.win.view == "Bottom" else "top"})
        elif self.tool == "arc":
            if not self.path:
                self.path = [[p.x(), p.y()]]
            elif [p.x(), p.y()] != self.path[0]:
                self.push()
                arc = self.new_arc(p)
                self.items.append(arc)
                self.win.set_spin(self.win.radius, arc["r"])
                self.path = []
        elif self.tool in ("track", "line", "poly"):
            pt = [p.x(), p.y()]
            if self.tool == "poly" and len(self.path) > 2 and pt == self.path[0]:
                self.finish_path()  # klik titik awal = tutup polygon
            elif not self.path:
                self.path = [pt]
                self.hfirst = True
            elif self.path[-1] != pt:
                self.follow_direction(p)
                self.path += self.route(p)
        else:
            self.push()
            if self.tool == "comp":
                self.items.append(self.new_comp(p))
            else:
                w = self.win.pad_w.value()
                h = w if self.tool == "round" else self.win.pad_h.value()
                self.items.append(pad(p.x(), p.y(), self.tool, w, h, self.win.hole.value()))
        self.update()

    def mouseDoubleClickEvent(self, e):
        if (self.floating or self.tool != "select" or e.button() != Qt.LeftButton
                or e.modifiers() & Qt.ShiftModifier):
            self.mousePressEvent(e)
            return
        pt = self.to_mm(e.position())
        # klik ganda pada teks atau label/nilai komponen = edit
        i = self.text_at(pt)
        if i is None:
            i = self.comp_label_at(pt)
        if i is not None:
            self.drag = None
            self.sel = {i}
            self.win.show_values()
            self.update()
            self.win.edit_text()
            return
        flat = [p for it in self.items for p in parts(it)]
        for kind in ("pad", "track"):  # pad diutamakan
            for p in reversed(flat):
                if p["t"] != kind:
                    continue
                shape = path_of(p)
                if kind == "track":
                    s = QPainterPathStroker()
                    s.setWidth(max(p["w"], 0.8))
                    shape = s.createStroke(shape)
                if shape.contains(pt):
                    self.drag = None
                    self.push()
                    # seluruh rangkaian yang tersambung ikut diubah
                    group = linked_to(flat, [p])
                    on = not any(q.get("gnd") for q in group)
                    for q in group:
                        q["gnd"] = on
                    self.update()
                    return

    def mouseMoveEvent(self, e):
        if self.pan is not None:
            self.off += e.position() - self.pan
            self.pan = e.position()
        self.cursor_mm = self.snap(self.to_mm(e.position()), e.modifiers())
        self.follow_direction(self.cursor_mm)
        if self.band:
            self.band[1] = self.to_mm(e.position())
        if self.drag:
            start, before, _ = self.drag
            # jarak geser dibulatkan, jadi ALT boleh ditekan/dilepas saat menggeser
            d = self.snap(self.to_mm(e.position()) - start, e.modifiers())
            self.items = copy.deepcopy(before[0])
            for i in self.sel:
                transform(self.items[i], lambda x, y: (x + d.x(), y + d.y()))
            self.drag = (start, before, not d.isNull())
        self.win.statusBar().showMessage(f"X {self.cursor_mm.x():.3f} mm   Y {self.cursor_mm.y():.3f} mm")
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MiddleButton:
            self.pan = None
        elif self.band and e.button() == Qt.LeftButton:
            a, b = self.band
            self.band = None
            if (b - a).manhattanLength() * self.scale < 5:  # hanya klik
                i = self.hit(a)
                if i is not None:
                    self.sel ^= {i}
            else:  # pilih semua yang seluruhnya di dalam kotak
                area = QRectF(a, b).normalized()
                self.sel |= {i for i, it in enumerate(self.items) if area.contains(bounds(it))}
            self.win.show_values()
            self.update()
        elif self.drag and e.button() == Qt.LeftButton:
            if self.drag[2]:
                self.undo_stack.append(self.drag[1])
                self.redo_stack.clear()
            self.drag = None

    def wheelEvent(self, e):
        delta = e.angleDelta().y() or e.angleDelta().x()
        mods = e.modifiers()
        if mods & (Qt.ControlModifier | Qt.ShiftModifier):
            step = delta / 2
            self.off += QPointF(step, 0) if mods & Qt.ControlModifier else QPointF(0, step)
            self.cursor_mm = self.snap(self.to_mm(e.position()))
            self.update()
            return
        before = self.to_mm(e.position())
        self.scale = min(200, max(2, self.scale * (1.15 if delta > 0 else 1 / 1.15)))
        self.off = e.position() - before * self.scale
        self.update()

    def keyPressEvent(self, e):
        if self.drag:
            return
        arrows = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0),
                  Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}
        if e.key() in arrows and self.sel:
            step = self.step(e.modifiers())
            if e.modifiers() & Qt.ShiftModifier:
                step *= 10
            dx, dy = (v * step for v in arrows[e.key()])
            if not e.isAutoRepeat():  # tombol ditahan = satu kali undo
                self.push()
            for i in self.sel:
                transform(self.items[i], lambda x, y: (x + dx, y + dy))
        elif e.key() == Qt.Key_Space:
            self.hfirst = not self.hfirst
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.finish_path()
        elif e.key() == Qt.Key_Escape:
            self.path = []
            self.floating = None
            self.sel.clear()
        self.update()

    def copy_sel(self):
        if not self.sel or self.drag:
            return False
        data = [self.items[i] for i in sorted(self.sel)]
        QApplication.clipboard().setText(json.dumps({"pcb_sederhana": data}))
        self.win.statusBar().showMessage(f"{len(data)} objek disalin")
        return True

    def cut_sel(self):
        if self.copy_sel():
            self.delete()

    def paste(self, at=None):
        if self.drag:
            return
        try:
            new = json.loads(QApplication.clipboard().text())["pcb_sederhana"]
        except (ValueError, KeyError, TypeError):
            return
        if not new:
            return
        self.win.set_tool("select")
        # titik acuan: pad pertama, agar pad tetap pas di grid
        pads = [p for it in new for p in parts(it) if p["t"] == "pad"]
        if pads:
            anchor = QPointF(pads[0]["x"], pads[0]["y"])
        else:
            anchor = self.snap(bounds(new[0]).topLeft())
        if at is not None:  # dari menu klik kanan
            self.cursor_mm = at
        elif not self.underMouse():  # lewat menu: mulai sedikit dari aslinya
            g = self.win.grid_value()
            self.cursor_mm = anchor + QPointF(2 * g, 2 * g)
        self.floating = (new, anchor)
        self.win.statusBar().showMessage("Klik kiri: letakkan   R: putar   Klik kanan / Esc: batal")
        self.update()

    def floating_items(self, at):
        """Salinan objek yang sedang ditempel, digeser ke posisi at."""
        new, anchor = self.floating
        d = at - anchor
        items = copy.deepcopy(new)
        for it in items:
            transform(it, lambda x, y: (x + d.x(), y + d.y()))
        return items

    def place_floating(self, at):
        new, anchor = self.floating
        self.floating = None
        self.push()
        self.sel = self.add_copies(copy.deepcopy(new), at - anchor)
        self.win.show_values()
        self.win.statusBar().showMessage(f"{len(new)} objek ditempel")
        self.update()

    def add_copies(self, new, d):
        """Tambahkan salinan yang digeser sejauh d; kembalikan indeksnya."""
        used = {it.get("name") for it in self.items}
        for it in new:
            transform(it, lambda x, y: (x + d.x(), y + d.y()))
            if it["t"] == "comp":
                if it["name"] in used:  # beri nomor label baru
                    entry = self.win.library.get(it.get("lib"), {})
                    prefix = entry.get("prefix") or it["name"].rstrip("0123456789") or "U"
                    it["name"] = self.free_name(prefix, used)
                used.add(it["name"])
        first = len(self.items)
        self.items.extend(new)
        return set(range(first, len(self.items)))

    def tile(self):
        """Perbanyak objek terpilih dalam susunan kolom x baris."""
        if not self.sel or self.drag:
            self.win.statusBar().showMessage("Pilih objek dulu")
            return
        r = QRectF()
        for i in self.sel:
            r = r.united(bounds(self.items[i]))
        g = self.win.grid_value()
        d = QDialog(self)
        d.setWindowTitle("Tile")
        form = QFormLayout(d)
        def count(label):
            w = QSpinBox()
            w.setRange(1, 100)
            form.addRow(label, w)
            return w
        def pitch(label, size):
            w = QDoubleSpinBox()
            w.setRange(-500, 500)  # negatif = ke kiri / ke atas
            w.setDecimals(3)
            w.setSuffix(" mm")
            w.setValue(math.ceil((size + 0.8) / g) * g)
            form.addRow(label, w)
            return w
        nx = count("Jumlah horizontal (X)")
        ny = count("Jumlah vertikal (Y)")
        px = pitch("Jarak X", r.width())
        py = pitch("Jarak Y", r.height())
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        form.addRow(buttons)
        if d.exec():
            self.make_tiles(nx.value(), ny.value(), px.value(), py.value())

    def make_tiles(self, nx, ny, px, py):
        if nx * ny < 2:
            return
        src = copy.deepcopy([self.items[i] for i in sorted(self.sel)])
        self.push()
        for iy in range(ny):
            for ix in range(nx):
                if ix or iy:  # posisi (0, 0) adalah aslinya
                    self.sel |= self.add_copies(copy.deepcopy(src), QPointF(ix * px, iy * py))
        self.update()

    def context_menu(self, at):
        menu = QMenu(self)
        has = bool(self.sel)
        for text, fn, on in (("Edit teks / label / nilai…\tE", self.win.edit_text, self.editable()),
                             (None, None, None),
                             ("Copy\tCtrl+C", self.copy_sel, has),
                             ("Cut\tCtrl+X", self.cut_sel, has),
                             ("Paste\tCtrl+V", lambda: self.paste(at), True),
                             ("Hapus\tDel", self.delete, has),
                             (None, None, None),
                             ("Putar\tR", self.rotate, has),
                             ("Tile…\tCtrl+T", self.tile, has)):
            if text is None:
                menu.addSeparator()
                continue
            a = menu.addAction(text)
            a.setEnabled(on)
            a.triggered.connect(lambda _=False, f=fn: f())
        return menu

    def delete(self):
        if self.sel and not self.drag:
            self.push()
            self.items = [it for i, it in enumerate(self.items) if i not in self.sel]
            self.sel.clear()
            self.update()

    def select_all(self):
        self.win.set_tool("select")
        self.sel = set(range(len(self.items)))
        self.update()

    def rotate(self):
        if self.floating:  # putar objek yang masih menempel di kursor
            new, a = self.floating
            for it in new:
                transform(it, lambda x, y: (a.x() - (y - a.y()), a.y() + (x - a.x())), True)
        elif self.tool == "comp":
            self.rot += 1
        elif self.sel:
            self.push()
            r = QRectF()
            for i in self.sel:
                r = r.united(bounds(self.items[i]))
            c = self.snap(r.center())
            for i in self.sel:
                transform(self.items[i], lambda x, y: (c.x() - (y - c.y()), c.y() + (x - c.x())), True)
        self.update()

class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ASG PCB")
        self.resize(1200, 750)
        self.library = builtin()
        try:
            self.library.update(json.loads(LIB_FILE.read_text()))
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            QMessageBox.warning(self, "Library rusak", str(err))
        self.canvas = c = Canvas(self)
        self.setCentralWidget(c)
        self.file_path = None
        self.last_split = ""
        self.saved = self.snapshot()

        self.menu_style = NoAltMenu()
        self.menuBar().setStyle(self.menu_style)
        self.view = "Semua"
        self.show_labels = self.show_vals = True
        self.auto45 = True
        def action(menu, text, fn, key=None):
            a = QAction(text, self)
            if key:
                a.setShortcuts([QKeySequence(k) for k in key.split(",")])
            a.triggered.connect(lambda _=False: fn())
            menu.addAction(a)
            return a

        m = self.menuBar().addMenu("&File")
        action(m, "Buka…", self.open_file, "Ctrl+O")
        action(m, "Simpan", self.save_file, "Ctrl+S")
        action(m, "Simpan sebagai…", self.save_as, "Ctrl+Shift+S")
        action(m, "Export PDF…", self.export_pdf, "Ctrl+E")
        m.addSeparator()
        action(m, "Keluar", self.close, "Ctrl+Q")

        m = self.menuBar().addMenu("&Edit")
        action(m, "Undo", lambda: c.history(c.undo_stack, c.redo_stack), "Ctrl+Z")
        action(m, "Redo", lambda: c.history(c.redo_stack, c.undo_stack), "Ctrl+Y")
        m.addSeparator()
        action(m, "Cut", c.cut_sel, "Ctrl+X")
        action(m, "Copy", c.copy_sel, "Ctrl+C")
        action(m, "Paste", c.paste, "Ctrl+V")
        action(m, "Tile…", c.tile, "Ctrl+T")
        m.addSeparator()
        action(m, "Putar", c.rotate, "R")
        action(m, "Hapus", c.delete, "Del,Backspace")
        action(m, "Pilih semua", c.select_all, "Ctrl+A")
        m.addSeparator()
        sub = m.addMenu("Bentuk lingkaran")
        action(sub, "Penuh (360°)", lambda: self.set_span(360), "F")
        action(sub, "Setengah (180°)", lambda: self.set_span(180), "H")
        action(sub, "Seperempat (90°)", lambda: self.set_span(90), "Q")

        m = self.menuBar().addMenu("&Gambar")
        group = QActionGroup(self)
        self.tool_actions = {}
        for text, name, key in (("Pilih", "select", "S"), ("Pad bulat", "round", "P"),
                ("Pad kotak", "rect", "K"), ("Jalur (bottom)", "track", "J"),
                ("Garis (top)", "line", "G"), ("Lingkaran / busur (top)", "arc", "L"),
                ("Polygon / ground (bottom)", "poly", "O")):
            a = action(m, text, lambda n=name: self.set_tool(n), key)
            a.setCheckable(True)
            group.addAction(a)
            a.setChecked(name == "select")
            self.tool_actions[name] = a

        m.addSeparator()
        a = action(m, "Teks", lambda: self.set_tool("text"), "X")
        a.setCheckable(True)
        group.addAction(a)
        self.tool_actions["text"] = a
        action(m, "Edit teks / label / nilai…", self.edit_text, "E")
        m.addSeparator()
        action(m, "Sisipkan gambar…", self.insert_image, "Ctrl+I")
        action(m, "Perbesar gambar", lambda: self.scale_image(1.1), "+,=")
        action(m, "Perkecil gambar", lambda: self.scale_image(1 / 1.1), "-")
        action(m, "Pindah layer gambar/teks (top/bottom)", self.flip_image_layer, "T")

        m = self.menuBar().addMenu("&Komponen")
        a = action(m, "Pasang komponen", lambda: self.set_tool("comp"), "C")
        a.setCheckable(True)
        group.addAction(a)
        self.tool_actions["comp"] = a
        action(m, "Jadikan komponen…", self.make_comp, "Ctrl+M")
        action(m, "Pecah komponen (untuk diedit)", self.split_comp, "Ctrl+B")
        action(m, "Hapus dari library…", self.delete_from_library)

        m = self.menuBar().addMenu("&Tampilan")
        views = QActionGroup(self)
        for n, name in enumerate(("Semua", "Top", "Bottom"), 1):
            a = action(m, name, lambda v=name: self.set_view(v), str(n))
            a.setCheckable(True)
            views.addAction(a)
            a.setChecked(n == 1)

        m.addSeparator()
        for title, attr, key in (("Jalur otomatis 45°", "auto45", "A"),
                                 ("Tampilkan label komponen", "show_labels", "N"),
                                 ("Tampilkan nilai komponen", "show_vals", "V")):
            a = QAction(title, self)
            a.setShortcut(QKeySequence(key))
            a.setCheckable(True)
            a.setChecked(True)
            a.toggled.connect(lambda on, at=attr: (setattr(self, at, on), c.update()))
            m.addAction(a)

        def bar():
            self.addToolBarBreak()
            b = QToolBar()
            self.addToolBar(b)
            return b
        first = bar()
        def combo(label, values):
            first.addWidget(QLabel(f" {label} "))
            w = QComboBox()
            w.addItems(values)
            first.addWidget(w)
            return w
        self.lib_box = combo("Komponen", list(self.library))
        self.lib_box.activated.connect(lambda _: self.tool_actions["comp"].trigger())
        self.grid = combo("Grid (mm)", ["2.0", "1.5", "1.0", "0.5", "0.1"])
        self.grid.setEditable(True)
        self.grid.setInsertPolicy(QComboBox.NoInsert)
        self.grid.setCurrentText("1.0")
        self.grid_last = 1.0
        self.grid.currentTextChanged.connect(c.update)
        self.grid.lineEdit().returnPressed.connect(c.setFocus)
        self.alt_grid = combo("ALT snap (mm)", ["0.5", "0.25", "0.1", "0.05"])
        self.alt_grid.setEditable(True)
        self.alt_grid.setInsertPolicy(QComboBox.NoInsert)
        self.alt_grid.setCurrentText("0.1")
        self.alt_last = 0.1
        self.alt_grid.lineEdit().returnPressed.connect(c.setFocus)

        second = bar()
        def spin(b, label, value, lo, key=None, hi=500):
            b.addWidget(QLabel(f" {label} "))
            s = QDoubleSpinBox()
            s.setRange(lo, hi)
            s.setValue(value)
            s.setSingleStep(0.1)
            s.setKeyboardTracking(False)
            if key:
                s.valueChanged.connect(lambda v, k=key: self.apply(k, v))
            b.addWidget(s)
            return s
        self.bw = spin(first, "Papan L", 50, 5)
        self.bh = spin(first, "Papan T", 40, 5)
        self.bw.editingFinished.connect(self.set_board)
        self.bh.editingFinished.connect(self.set_board)
        self.width_box = spin(second, "Lebar jalur", 1.0, 0.1, "width")
        self.pad_w = spin(second, "Pad diameter/lebar", 2.5, 0.3, "w")
        self.pad_h = spin(second, "Pad tinggi", 2.5, 0.3, "h")
        self.hole = spin(second, "Lubang", 0.8, 0.0, "hole")
        self.chamfer = spin(second, "Sudut 45°", 2.0, 0.0)
        third = bar()
        self.radius = spin(third, "Lingkaran: jari-jari", 5, 0.1, "r")
        self.start = spin(third, "Sudut awal", 0, 0, "start", 359)
        self.span = spin(third, "Besar busur", 360, 1, "span", 360)
        self.img_w = spin(third, "Lebar gambar", 20, 1, "img_w")
        self.text_size = spin(third, "Tinggi teks", 1.5, 0.5, "size")
        self.gap = spin(third, "Jarak isolasi", 0, 0, "gap", 10)

    def insert_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "Pilih gambar", "",
                                              "Gambar (*.png *.jpg *.jpeg *.bmp)")
        if not path:
            return
        img = QImage(path)
        if img.isNull():
            QMessageBox.warning(self, "Gagal", "Gambar tidak bisa dibuka.")
            return
        c = self.canvas
        self.set_tool("select")
        bw, bh = c.board
        w = min(bw * 0.6, bh * 0.6 * img.width() / img.height())
        at = c.snap(QPointF(bw / 2, bh / 2))
        c.push()
        c.items.append({"t": "img", "x": at.x(), "y": at.y(), "w": w, "h": w * img.height() / img.width(),
                        "rot": 0, "layer": "top", "data": encode_image(img)})
        c.sel = {len(c.items) - 1}
        self.show_values()
        c.update()

    def selected_images(self):
        c = self.canvas
        return [p for i in c.sel for p in parts(c.items[i]) if p["t"] == "img"]

    def edit_text(self):
        """Dialog edit: teks bebas, atau label/nilai/teks milik komponen."""
        c = self.canvas
        if c.drag or not c.editable():
            self.statusBar().showMessage("Pilih satu teks atau komponen dulu")
            return
        index = next(iter(c.sel))
        it = c.items[index]
        d = QDialog(self)
        d.setWindowTitle("Edit")
        d.setMinimumWidth(320)
        form = QFormLayout(d)
        edits = []  # (bagian, kunci, widget, nilai awal)

        def add_line(part, key, label):
            w = QLineEdit(part.get(key, ""))
            form.addRow(label, w)
            edits.append((part_no(part), key, w, w.text()))

        def add_size(part, label):
            w = QDoubleSpinBox()
            w.setRange(0.5, 500)
            w.setSingleStep(0.1)
            w.setSuffix(" mm")
            w.setValue(part["size"])
            form.addRow(label, w)
            edits.append((part_no(part), "size", w, w.value()))

        def part_no(part):
            """None = item itu sendiri, angka = nomor bagian di komponen."""
            if part is it:
                return None
            return next(n for n, p in enumerate(it["parts"]) if p is part)

        if it["t"] == "text":
            add_line(it, "text", "Isi teks:")
            add_size(it, "Tinggi teks:")
        else:
            add_line(it, "name", "Label:")
            add_line(it, "value", "Nilai (mis. 10k, 100uF):")
            texts = [p for p in it["parts"] if p["t"] == "text"]
            for n, p in enumerate(texts, 1):
                add_line(p, "text", f"Teks {n}:")
                add_size(p, f"Tinggi teks {n}:")

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        form.addRow(buttons)
        first = edits[0][2]
        first.setFocus()
        first.selectAll()
        if not d.exec():
            c.setFocus()
            return

        changes = []
        for no, key, w, old in edits:
            if isinstance(w, QLineEdit):
                new = w.text().strip()
                if key == "text" and not new:
                    continue  # teks kosong tidak terlihat, pakai yang lama
            else:
                new = w.value()
            if new != old:
                changes.append((no, key, new))
        if changes:
            c.push()
            for no, key, new in changes:
                target = c.items[index] if no is None else c.items[index]["parts"][no]
                target[key] = new
            self.show_values()
            c.update()
        c.setFocus()

    def scale_image(self, factor):
        if self.selected_images():
            self.canvas.push()
            for p in self.selected_images():
                p["w"] *= factor
                p["h"] *= factor
            self.show_values()
            self.canvas.update()

    def flip_image_layer(self):
        c = self.canvas
        chosen = lambda: [p for i in c.sel for p in parts(c.items[i]) if p["t"] in ("img", "text")]
        if chosen():
            c.push()
            for p in chosen():
                p["layer"] = "bottom" if p["layer"] == "top" else "top"
            self.canvas.update()

    def grid_value(self):
        try:
            g = float(self.grid.currentText().replace(",", "."))
            if 0.05 <= g <= 50:
                self.grid_last = g
        except ValueError:
            pass
        return self.grid_last

    def alt_value(self):
        try:
            g = float(self.alt_grid.currentText().replace(",", "."))
            if 0.01 <= g <= 50:
                self.alt_last = g
        except ValueError:
            pass
        return self.alt_last

    def set_view(self, name):
        self.view = name
        self.canvas.update()

    def set_span(self, v):
        self.span.setValue(v)

    def set_spin(self, s, v):
        s.blockSignals(True)
        s.setValue(v)
        s.blockSignals(False)

    def set_tool(self, name):
        c = self.canvas
        c.finish_path()
        c.floating = None  # ganti alat = batal paste
        c.tool = name
        c.sel.clear()
        self.tool_actions[name].setChecked(True)
        self.statusBar().showMessage("Alat: " + self.tool_actions[name].text())
        c.setFocus()
        c.update()

    def apply(self, key, v):
        """Ubah ukuran objek yang sedang dipilih."""
        c = self.canvas
        if not c.sel:
            return
        c.push()
        for i in c.sel:
            for p in parts(c.items[i]):
                if key == "width" and p["t"] == "track":
                    p["w"] = v
                elif key == "gap" and p["t"] == "poly":
                    p["gap"] = v
                elif key == "size" and p["t"] == "text":
                    p["size"] = v
                elif key == "img_w" and p["t"] == "img":
                    p["h"] *= v / p["w"]
                    p["w"] = v
                elif key in ("r", "start", "span") and p["t"] == "arc":
                    p[key] = v
                elif key in ("w", "h", "hole") and p["t"] == "pad":
                    p[key] = v
                    if key == "w" and p["shape"] == "round":
                        p["h"] = v
        c.update()

    def show_values(self):
        found = {}
        for i in self.canvas.sel:
            for p in parts(self.canvas.items[i]):
                found.setdefault(p["t"], p)
        values = []
        if "pad" in found:
            values += [(self.pad_w, found["pad"]["w"]), (self.pad_h, found["pad"]["h"]),
                       (self.hole, found["pad"]["hole"])]
        if "track" in found:
            values.append((self.width_box, found["track"]["w"]))
        if "arc" in found:
            a = found["arc"]
            values += [(self.radius, a["r"]), (self.start, a["start"]), (self.span, a["span"])]
        if "img" in found:
            values.append((self.img_w, found["img"]["w"]))
        if "text" in found:
            values.append((self.text_size, found["text"]["size"]))
        if "poly" in found:
            values.append((self.gap, found["poly"]["gap"]))
        for s, v in values:
            self.set_spin(s, v)

    def split_comp(self):
        c = self.canvas
        chosen = {i for i in c.sel if c.items[i]["t"] == "comp"}
        if not chosen:
            self.statusBar().showMessage("Pilih komponen dulu")
            return
        c.push()
        first = c.items[min(chosen)]
        self.last_split = first.get("lib", "")
        loose = [p for i in sorted(chosen) for p in copy.deepcopy(c.items[i]["parts"])]
        rest = [it for i, it in enumerate(c.items) if i not in chosen]
        c.items = rest + loose
        c.sel = set()  # agar tiap bagian bisa dipilih sendiri
        c.update()
        self.statusBar().showMessage("Komponen dipecah. Edit, pilih semua bagiannya, lalu Ctrl+M")

    def save_library(self):
        try:
            LIB_FILE.parent.mkdir(parents=True, exist_ok=True)
            LIB_FILE.write_text(json.dumps(self.library))
        except OSError as err:
            QMessageBox.warning(self, "Gagal menyimpan library", str(err))

    def delete_from_library(self):
        name = self.lib_box.currentText()
        original = builtin().get(name)
        question = (f"Kembalikan {name} ke bentuk bawaan?" if original
                    else f"Hapus {name} dari library?")
        if QMessageBox.question(self, "Library", question) != QMessageBox.Yes:
            return
        if original:
            self.library[name] = original
        else:
            del self.library[name]
            self.lib_box.removeItem(self.lib_box.currentIndex())
        self.save_library()
        self.canvas.update()

    def make_comp(self):
        c = self.canvas
        chosen = {i for i in c.sel if c.items[i]["t"] not in ("track", "poly")}
        ps = [copy.deepcopy(p) for i in sorted(chosen) for p in parts(c.items[i])]
        for p in ps:
            p.pop("gnd", None)
        pads = [p for p in ps if p["t"] == "pad"]
        if not pads:
            QMessageBox.information(self, "Jadikan komponen",
                "Pilih dulu pad dan garisnya (Shift+klik).")
            return
        name, ok = QInputDialog.getText(self, "Simpan komponen", "Nama komponen:",
                                        text=self.last_split)
        name = name.strip()
        if not ok or not name:
            return
        if name in self.library and QMessageBox.question(
                self, "Sudah ada", f"Timpa komponen {name}?") != QMessageBox.Yes:
            return
        prefix, ok = QInputDialog.getText(self, "Komponen baru", "Awalan label (R, C, U, ...):", text=self.library.get(name, {}).get("prefix", "U"))
        if not ok:
            return
        ox, oy = pads[0]["x"], pads[0]["y"]
        rel = {"t": "comp", "parts": ps}
        transform(rel, lambda x, y: (x - ox, y - oy))
        self.library[name] = {"prefix": prefix.strip() or "U", "parts": ps}
        self.save_library()
        if self.lib_box.findText(name) < 0:
            self.lib_box.addItem(name)
        self.lib_box.setCurrentText(name)
        c.push()
        c.items = [it for i, it in enumerate(c.items) if i not in chosen]
        c.sel.clear()
        c.rot = 0
        c.items.append(c.new_comp(QPointF(ox, oy)))
        c.update()

    def set_board(self):
        new = [self.bw.value(), self.bh.value()]
        if new != self.canvas.board:
            self.canvas.push()
            self.canvas.board = new
            self.canvas.update()

    def sync_board(self):
        self.bw.setValue(self.canvas.board[0])
        self.bh.setValue(self.canvas.board[1])

    def ask_path(self, save, ext):
        dialog = QFileDialog.getSaveFileName if save else QFileDialog.getOpenFileName
        path, _ = dialog(self, "Pilih file", "", f"*.{ext}")
        if path and save and not path.lower().endswith("." + ext):
            path += "." + ext
        return path

    def snapshot(self):
        return json.dumps({"board": self.canvas.board, "items": self.canvas.items}, sort_keys=True)

    def set_file(self, path):
        self.file_path = path
        self.setWindowTitle(f"{Path(path).name} - ASG PCB")

    def closeEvent(self, event):
        event.accept() if self.confirm_discard() else event.ignore()

    def confirm_discard(self):
        self.canvas.finish_path()
        if self.snapshot() == self.saved:
            return True
        box_ = QMessageBox(QMessageBox.Warning, "Perubahan belum disimpan",
                           "Perubahan belum disimpan. Simpan dulu?", parent=self)
        save = box_.addButton("Simpan", QMessageBox.AcceptRole)
        discard = box_.addButton("Tidak simpan", QMessageBox.DestructiveRole)
        cancel = box_.addButton("Batal", QMessageBox.RejectRole)
        box_.setDefaultButton(save)
        box_.setEscapeButton(cancel)
        box_.exec()
        clicked = box_.clickedButton()
        return clicked == discard or (clicked == save and self.save_file())

    def save_as(self):
        path = self.ask_path(True, "json")
        return bool(path) and self.save_to(path)

    def save_file(self):
        return self.save_to(self.file_path) if self.file_path else self.save_as()

    def save_to(self, path):
        if path:
            try:
                data = self.snapshot()
                Path(path).write_text(data)
                self.saved = data
                self.set_file(path)
                self.statusBar().showMessage(f"Tersimpan: {path}")
                return True
            except OSError as err:
                QMessageBox.warning(self, "Gagal menyimpan", str(err))
        return False

    def open_file(self):
        if not self.confirm_discard():
            return
        path = self.ask_path(False, "json")
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text())
            items, board = data["items"], data["board"]
        except (OSError, ValueError, KeyError) as err:
            QMessageBox.warning(self, "Gagal membuka", str(err))
            return
        c = self.canvas
        c.items, c.board, c.path = items, board, []
        c.floating = None
        c.undo_stack.clear()  # undo tidak boleh membawa isi file lama ke file ini
        c.redo_stack.clear()
        c.sel.clear()
        self.sync_board()
        self.saved = self.snapshot()
        self.set_file(path)
        c.update()

    def export_options(self):
        d = QDialog(self)
        d.setWindowTitle("Export PDF")
        layout = QVBoxLayout(d)
        checks = [QCheckBox("Sembunyikan pad di layer top"),
                  QCheckBox("Mirror halaman top"), QCheckBox("Mirror halaman bottom"),
                  QCheckBox("Cetak label komponen"), QCheckBox("Cetak nilai komponen"),
                  QCheckBox("Tambah halaman soldermask (bottom)"),
                  QCheckBox("Soldermask negatif (latar hitam, pad putih)")]
        checks[3].setChecked(self.show_labels)
        checks[4].setChecked(self.show_vals)
        checks[5].setChecked(True)
        for check in checks:
            layout.addWidget(check)
        form = QFormLayout()
        grow = QDoubleSpinBox()
        grow.setRange(0, 2)
        grow.setSingleStep(0.05)
        grow.setValue(0.1)
        grow.setSuffix(" mm")
        form.addRow("Pelebaran bukaan tiap sisi", grow)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        layout.addWidget(buttons)
        return [x.isChecked() for x in checks] + [grow.value()] if d.exec() else None

    def export_pdf(self):
        self.canvas.finish_path()
        options = self.export_options()
        if options is None:
            return
        path = self.ask_path(True, "pdf")
        if not path:
            return
        hide_pads, mirror_top, mirror_bottom, labels, values, mask, negative, grow = options
        w, h = self.canvas.board
        pdf = QPdfWriter(path)
        if w <= 190 and h <= 277:
            pdf.setPageSize(QPageSize(QPageSize.A4))
        else:
            pdf.setPageSize(QPageSize(QSizeF(w + 20, h + 20), QPageSize.Millimeter))
        pdf.setPageMargins(QMarginsF(0, 0, 0, 0))
        pdf.setResolution(1200)
        qp = QPainter()
        if not qp.begin(pdf):
            QMessageBox.warning(self, "Gagal export", "File PDF tidak bisa ditulis.")
            return
        qp.setRenderHint(QPainter.Antialiasing)
        items = self.canvas.items
        # Halaman 1: bottom (jalur + pad). Halaman 2: top (komponen).
        # Halaman 3 (opsional): soldermask bottom, arah cermin sama dengan halaman 1.
        pages = [(mirror_bottom, lambda: draw(qp, items, silk=False)),
                 (mirror_top, lambda: draw(qp, items, tracks=False, pads=not hide_pads,
                                           labels=labels, values=values))]
        if mask:
            pages.append((mirror_bottom,
                          lambda: draw_mask(qp, items, self.canvas.board, grow, negative)))
        for n, (mirror, paint) in enumerate(pages):
            if n:
                pdf.newPage()
            qp.save()
            qp.scale(1200 / 25.4, 1200 / 25.4)
            qp.translate(10, 10)
            if mirror:
                qp.translate(w, 0)
                qp.scale(-1, 1)
            qp.setClipRect(QRectF(-.2, -.2, w + .4, h + .4))
            paint()
            if n == 2:  # garis batas papan hanya di halaman soldermask
                outline = QPainterPath()
                outline.addRect(QRectF(0, 0, w, h))
                qp.strokePath(outline, QPen(QColor("black"), 0.2))
            qp.restore()
        qp.end()
        self.statusBar().showMessage(f"PDF tersimpan: {path}")

if __name__ == "__main__":
    QLocale.setDefault(QLocale.c())  # desimal pakai titik
    app = QApplication(sys.argv)
    # samakan dengan nama file asg-pcb.desktop agar ikon di taskbar/dock benar
    app.setApplicationName("asg-pcb")
    app.setDesktopFileName("asg-pcb")
    app.setWindowIcon(QIcon(str(ICON_FILE)))
    win = Window()
    win.show()
    sys.exit(app.exec())
