"""Dosya eylemlerinin hedeflerini doğrudan kullanıcının ifadesinden al."""
import re
from pathlib import PureWindowsPath
from app.brain import Action
from app.windows_targets import note_path


def file_action(task):
    text = task.strip().rstrip(".!")
    result = re.fullmatch(r'(.+?) (?:dosyasını )?sil', text, re.I)
    if result:
        path = result[1].strip()
        desktop = re.fullmatch(r'masa ?üstündeki (.+)', path, re.I)
        if desktop:
            leaf = desktop[1].strip('"')
            if re.fullmatch(r'[\w -]+(?:\.[\w-]+)+', leaf):
                path = str(note_path("test").parent / leaf)
            else:
                return None
        path = path.strip('"')
        if valid(path):
            return Action("delete_file", {"path": path}, say="Dosya silindi.")
    pair = re.fullmatch(r'"([^"]+)" (?:dosyasını )?"([^"]+)" (?:konumuna )?(kopyala|taşı)', text, re.I)
    if pair and valid(pair[1]) and valid(pair[2]):
        copy = pair[3].lower() == "kopyala"
        return Action("copy_file" if copy else "move_file", {"src": pair[1], "dst": pair[2]},
                      say="Dosya kopyalandı." if copy else "Dosya taşındı.")
    return None


def valid(path):
    p = PureWindowsPath(path)
    return (bool(re.fullmatch(r'[a-zA-Z]:[\\/][^:*?"<>|\r\n]+', path)) and bool(p.name)
            and ".." not in p.parts and not any(part.endswith((" ", ".")) for part in p.parts))
