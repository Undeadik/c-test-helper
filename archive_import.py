from io import BytesIO
from ntpath import isreserved
from pathlib import PureWindowsPath
import stat
import zipfile
import zlib


MAX_ZIP = 10 * 1024 * 1024
MAX_UNPACKED = 50 * 1024 * 1024
MAX_ENTRIES = 500
SOURCE_SUFFIXES = {".c", ".h"}
MAX_TEST_TEXT = 8192


class ImportErrorMessage(ValueError):
    pass


def import_zip(data, *, keep_sources=False, keep_texts=False):
    """Validate the ZIP and optionally retain C sources and bounded TXT data."""
    if len(data) > MAX_ZIP:
        raise ImportErrorMessage("Размер ZIP превышает 10 МиБ.")

    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ENTRIES:
                raise ImportErrorMessage("В ZIP больше 500 записей.")
            if sum(entry.file_size for entry in entries) > MAX_UNPACKED:
                raise ImportErrorMessage("Объём распакованных данных превышает 50 МиБ.")

            paths = {}
            explicit = set()
            sources = {}
            texts = {}
            total = 0
            for entry in entries:
                name = entry.orig_filename
                directory = name.endswith("/")
                parts = (name[:-1] if directory else name).split("/")
                if len(name) > 1024 or any(
                    not part or part in {".", ".."} or part.endswith((" ", "."))
                    or any(char in '<>:"\\|?*' or ord(char) < 32 for char in part)
                    or len(part) > 255 or isreserved(part)
                    for part in parts
                ):
                    raise ImportErrorMessage("В ZIP есть недопустимый путь.")

                kind = stat.S_IFMT(entry.external_attr >> 16)
                if kind not in {0, stat.S_IFDIR if directory else stat.S_IFREG} or (
                    entry.create_system == 0 and entry.external_attr & 0x400
                ):
                    raise ImportErrorMessage("ZIP содержит ссылку или специальную запись.")

                for index in range(1, len(parts) + 1):
                    path = "/".join(parts[:index])
                    key = path.casefold()
                    record = (path, index < len(parts) or directory)
                    if paths.setdefault(key, record) != record:
                        raise ImportErrorMessage("В ZIP есть конфликтующие пути.")
                if key in explicit:
                    raise ImportErrorMessage("В ZIP есть повторяющиеся пути.")
                explicit.add(key)

                suffix = PureWindowsPath(name).suffix.lower()
                source = not directory and suffix in SOURCE_SUFFIXES
                text = keep_texts and not directory and suffix == ".txt"
                content = bytearray()
                entry_size = 0
                with archive.open(entry) as stream:
                    while chunk := stream.read(64 * 1024):
                        entry_size += len(chunk)
                        total += len(chunk)
                        if total > MAX_UNPACKED:
                            raise ImportErrorMessage("Объём распакованных данных превышает 50 МиБ.")
                        if source and keep_sources:
                            content.extend(chunk)
                        if text and entry.file_size <= MAX_TEST_TEXT:
                            content.extend(chunk[:MAX_TEST_TEXT + 1 - len(content)])
                if entry_size != entry.file_size:
                    raise zipfile.BadZipFile("Uncompressed size mismatch")
                if source:
                    sources[name] = bytes(content)
                if text:
                    texts[name] = bytes(content) if entry_size <= MAX_TEST_TEXT else None
    except ImportErrorMessage:
        raise
    except (zipfile.BadZipFile, EOFError, RuntimeError, zlib.error, OSError, ValueError) as error:
        raise ImportErrorMessage("Не удалось прочитать ZIP. Проверьте, что архив цел и не защищён паролем.") from error

    if not any(PureWindowsPath(path).suffix.lower() == ".c" for path in sources):
        raise ImportErrorMessage("В ZIP нет ни одного файла .c.")
    names = sorted(sources, key=str.casefold)
    result = {name: sources[name] for name in names} if keep_sources else names
    return (result, texts) if keep_texts else result
