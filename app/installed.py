"""Windows Başlat menüsündeki kayıtlı uygulamaları adla eşleştir."""
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import subprocess
import unicodedata


def key(s):
    text = unicodedata.normalize("NFKC", s).casefold().replace("i\u0307", "i").replace("ı", "i")
    return " ".join(text.split())


@lru_cache(maxsize=1)
def catalog():
    ps = Path(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    query = ("[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
             "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress")
    data = subprocess.check_output([str(ps), "-NoProfile", "-NonInteractive", "-Command", query],
                                   creationflags=subprocess.CREATE_NO_WINDOW, timeout=12)
    items = json.loads(data.decode("utf-8-sig"))
    return [(item["Name"], item["AppID"]) for item in items if item.get("Name") and item.get("AppID")]


def resolve(name):
    aliases = {"cmd": "Komut İstemi", "powershell": "Windows PowerShell", "wt": "Terminal",
               "open code": "OpenCode", "open kod": "OpenCode", "windows terminal": "Terminal"}
    target = key(name)
    target = key(aliases.get(target, target))
    entries = catalog()
    for suffix in ("", "yi", "yu", "yü", "i", "u", "ü"):
        if not target.endswith(suffix):
            continue
        candidates = [(label, ident) for label, ident in entries if key(label) + suffix == target]
        if len(candidates) > 1:
            raise ValueError("Aynı adlı birden fazla uygulama bulundu.")
        if candidates:
            label, ident = candidates[0]
            if re.search(r'["\r\n\x00]', ident):
                raise ValueError("Geçersiz uygulama kaydı.")
            return label, ident
    raise ValueError(f"Başlat menüsünde {name} bulunamadı. Uygulamanın tam adını yazın.")


def launch(name):
    label, ident = resolve(name)
    exe = Path(os.environ["SystemRoot"], "explorer.exe")
    subprocess.Popen([str(exe), "shell:AppsFolder\\" + ident], shell=False)
    return label
