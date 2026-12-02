import argparse
from hashlib import sha256
from http.server import HTTPServer, BaseHTTPRequestHandler
import json
from pathlib import Path
import secrets
import socket
from urllib.parse import unquote

from archive_import import ImportErrorMessage, MAX_ZIP, import_zip
from program_check import MAX_PROGRAM_JSON, prepare_tests, test_program
from scalar_check import analyze, test_scalar
from report_history import HISTORY_DIR, list_reports, make_report, report_path, save_report, start_time
from vector_check import test_vector, vector_profiles


ROOT = Path(__file__).resolve().parent
LOOPBACK = "127.0.0.1"
SESSION = secrets.token_urlsafe(32)
STATIC = {
    "/": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/demo-program-tests.json": ("demo-program-tests.json", "application/json"),
}
DEMOS = {
    "/api/demo": ("demo", "Встроенный демопроект"),
    "/api/demo-static": ("demo_static", "Демопроект статического вектора"),
    "/api/demo-program": ("demo_program", "Демопроект программы со stdin"),
    "/api/demo-strings": ("demo_strings", "Демопроект строковых функций"),
}
CHECKS = {
    "/api/check": ("scalar", test_scalar),
    "/api/vector-check": ("vector", test_vector),
    "/api/program-check": ("program", test_program),
}


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def respond(self, status, body, content_type, download=None):
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, http_status, **payload):
        self.respond(http_status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json")

    def do_GET(self):
        if self.headers.get("Host") != self.server.local_host:
            self.send_json(403, error="Откройте приложение по его локальному адресу.")
            return
        if self.path == "/api/history" or self.path.startswith("/api/history/"):
            self.get_history()
            return
        if self.path not in STATIC:
            self.send_json(404, error="Страница не найдена.")
            return
        filename, content_type = STATIC[self.path]
        body = (ROOT / "web" / filename).read_bytes()
        if self.path == "/":
            body = body.replace(b"__SESSION_TOKEN__", SESSION.encode("ascii"))
        self.respond(200, body, content_type, download=filename if content_type == "application/json" else None)

    def valid_token(self):
        token = self.headers.get("X-Session-Token", "")
        return secrets.compare_digest(token.encode("utf-8"), SESSION.encode("ascii"))

    def get_history(self):
        if not self.valid_token():
            self.send_json(403, error="Обновите страницу и повторите действие.")
            return
        try:
            if self.path == "/api/history":
                self.send_json(200, reports=list_reports(self.server.history_dir))
                return
            parts = self.path.removeprefix("/api/history/").split("/")
            if len(parts) != 1 and not (len(parts) == 2 and parts[1] == "download"):
                raise FileNotFoundError
            path = report_path(self.server.history_dir, parts[0])
            self.respond(200, path.read_bytes(), "application/json", download=path.name if len(parts) == 2 else None)
        except FileNotFoundError:
            self.send_json(404, error="Отчёт не найден.")
        except OSError:
            self.send_json(500, error="Не удалось прочитать локальную историю.")

    def do_POST(self):
        if (
            self.headers.get("Host") != self.server.local_host
            or self.headers.get("Origin") != self.server.origin
            or not self.valid_token()
        ):
            self.send_json(403, error="Обновите страницу и повторите действие.")
            return
        if self.path in DEMOS:
            folder, name = DEMOS[self.path]
            demo = ROOT / folder
            sources = {
                file.relative_to(demo).as_posix(): file.read_bytes() for file in sorted(demo.rglob("*"))
                if file.is_file() and file.suffix in {".c", ".h"}
            }
            texts = {file.relative_to(demo).as_posix(): file.read_bytes()
                     for file in sorted(demo.rglob("*.txt")) if file.is_file()}
            self.load_project(sources, {"name": name, "demo": demo.name, "version": 1}, texts)
            return
        if self.path in {"/api/analyze", "/api/program-suite"} or self.path in CHECKS:
            self.process_project()
            return
        if self.path != "/api/import":
            self.send_json(404, error="Действие не найдено.")
            return
        if self.headers.get_content_type() != "application/zip":
            self.send_json(415, error="Выберите ZIP-архив.")
            return

        try:
            data = self.read_body(MAX_ZIP)
            sources, texts = import_zip(data, keep_sources=True, keep_texts=True)
        except RequestError as error:
            self.send_json(error.status, error=str(error))
        except ImportErrorMessage as error:
            self.send_json(400, error=str(error))
        else:
            name = unquote(self.headers.get("X-Project-Name", "")[:4096]).replace("\\", "/").split("/")[-1]
            name = "".join(char for char in name if char.isprintable()).strip()[:255] or "Импортированный ZIP"
            self.load_project(sources, {"name": name, "zip_sha256": sha256(data).hexdigest()}, texts)

    def read_body(self, limit):
        length = self.headers.get("Content-Length", "")
        if self.headers.get("Transfer-Encoding") or not length.isascii() or not length.isdecimal():
            raise RequestError(400, "Не удалось определить размер запроса.")
        length = length.lstrip("0") or "0"
        if len(length) > len(str(limit)) or int(length) > limit:
            message = "Размер ZIP превышает 10 МиБ." if limit == MAX_ZIP else "Размер запроса превышает лимит."
            raise RequestError(413, message)
        try:
            data = self.rfile.read(int(length))
        except TimeoutError as error:
            raise RequestError(408, "Истекло время ожидания запроса.") from error
        if len(data) != int(length):
            raise RequestError(400, "Передача данных прервалась.")
        return data

    def load_project(self, sources, identity, texts):
        project_id = secrets.token_urlsafe(16)
        self.server.project = {"id": project_id, "sources": sources, "texts": texts,
                               "analysis": None, "identity": identity}
        self.send_json(200, files=list(sources), texts=sorted(texts, key=str.casefold), project=project_id)

    def process_project(self):
        if self.headers.get_content_type() != "application/json":
            self.send_json(415, error="Ожидался запрос JSON.")
            return
        try:
            limit = MAX_PROGRAM_JSON if self.path in {"/api/program-check", "/api/program-suite"} else 64 * 1024
            payload = json.loads(self.read_body(limit))
        except RequestError as error:
            self.send_json(error.status, error=str(error))
            return
        except (ValueError, RecursionError):
            self.send_json(400, error="Некорректный запрос JSON.")
            return
        if not isinstance(payload, dict) or payload.get("trusted") is not True:
            self.send_json(403, error="Подтвердите, что доверяете исходному коду проекта.")
            return
        project = self.server.project
        if project is None or payload.get("project") != project["id"]:
            self.send_json(409, error="Проект сменился. Загрузите его заново.")
            return
        try:
            if self.path == "/api/analyze":
                project["analysis"] = None
                analysis = analyze(project["sources"])
                analysis["vectors"] = vector_profiles(analysis)
                project["analysis"] = analysis
                self.send_json(200, **project["analysis"])
            elif project["analysis"] is None:
                self.send_json(409, error="Сначала найдите функции проекта.")
            elif self.path == "/api/program-suite":
                tests = prepare_tests(payload.get("tests"), project["texts"])
                self.send_json(200, count=len(tests))
            else:
                self.run_check(project, payload)
        except ValueError as error:
            self.send_json(400, error=str(error))
        except FileNotFoundError:
            self.send_json(500, error="Не удалось запустить GCC или тестовую программу. Проверьте, что gcc доступен в PATH.")
        except OSError as error:
            self.send_json(500, error=f"Ошибка работы с файлами проекта или запуска процесса. {error}")

    def run_check(self, project, payload):
        started = start_time()
        kind, check = CHECKS[self.path]
        options = {"texts": project["texts"]} if kind == "program" else {}
        result = check(project["sources"], project["analysis"], payload, **options)
        report = make_report(project, kind, payload, result, started)
        response = dict(result, counts=report["counts"], cases=report["cases"])
        try:
            save_report(self.server.history_dir, report)
        except OSError:
            self.send_json(200, **response, history_error="Результат получен, но записать отчёт в историю не удалось.")
            return
        self.send_json(200, **response, report_id=report["id"])


class RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class LocalServer(HTTPServer):
    allow_reuse_address = False
    project = None
    history_dir = HISTORY_DIR

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()
        self.local_host = f"{LOOPBACK}:{self.server_port}"
        self.origin = f"http://{self.local_host}"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, metavar="PORT", default=8000)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Порт должен быть в диапазоне от 0 до 65535.")
    try:
        server = LocalServer((LOOPBACK, args.port), Handler)
    except OSError as error:
        parser.exit(1, f"Не удалось открыть локальный порт {args.port}. Выберите другой порт через --port. ({error})\n")
    with server:
        print(f"C-Test Helper: {server.origin}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
