import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock

from flask import Flask, render_template, send_file
from pdf2image import convert_from_path
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer
from werkzeug.serving import is_running_from_reloader

app = Flask(__name__)

ROOT = Path(app.root_path)
TEX_PATH = ROOT / 'cvSebastianGonzalezFullStack.tex'
PDF_PATH = TEX_PATH.with_suffix('.pdf')
IMG_FOLDER = ROOT / 'static' / 'images'

render_lock = Lock()
rendered_version = None
rendered_pages = ()


def compile_latex():
    with TemporaryDirectory(dir=ROOT) as build_dir:
        subprocess.run(
            ['pdflatex', '-halt-on-error', '-interaction=nonstopmode',
             '-output-directory', build_dir, TEX_PATH.name],
            cwd=ROOT,
            check=True,
        )
        (Path(build_dir) / PDF_PATH.name).replace(PDF_PATH)


def pdf_pages():
    global rendered_version, rendered_pages
    with render_lock:
        stat = PDF_PATH.stat()
        version = f'{stat.st_mtime_ns}-{stat.st_size}'
        if version != rendered_version:
            images = convert_from_path(PDF_PATH)
            IMG_FOLDER.mkdir(parents=True, exist_ok=True)
            pages = []
            with TemporaryDirectory(dir=IMG_FOLDER) as staging:
                for index, image in enumerate(images):
                    name = f'page_{index}.png'
                    image.save(Path(staging) / name, 'png')
                    pages.append(name)
                for name in pages:
                    (Path(staging) / name).replace(IMG_FOLDER / name)
            rendered_version = version
            rendered_pages = tuple(pages)
        return rendered_pages, rendered_version


class MyHandler(FileSystemEventHandler):
    def compile_if_needed(self):
        if PDF_PATH.exists() and PDF_PATH.stat().st_mtime_ns >= TEX_PATH.stat().st_mtime_ns:
            return
        try:
            compile_latex()
        except subprocess.CalledProcessError:
            app.logger.error('Falha ao compilar %s', TEX_PATH.name)

    def on_any_event(self, event):
        if event.is_directory or event.event_type not in ('modified', 'created', 'moved'):
            return
        path = event.dest_path if event.event_type == 'moved' else event.src_path
        if Path(path).resolve() == TEX_PATH:
            self.compile_if_needed()


@app.route('/')
def serve_html():
    images, version = pdf_pages()
    return render_template('index.html', images=images, version=version)


@app.route('/pdf')
def serve_pdf():
    return send_file(PDF_PATH, mimetype='application/pdf')


if __name__ == '__main__':
    port = int(os.environ.get('PORT', '5000'))
    observer = None
    if is_running_from_reloader():
        handler = MyHandler()
        handler.compile_if_needed()
        observer = Observer()
        observer.schedule(handler, path=str(ROOT), recursive=False)
        observer.start()

    try:
        app.run(host='0.0.0.0', port=port, debug=True)
    finally:
        if observer is not None:
            observer.stop()
            observer.join()
