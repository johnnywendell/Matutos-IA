"""Instalação supervisionada dos modelos STT publicados no Hugging Face Hub."""
from contextlib import contextmanager
from dataclasses import replace
from errno import ENOSPC
from fcntl import LOCK_EX, LOCK_NB, flock
from hashlib import sha1, sha256
import os
from pathlib import Path
from shutil import disk_usage, rmtree
from tempfile import TemporaryDirectory
from time import monotonic

from core.exceptions import AssistenteError
from core.installation import new_file, rename, safe_path, write_file
from internet.http_client import HTTPClient
from internet.security import NetworkError, NetworkPolicy, url_parts

from .model_catalog import CATALOG
from .stt import FasterWhisper, installation_verified, model_available


class ModelCancelled(AssistenteError):
    pass


class ModelIntegrityError(AssistenteError):
    pass


def location(paths, name):
    if name not in CATALOG:
        raise AssistenteError(f"Modelo STT desconhecido: {name}.")
    return paths.voice_storage(f"models/stt/faster-whisper-{name}")


def model_path(paths, name):
    target = location(paths, name)
    legacy = paths.storage(f"models/stt/faster-whisper-{name}")
    return legacy if not target.exists() and legacy.exists() else target


def cached_model(name):
    repo, revision, _ = CATALOG[name]
    xdg = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    home = Path(os.environ.get("HF_HOME") or xdg / "huggingface").expanduser()
    cache = Path(os.environ.get("HF_HUB_CACHE") or os.environ.get("HUGGINGFACE_HUB_CACHE") or home / "hub").expanduser()
    snapshot = cache / ("models--" + repo.replace("/", "--")) / "snapshots" / revision
    return snapshot if model_available(snapshot) else None


def inspect(paths, name):
    target = location(paths, name)
    path = model_path(paths, name)
    repository, revision, files = CATALOG[name]
    ready = installation_verified(path, name)
    # Preserve modelos preparados manualmente em versões anteriores.
    legacy = model_available(path) and not (path / ".verified").exists()
    pending = any(target.parent.glob(f".{target.name}-*"))
    state = ("verificado" if ready else "arquivos locais a verificar" if legacy else
             "incompleto" if path.exists() or pending else "ausente")
    cached = cached_model(name)
    return {"modelo": name, "origem": f"https://huggingface.co/{repository}/tree/{revision}", "licenca": "MIT",
            "caminho": str(path), "destino": str(target), "estado": state,
            "cache_hub": str(cached) if cached else None, "tamanho_estimado_bytes": sum(size for size, _ in files.values()),
            "instalado": ready, "disponivel_localmente": ready or legacy, "destino_ocupado": target.exists(),
            "removivel": target.is_dir()}


class HubPolicy(NetworkPolicy):
    @staticmethod
    def parts(url):
        p, host, port = url_parts(url, signed_query=True)
        cdn = host in {"cdn-lfs.huggingface.co", "cdn-lfs.hf.co", "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co",
                       "cas-bridge.xethub.hf.co", "us.aws.cdn.hf.co", "eu.aws.cdn.hf.co"}
        hub = host == "huggingface.co"
        if hub:
            url_parts(url)
        if p.scheme != "https" or port != 443 or p.fragment or not (cdn or hub):
            raise AssistenteError("Destino inesperado no download do Hugging Face Hub.")
        return p, host, port


class HubClient(HTTPClient):
    @staticmethod
    def normalize(url):
        HubPolicy.parts(url)
        return url


@contextmanager
def lock(target):
    safe_path(target)
    target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    flags = os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR | os.O_NONBLOCK
    with os.fdopen(os.open(target.with_suffix(".lock"), flags, 0o600), "rb") as stream:
        try:
            flock(stream, LOCK_EX | LOCK_NB)
        except BlockingIOError as exc:
            raise AssistenteError("Já há uma operação em andamento para este modelo.") from exc
        # Uma interrupção abrupta pode deixar staging. A trava protege a limpeza na próxima operação.
        for residue in target.parent.glob(f".{target.name}-*"):
            if residue.is_dir() and not residue.is_symlink():
                rmtree(residue)
        yield


def digest_for(size, expected):
    if len(expected) == 64:
        return sha256()
    return sha1(f"blob {size}\0".encode(), usedforsecurity=False)


def check_file(path, entry, checkpoint):
    size, expected = entry
    if not path.is_file() or path.stat().st_size != size:
        return False
    digest = digest_for(size, expected)
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            checkpoint()
            digest.update(chunk)
    return digest.hexdigest() == expected


def matches_catalog(path, name, checkpoint=lambda: None):
    return all(check_file(path / file, entry, checkpoint) for file, entry in CATALOG[name][2].items())


def load(config, path, checkpoint):
    engine = FasterWhisper(config, path)
    try:
        engine.prepare(checkpoint, lambda *args, **kwargs: None)
    finally:
        engine.close()


def verify(path, config, checkpoint, progress):
    progress("verificando arquivos", 0, 0)
    if not matches_catalog(path, config.model, checkpoint):
        raise ModelIntegrityError("Pesos ausentes, incompletos ou diferentes da revisão do catálogo. Use Reparar ou importe uma cópia oficial.")
    progress("carregando modelo", 0, 0)
    # Valide os pesos em CPU. Configurações de execução distintas são verificadas em seguida.
    cpu = replace(config, execution="cpu", compute_type="int8")
    load(cpu, path, checkpoint)
    if (config.execution, config.compute_type) != ("cpu", "int8"):
        load(config, path, checkpoint)


def download(target, name, checkpoint, progress):
    repository, revision, files = CATALOG[name]
    total = sum(size for size, _ in files.values())
    if disk_usage(target).free < total:
        raise AssistenteError(f"Espaço insuficiente. O download precisa de {total:,} bytes livres.")
    client = HubClient(HubPolicy(), timeout=1800)
    transferred, last = 0, monotonic()
    progress("baixando", 0, total)
    for file, (size, _) in files.items():
        destination = target / file
        url = f"https://huggingface.co/{repository}/resolve/{revision}/{file}"
        for attempt in range(2):
            checkpoint()
            received = transferred
            try:
                with client.open(url, limit=size, idle_timeout=20) as (_, _, chunks), new_file(destination) as output:
                    for chunk in chunks:
                        checkpoint()
                        output.write(chunk)
                        received += len(chunk)
                        now = monotonic()
                        if now - last >= 0.15:
                            last = now
                            progress("baixando", received, total)
                break
            except NetworkError as exc:
                if attempt or exc.network_category not in {"timeout", "falha_transporte"}:
                    raise
                destination.unlink(missing_ok=True)
                progress(f"repetindo transferência de {file}", transferred, total)
        if destination.stat().st_size != size:
            raise AssistenteError(f"Download incompleto ({file}). Tente novamente.")
        transferred = received
    progress("baixando", transferred, total)


def use_local(source, target, files, checkpoint):
    for file in files:
        checkpoint()
        original = (source / file).resolve(strict=True)
        destination = target / file
        try:
            os.link(original, destination)
        except OSError:
            if disk_usage(target).free < original.stat().st_size:
                raise AssistenteError("Espaço insuficiente para copiar os pesos do outro sistema de arquivos.")
            with original.open("rb") as stream, new_file(destination) as output:
                while chunk := stream.read(1024 * 1024):
                    checkpoint()
                    output.write(chunk)


def mark(path, state):
    with TemporaryDirectory(dir=path, prefix=".status-") as temp:
        marker = Path(temp) / ".verified"
        write_file(marker, (state + "\n").encode())
        marker.replace(path / ".verified")


def manage(paths, config, operation, name, checkpoint=lambda: None, progress=lambda *args: None, *, source=None):
    try:
        return _manage(paths, config, operation, name, checkpoint, progress, source)
    except OSError as exc:
        if exc.errno == ENOSPC:
            raise AssistenteError("Espaço insuficiente no diretório de modelos. Libere espaço e tente novamente.") from exc
        raise


def _manage(paths, config, operation, name, checkpoint, progress, source):
    target = location(paths, name)
    config = replace(config, model=name)
    _, revision, files = CATALOG[name]
    with lock(target):
        checkpoint()
        if operation == "verify":
            path = model_path(paths, name)
            try:
                verify(path, config, checkpoint, progress)
            except ModelIntegrityError:
                if path == target and (path / ".verified").is_file():
                    mark(path, "incompleto")
                raise
            checkpoint()
            if path == target:
                mark(path, revision)
            return {**inspect(paths, name), "verificacao": "arquivos íntegros e modelo carregável"}
        with TemporaryDirectory(dir=target.parent, prefix=f".{target.name}-") as work:
            staged = Path(work) / "model"
            if operation == "remove":
                if not target.is_dir():
                    raise AssistenteError("Não há modelo gerenciado neste diretório. As cópias externas são administradas na origem.")
                rename(target, staged)
            elif operation in {"download", "repair", "import"}:
                if operation == "download" and target.exists():
                    raise AssistenteError("Já existe uma instalação neste destino. Use Verificar ou Reparar.")
                if operation == "import" and source is None:
                    raise AssistenteError("Informe o diretório de origem dos arquivos oficiais.")
                if target.exists() and not target.is_dir():
                    raise AssistenteError(f"O destino está ocupado por um arquivo. Confira {target}.")
                staged.mkdir()
                local = (source if operation == "import" else
                         (cached_model(name) or (model_path(paths, name) if not target.exists() else None))
                         if operation == "download" else None)
                if local is not None and matches_catalog(local, name, checkpoint):
                    progress("reaproveitando arquivos locais", 0, 0)
                    use_local(local, staged, files, checkpoint)
                elif operation == "import":
                    raise AssistenteError("A origem não contém os arquivos íntegros desta revisão.")
                else:
                    download(staged, name, checkpoint, progress)
                verify(staged, config, checkpoint, progress)
                write_file(staged / ".verified", (revision + "\n").encode())
                checkpoint()
                rename(staged, target, exchange=target.exists())
            else:
                raise ValueError("Operação de modelo desconhecida.")
    return inspect(paths, name)
