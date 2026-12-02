"""Classificador oficial e preparação do par de extratores compatível."""
from hashlib import sha256
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from core.exceptions import AssistenteError
from core.installation import write_file
from internet.http_client import HTTPClient
from internet.security import NetworkPolicy, url_parts

VERSION = "0.3.0"
EXTRACTOR_VERSION = "v0.5.1"
UPSTREAM = f"https://github.com/dscripka/openWakeWord/releases/tag/{EXTRACTOR_VERSION}"
LICENSING = "https://github.com/dscripka/openWakeWord/issues/357"
DOWNLOAD = f"https://github.com/dscripka/openWakeWord/releases/download/{EXTRACTOR_VERSION}"
LEGACY_DEFAULT = f"models/wake/matuto-{VERSION}"
COMPONENTS = {
    "matuto.onnx": (295649, "24e6b899bbabc721de6ad5f4089b6f2ab63fe4e4c928d69131aabb3cbd42bf5f"),
    "melspectrogram.onnx": (1087958, "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f"),
    "embedding_model.onnx": (1326578, "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f"),
}
EXTRACTORS = tuple(list(COMPONENTS)[1:])
CONSENT = (f"Obter os extratores para uso local no detector Matuto?\n"
           f"Fonte oficial: {UPSTREAM}\n"
           f"Tamanho máximo: {sum(COMPONENTS[name][0] for name in EXTRACTORS):,} bytes.\n"
           "O openWakeWord disponibiliza os arquivos para download. Os termos específicos de "
           f"redistribuição e uso comercial seguem sem esclarecimento: {LICENSING}\n"
           "Confirme apenas se o seu uso for permitido pelas condições da fonte.")


def native(model):
    return model in {"matuto", LEGACY_DEFAULT, f"data/{LEGACY_DEFAULT}"}


def external_folder(paths):
    return paths.voice_storage(LEGACY_DEFAULT)


def model_source(paths, model):
    if not native(model):
        return paths.voice_storage(model)
    folder = external_folder(paths)
    return {"matuto.onnx": files("voice").joinpath("resources", "matuto.onnx"),
            **{name: folder / name for name in EXTRACTORS}}


def components(source):
    return source if isinstance(source, dict) else {name: source / name for name in COMPONENTS}


def read_verified(path, name):
    size, digest = COMPONENTS[name]
    if isinstance(path, Path) and path.is_symlink():
        raise AssistenteError(f"{name} deve ser um arquivo local independente.")
    try:
        with path.open("rb") as stream:
            data = stream.read(size + 1)
    except OSError as exc:
        raise AssistenteError(f"{name} ausente ou ilegível.") from exc
    if len(data) != size or sha256(data).hexdigest() != digest:
        raise AssistenteError(f"{name} falhou na verificação de tamanho ou SHA-256.")
    return data


def verified(path, name):
    try:
        read_verified(path, name)
    except AssistenteError:
        return False
    return True


def runtime():
    import onnxruntime as ort

    if "CPUExecutionProvider" not in ort.get_available_providers():
        raise AssistenteError("ONNX Runtime sem CPUExecutionProvider. Instale o extra voice com um wheel CPU compatível.")
    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    return ort, options


def session(backend, name, path, *, pinned):
    ort, options = backend
    data = read_verified(path, name) if pinned else str(path)
    engine = ort.InferenceSession(data, options, providers=["CPUExecutionProvider"])
    inputs, outputs = engine.get_inputs(), engine.get_outputs()
    if len(inputs) != 1 or len(outputs) != 1 or any(node.type != "tensor(float)" for node in (inputs[0], outputs[0])):
        raise AssistenteError(f"Interface ONNX incompatível em {name}.")
    shape, result = inputs[0].shape, outputs[0].shape
    expected = {"matuto.onnx": ("features", 3, (96,), (1, 1)),
                "melspectrogram.onnx": ("input", 2, (), (32,)),
                "embedding_model.onnx": ("input_1", 4, (76, 32, 1), (1, 1, 96))}
    input_name, rank, tail, output_tail = expected[name]
    if (inputs[0].name != input_name or len(shape) != rank or (tail and tuple(shape[-len(tail):]) != tail)
            or tuple(result[-len(output_tail):]) != output_tail
            or name == "matuto.onnx" and (outputs[0].name != "score" or not isinstance(shape[1], int) or shape[1] <= 0)):
        raise AssistenteError(f"Contrato de entrada ou saída incompatível em {name}.")
    if pinned and name == "matuto.onnx" and engine.get_modelmeta().custom_metadata_map.get("model_version") != VERSION:
        raise AssistenteError("O classificador ONNX tem outra versão.")
    return engine


def report(paths, model):
    source = model_source(paths, model)
    pinned = isinstance(source, dict)
    try:
        backend, runtime_state = runtime(), "CPU disponível"
    except Exception:
        backend, runtime_state = None, "Instale o extra voice ou full com ONNX Runtime CPU compatível."
    rows = {}
    for name, item in components(source).items():
        exists = item.is_file()
        intact = exists and verified(item, name)
        guidance = ("Reinstale o pacote Assistente IA 0.8.1." if name == "matuto.onnx" else
                    "Execute assistente voice wake prepare ou use Preparar extratores na GUI.") if pinned else (
                    "Verifique o diretório personalizado ou selecione o detector oficial.")
        expected = VERSION if name == "matuto.onnx" else EXTRACTOR_VERSION
        row = {"versao": expected if intact else None, "versao_esperada": expected if pinned else None,
               "origem": ("pacote Harness" if name == "matuto.onnx" else UPSTREAM) if pinned else "diretório personalizado",
               "caminho": str(item), "presente": exists, "integridade": "SHA-256 confirmado" if intact else
               "ausente" if not exists else "divergente do catálogo", "onnx": "pendente", "orientacao": guidance}
        if exists and (intact or not pinned):
            if backend is None:
                row["orientacao"] = runtime_state
            else:
                try:
                    engine = session(backend, name, item, pinned=pinned)
                    if name == "matuto.onnx":
                        row["versao"] = engine.get_modelmeta().custom_metadata_map.get("model_version")
                    row.update(onnx="carregável em CPU", orientacao=None)
                except Exception as exc:
                    row.update(onnx="incompatível", erro=type(exc).__name__,
                               orientacao=f"{guidance} Confira a versão do ONNX Runtime e o contrato do componente.")
        rows[name] = row
    return {"detector": "Matuto", "versao_oficial": VERSION, "modo": "oficial" if pinned else "personalizado",
            "disponivel": all(row["onnx"] == "carregável em CPU" for row in rows.values()),
            "runtime": runtime_state, "versao_onnxruntime": backend[0].__version__ if backend else None, "componentes": rows}


class ReleasePolicy(NetworkPolicy):
    @staticmethod
    def parts(url):
        p, host, port = url_parts(url, signed_query=urlsplit(url).hostname == "release-assets.githubusercontent.com")
        if (p.scheme != "https" or port != 443 or p.fragment
                or not (host == "release-assets.githubusercontent.com"
                        or host == "github.com" and p.path.startswith("/dscripka/openWakeWord/releases/download/") and not p.query)):
            raise AssistenteError("Destinatário inesperado no download dos extratores.")
        return p, host, port


class ReleaseClient(HTTPClient):
    @staticmethod
    def normalize(url):
        ReleasePolicy.parts(url)
        return url


def needs_preparation(paths):
    folder = external_folder(paths)
    return any(not verified(folder / name, name) for name in EXTRACTORS)


def prepare(paths, checkpoint=lambda: None, progress=lambda text: None):
    from .models import lock

    folder = external_folder(paths)
    with lock(folder):
        checkpoint()
        needed = [name for name in EXTRACTORS if not verified(folder / name, name)]
        if not needed:
            return False
        try:
            backend = runtime()
        except ImportError as exc:
            raise AssistenteError("Instale o extra voice ou full para preparar os extratores.") from exc
        classifier = model_source(paths, "matuto")["matuto.onnx"]
        session(backend, "matuto.onnx", classifier, pinned=True)
        client = ReleaseClient(ReleasePolicy(), timeout=90)
        with TemporaryDirectory(dir=folder.parent, prefix=f".{folder.name}-") as temp:
            staging = Path(temp)
            for name in needed:
                checkpoint()
                size, _ = COMPONENTS[name]
                progress(f"Baixando {name} ({size:,} bytes)…")
                with client.open(f"{DOWNLOAD}/{name}", limit=size, idle_timeout=15) as (_, _, chunks):
                    payload = bytearray()
                    for chunk in chunks:
                        checkpoint()
                        payload.extend(chunk)
                write_file(staging / name, payload)
                session(backend, name, staging / name, pinned=True)
            checkpoint()
            folder.mkdir(mode=0o700, exist_ok=True)
            for name in needed:
                (staging / name).replace(folder / name)
    return True
