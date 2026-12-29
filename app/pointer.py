"""Pasif, tıklamaları alttaki pencereye geçiren asistan göstergesi."""
import ctypes
import tkinter as tk

LABELS = {
    "open_folder": "Klasör aç", "show_desktop": "Masaüstü",
    "click": "Tıkla", "double_click": "Çift tıkla", "right_click": "Sağ tıkla",
    "open_app": "Uygulama", "open_browser": "Tarayıcı", "type": "Metin girişi",
    "hotkey": "Kısayol", "key": "Tuş", "scroll": "Kaydır",
    "desktop_note": "Yeni not", "replace_note": "Metni değiştir", "ocr_read": "Ekranı oku",
    "copy_file": "Kopyala", "move_file": "Taşı", "delete_file": "Sil",
}


class Pointer:
    def __init__(self, root):
        self.root = root
        self.sequence = 0
        win = self.win = tk.Toplevel(root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True, "-transparentcolor", "#010203")
        self.canvas = tk.Canvas(win, bg="#010203", highlightthickness=0, width=280, height=140)
        self.canvas.pack()
        win.update_idletasks()
        user = ctypes.windll.user32
        self.hwnd = user.GetParent(win.winfo_id()) or win.winfo_id()
        # WS_EX_LAYERED | TRANSPARENT | NOACTIVATE | TOOLWINDOW
        flags = user.GetWindowLongW(self.hwnd, -20) | 0x080800A0
        user.SetWindowLongW(self.hwnd, -20, flags)
        if user.GetWindowLongW(self.hwnd, -20) & 0x080800A0 != 0x080800A0:
            win.destroy()
            raise OSError("Pasif gösterge kurulamadı")

    def show(self, label, point=None, ok=None):
        self.sequence += 1
        seq = self.sequence
        w, h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x, y = point if point else (w // 2 - 86, 36)
        left, top = max(0, min(w - 280, x - 40)), max(0, min(h - 140, y - 42))
        x, y = x - left, y - top
        color = "#ff806c" if ok is False else "#50f2c2" if ok else "#75dcff"
        c = self.canvas
        c.delete("all")
        bx = min(76, max(4, x + 19))
        by = y + 30 if y < 72 else y - 68
        c.create_rectangle(bx, by, bx + 199, by + 32, fill="#10182a", outline=color, width=2)
        c.create_text(bx+9, by+16, anchor="w", fill=color, text=label[:27], font=("Segoe UI", -13, "bold"))
        if point:
            c.create_polygon(x,y,x+4,y+27,x+11,y+19,x+18,y+32,x+24,y+28,x+17,y+16,x+28,y+15,
                             fill=color, outline="#10182a", width=2)
        self.win.geometry(f"280x140+{left}+{top}")
        self.win.deiconify()
        def frame(i):
            if seq != self.sequence:
                return
            if i >= (28 if point else 17):
                self.win.withdraw()
                return
            if point:
                r = 9 + i % 9 * 2
                c.delete("pulse")
                c.create_oval(x-r,y-r,x+r,y+r,outline=color,width=3,tags="pulse")
            self.win.after(40, frame, i+1)
        frame(0)
