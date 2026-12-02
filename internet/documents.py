import hashlib
import os
import re
import stat
import tempfile
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit
from uuid import uuid4

from core.exceptions import ToolError
from storage.database import now

TYPES = {"application/pdf": {".pdf"}, "image/png": {".png"}, "image/jpeg": {".jpg", ".jpeg"},
         "image/webp": {".webp"}, "text/plain": {".txt"}, "text/csv": {".csv"}, "application/zip": {".zip"},
         "application/vnd.openxmlformats-officedocument.wordprocessingml.document": {".docx"},
         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {".xlsx"},
         "application/vnd.oasis.opendocument.text": {".odt"}, "application/vnd.oasis.opendocument.spreadsheet": {".ods"}}


def private_dir(path):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.stat()
    if path.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ToolError("O diretório de artefatos deve ser privado e pertencer ao usuário.")
    return path


def safe_name(original, mime):
    suffixes = TYPES.get(mime)
    if not suffixes:
        raise ToolError("Tipo de download fora da lista de documentos permitidos.")
    original = original or "arquivo"
    if "/" in original or "\\" in original or original.startswith(".") or any(ord(c) < 32 for c in original):
        raise ToolError("Nome de download inválido.")
    suffix = Path(original).suffix.lower()
    if suffix and suffix not in suffixes:
        raise ToolError("Extensão incompatível com o tipo de documento.")
    normalized = unicodedata.normalize("NFKD", Path(original).stem).encode("ascii", "ignore").decode()
    return (re.sub(r"[^a-zA-Z0-9_-]+", "-", normalized).strip("-")[:80] or "arquivo") + (suffix or sorted(suffixes)[0])


def save_chunks(directory, filename, chunks):
    target = private_dir(directory) / filename
    temporary = None
    digest = hashlib.sha256()
    total = 0
    try:
        with tempfile.NamedTemporaryFile(dir=directory, prefix=".parcial-", delete=False) as stream:
            temporary = Path(stream.name)
            for data in chunks:
                digest.update(data)
                total += len(data)
                stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, target, follow_symlinks=False)
    except FileExistsError as exc:
        raise ToolError("O arquivo de destino já existe.") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return total, digest.hexdigest()


class Downloads:
    def __init__(self, http, directory, limit):
        self.http, self.directory, self.limit = http, directory, limit

    def download(self, url, timeout):
        with self.http.open(url, timeout=timeout, limit=self.limit) as (final, headers, chunks):
            mime = headers.get_content_type()
            original = headers.get_filename() or unquote(Path(urlsplit(final).path).name)
            filename = safe_name(original, mime)
            identifier = uuid4().hex[:12]
            iterator = iter(chunks)
            prefix = bytearray()
            while len(prefix) < 12:
                chunk = next(iterator, b"")
                if not chunk:
                    break
                prefix.extend(chunk)
            initial = bytes(prefix)
            signatures = {".pdf": b"%PDF-", ".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff",
                          ".zip": b"PK", ".docx": b"PK", ".xlsx": b"PK", ".ods": b"PK", ".odt": b"PK", ".webp": b"RIFF"}
            signature = signatures.get(Path(filename).suffix)
            if not initial or (signature and not initial.startswith(signature)) or (not signature and b"\0" in initial):
                raise ToolError("O conteúdo recebido é incompatível com o tipo declarado.")
            from itertools import chain
            local = f"{identifier}-{filename}"
            length, sha = save_chunks(self.directory, local, chain((initial,), iterator))
        return {"id": identifier, "original": original[:160], "arquivo": local, "tipo": mime, "bytes": length,
                "sha256": sha, "data": now(), "estado": "completed", "url": final}

    def pdf_bytes(self, filename, *, expected=None):
        if Path(filename).name != filename or not filename.endswith(".pdf"):
            raise ToolError("Identificador de PDF inválido.")
        fd = os.open(self.directory / filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > self.limit:
                raise ToolError("PDF local ultrapassa os limites.")
            data = source.read(self.limit + 1)
            if expected and (len(data) != expected["bytes"] or hashlib.sha256(data).hexdigest() != expected["sha256"]):
                raise ToolError("O PDF local diverge do tamanho ou SHA-256 registrado.")
            return data


def pdf(data, *, first=1, last=None, term=None):
    if not data.startswith(b"%PDF-"):
        raise ToolError("O conteúdo não é um PDF válido.")
    try:
        import pymupdf
    except ImportError as exc:
        raise ToolError("Instale o extra pdf para ler PDFs.") from exc
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                raise ToolError("PDF protegido por senha.")
            requested_last = last
            last = min(last, len(doc)) if last is not None else first
            if not 1 <= first <= last <= len(doc) or last - first >= 5:
                raise ToolError(f"O PDF tem {len(doc)} página(s). Informe um intervalo existente de até cinco páginas.")
            rows, budget = [], 1800
            for page in range(first, last + 1):
                text = doc[page - 1].get_text()
                pos = text.casefold().find(term.casefold()) if term else 0
                if pos < 0:
                    continue
                excerpt = text[max(0, pos - 80):][: min(650, budget)]
                rows.append({"pagina": page, "texto": excerpt, "sem_texto": not bool(text.strip())})
                budget -= len(excerpt)
            meta = {key: doc.metadata[key][:160] for key in ("title", "author", "creationDate") if doc.metadata.get(key)}
            return {"paginas_total": len(doc), "paginas": rows, "metadados": meta,
                    **({"ultima_pagina_solicitada": requested_last} if requested_last is not None and requested_last > last else {})}
    except (ValueError, RuntimeError) as exc:
        raise ToolError("Falha ao interpretar o PDF.") from exc


def render_pdf(data, number):
    if not data.startswith(b"%PDF-"):
        raise ToolError("O conteúdo não é um PDF válido.")
    try:
        import pymupdf
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass or not 1 <= number <= len(doc):
                raise ToolError("Página inacessível no PDF.")
            page = doc[number - 1]
            dimension = max(page.rect.width, page.rect.height)
            if not 1 <= dimension <= 40000:
                raise ToolError("Dimensões inválidas no PDF.")
            scale = min(2, 1350 / dimension)
            return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes("jpeg", jpg_quality=65)
    except (ImportError, ValueError, RuntimeError) as exc:
        raise ToolError("Não foi possível renderizar a página do PDF.") from exc
