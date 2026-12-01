"""Preview the homepage without Ruby: python scripts/preview.py --port 4001.

Renders the current homepage, sidebar and navigation with local styles/assets.
This is a focused preview, not a replacement for a complete Jekyll build.
Source files are reread on every request; refresh after editing.
"""
import argparse
import html
import re
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

try:
    import markdown
    import sass
    import yaml
    from liquid import DictLoader, Environment
except ImportError as error:
    raise SystemExit(
        'Install preview dependencies: python -m pip install -r scripts/requirements-preview.txt'
    ) from error

ROOT = Path(__file__).resolve().parents[1]


def without_front_matter(source):
    if source.startswith('---\n'):
        return source.split('---', 2)[2]
    return source


def render_page():
    config = yaml.safe_load((ROOT / '_config.yml').read_text())
    config['data'] = {'navigation': yaml.safe_load((ROOT / '_data/navigation.yml').read_text())}
    source = (ROOT / '_pages/about.md').read_text()
    page = yaml.safe_load(source.split('---', 2)[1])
    content = without_front_matter(source)
    # The homepage's Liquid preamble only prepares unused Scholar statistics URLs.
    content = re.sub(r'{%.*?%}', '', content, flags=re.S)
    # Kramdown renders markdown="1" even inside an outer HTML block.
    # Render these inner sections first to preserve the existing paper cards.
    content = re.sub(
        r'(<div\b[^>]*\bmarkdown="1"[^>]*>)(.*?)(</div>)',
        lambda match: match[1].replace(' markdown="1"', '')
        + '\n' + markdown.markdown(match[2]) + '\n' + match[3],
        content, flags=re.S,
    )
    content = markdown.markdown(content).replace('images\\', 'images/')
    templates = {}
    for name in ('masthead.html', 'sidebar.html', 'author-profile.html'):
        templates[name] = (ROOT / '_includes' / name).read_text()
    layout = without_front_matter((ROOT / '_layouts/default.html').read_text())
    layout = layout.replace('class="no-js"', 'class="js"')
    title = html.escape(str(config['title']))
    head = (
        '<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{title} — Local preview</title>'
        '<link rel="stylesheet" href="/assets/css/main.css">'
    )
    layout = layout.replace('{% include head.html %}', head)
    for name in ('head/custom.html', 'browser-upgrade.html'):
        layout = layout.replace('{% include ' + name + ' %}', '')
    layout = layout.replace('{% include scripts.html %}', '<script src="/assets/js/main.min.js"></script>')
    templates['default.html'] = layout
    templates = {
        name: re.sub(r'{%\s*include\s+([\w/.-]+)\s*%}', r'{% include "\1" %}', value)
        for name, value in templates.items()
    }
    environment = Environment(loader=DictLoader(templates))
    environment.add_filter('markdownify', markdown.markdown)
    environment.add_filter('strip_html', lambda value: re.sub(r'<[^>]*>', '', str(value)))
    environment.add_filter('strip_newlines', lambda value: str(value).replace('\n', ''))
    environment.add_filter('escape_once', lambda value: html.escape(html.unescape(str(value))))
    return environment.get_template('default.html').render(
        site=config, page=page, layout={}, content=content, domain='',
    ).encode('utf-8')


def render_css():
    source = without_front_matter((ROOT / 'assets/css/main.scss').read_text())
    return sass.compile(string=source, include_paths=[str(ROOT / '_sass')]).encode('utf-8')


class PreviewHandler(SimpleHTTPRequestHandler):
    def send_head(self):
        path = urlsplit(self.path).path
        if path in ('/', '/index.html', '/about/', '/about.html', '/assets/css/main.css'):
            try:
                css = path.endswith('.css')
                body = render_css() if css else render_page()
            except Exception as error:
                self.send_error(500, str(error))
                return None
            self.send_response(200)
            self.send_header('Content-Type', ('text/css' if css else 'text/html') + '; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            from io import BytesIO
            return BytesIO(body)
        # Only public assets are served; repository/config files stay private.
        target = Path(self.translate_path(self.path)).resolve()
        if any(target.is_relative_to(ROOT / folder) for folder in ('assets', 'images', 'files')):
            return super().send_head()
        self.send_error(404)
        return None


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=4001)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), partial(PreviewHandler, directory=str(ROOT)))
    print(f'Preview: http://127.0.0.1:{args.port}', flush=True)
    print('Forward this port in VS Code for remote access. Refresh after edits. Ctrl+C to stop.', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
