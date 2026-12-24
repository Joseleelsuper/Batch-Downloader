"""Genera el SVG del README a partir de los casos comunicados por Quality gate."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from html import escape
import json
import math
import os
from pathlib import Path
import subprocess

from scripts.quality.collect_results import FRONTEND

COMPONENTS = {
    'scraper': 'Scraper', 'core-api': 'Core API', 'webapp': 'Webapp',
    'download-worker': 'Download Worker', 'scripts': 'Scripts',
    'semantic-service': 'Búsqueda semántica', 'notification-service': 'Notificaciones',
    'translation-service': 'Traducción', 'java-contracts': 'Contratos Java',
}
# Las pruebas Python están en directorios planos. Se agrupan por la función que comprueban.
PYTHON_AREAS = {
    'scraper': {
        'Catálogo': 'app_mapper catalog_fetcher catalog_fetcher_session catalog_projection '
                    'catalog_projection_mysql catalog_repository catalog_stats_schema winstall_client',
        'API interna': 'internal_routes internal_auth_dependency health',
        'Operaciones': 'worker worker_recovery queue_items heartbeat_repository config pipeline_repository '
                       'runs_repository retention_repository runtime_memory_migration mysql_shared_refactor',
        'Resolución': 'candidates github_asset_urls github_resolver icon_resolver resolver_github_flow '
                      'strategies website_discovery',
        'Inspección': 'inspection_http_errors inspection_lifecycle linux_install manual_installer',
        'Validación': 'validator artifacts',
        'Contenido': 'description_enricher description_regeneration',
        'Red': 'browser_proxy playwright_fallback public_transport safe_http_wrappers',
    },
    'semantic-service': {
        'API': 'health http_context http_policies schemas search config',
        'Modelos': 'model_library model_validation embeddings',
        'Índice': 'indexer bundle_indexer store_postgres',
    },
}
DIRECTORIES = {
    'core-api': {'downloads': 'Descargas', 'admin': 'Admin', 'catalog': 'Catálogo',
                 'identity': 'Identidad', 'softwarerequest': 'Solicitudes', 'bundle': 'Bundles'},
    'download-worker': {'application': 'Aplicación', 'infrastructure': 'Infraestructura'},
    'webapp': {'components': 'Componentes', 'pages': 'Páginas', 'downloads': 'Descargas',
               'api': 'API', 'hooks': 'Hooks'},
    'scripts': {'tests': 'Entorno', 'linux-installer': 'Instalador',
                'quality': 'Calidad', 'deployment': 'Despliegue'},
}
ROWS = {
    'scraper': [('Catálogo', 'API interna'), ('Operaciones', 'Resolución', 'Inspección'),
                ('Validación', 'Contenido', 'Red')],
    'core-api': [('Descargas', 'Admin'), ('Catálogo', 'Identidad', 'Otros'), ('Solicitudes', 'Bundles')],
    'webapp': [('Componentes', 'Páginas'), ('Aplicación', 'Descargas'), ('API', 'Hooks')],
    'download-worker': [('Infraestructura',), ('Aplicación', 'Otros')],
    'scripts': [('Entorno', 'Instalador'), ('Calidad', 'Despliegue')],
    'semantic-service': [('API', 'Modelos', 'Índice')],
}
INK, TEAL, RED, GOLD = '#102f41', '#00756f', '#d92b48', '#ffb328'
GREENS = ['#20a88f', '#54bfa8', '#219d90', '#6acbb0', '#38b5a9']
STATES = {'passed': 'Correcta', 'failed': 'Fallida', 'skipped': 'Omitida'}


def classify(path):
    parts = path.split('/')
    if parts[0] == 'scripts':
        return 'scripts', DIRECTORIES['scripts'].get(parts[1], 'Otros')
    module = parts[1]
    if module in PYTHON_AREAS:
        stem = Path(path).stem.removeprefix('test_')
        for area, files in PYTHON_AREAS[module].items():
            if stem in files.split():
                return module, area
    if module == 'webapp':
        folder = path.removeprefix(FRONTEND + '/').removeprefix('src/').split('/')[0]
        return module, DIRECTORIES[module].get(folder, 'Aplicación')
    if module in DIRECTORIES:
        return module, next((label for folder, label in DIRECTORIES[module].items()
                             if folder in parts[1:-1]), 'Otros')
    return module, 'Otros' if module in ROWS else ''


def count(node):
    return sum(map(count, node.values())) if isinstance(node, dict) else len(node)


def split(box, weights, across, gap=0, reserve=0):
    """Reparte el espacio proporcionalmente, descontando márgenes y cabeceras."""
    x, y, w, h = box
    span = w if across else h
    unit = (span + gap - (reserve + gap) * len(weights)) / sum(weights)
    for weight in weights:
        size = reserve + weight * unit
        yield (x, y, size, h) if across else (x, y, w, size)
        if across:
            x += size + gap
        else:
            y += size + gap


def file_boxes(files, box):
    """Divide el eje más largo cerca de la mediana ponderada por número de casos."""
    if len(files) == 1:
        yield files[0], box
        return
    total = sum(len(cases) for _, cases in files)
    left = 0
    for i, (_, cases) in enumerate(files[:-1], 1):
        left += len(cases)
        if left * 2 >= total:
            break
    across = box[2] > box[3]
    gap = min(3.4, min(box[2:]) / 10)
    first, second = split(box, [left, total - left], across, gap)
    yield from file_boxes(files[:i], first)
    yield from file_boxes(files[i:], second)


def cells(box, number):
    """Da el mismo peso a cada caso, también en la última fila incompleta."""
    rows = min(number, max(1, round(math.sqrt(number * box[3] / box[2]))))
    lengths = [number // rows + (i < number % rows) for i in range(rows)]
    for row, length in zip(split(box, lengths, False), lengths):
        yield from split(row, [1] * length, True)


def area_boxes(module, groups, box):
    if module not in ROWS:
        yield '', box
        return
    rows = [[key for key in row if key in groups] for row in ROWS[module]]
    rows = [row for row in rows if row]
    extra = groups.keys() - {key for row in rows for key in row}
    if extra:
        rows.append(sorted(extra))
    vertical = module == 'download-worker'
    weights = [sum(count(groups[key]) for key in row) for row in rows]
    for row, block in zip(rows, split(box, weights, vertical, 9, 0 if vertical else 34)):
        sizes = [count(groups[key]) for key in row]
        yield from zip(row, split(block, sizes, not vertical, 9, 34 if vertical else 0))


def module_boxes(modules):
    """Reserva una cabecera por componente y ajusta la superficie al número de pruebas."""
    columns = [[name] for name in ('download-worker', 'scripts')]
    columns += [['semantic-service', 'translation-service'], ['notification-service', 'java-contracts']]
    rows = [[[name] for name in ('scraper', 'core-api', 'webapp')], columns]
    rows = [[[name for name in col if name in modules] for col in row] for row in rows]
    rows = [[col for col in row if col] for row in rows if any(row)]
    totals = [sum(count(modules[name]) for col in row for name in col) for row in rows]
    for row, box in zip(rows, split((23, 112, 1394, 986), totals, False, 18, 140)):
        weights = [sum(count(modules[name]) for name in col) / (box[3] - 71 * len(col) + 18)
                   for col in row]
        for col, block in zip(row, split(box, weights, True, 18)):
            yield from zip(col, split(block, [count(modules[k]) for k in col], False, 18, 53))


def rectangle(box, color, title=''):
    x, y, w, h = box
    tag = f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="{color}"'
    return tag + (f'><title>{escape(title)}</title></rect>' if title else '/>')


def text(x, y, value, size, color=INK, anchor='start', weight=700):
    return (f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" font-weight="{weight}" '
            f'fill="{color}" text-anchor="{anchor}">{escape(str(value))}</text>')


def heading(box, name, total, primary):
    x, y, w, h = box
    margin = 12 if primary else 6
    size = min(26 if primary else 21, int((w - 2 * margin - 6) / (.53 * len(name) + .56 * len(str(total)))))
    if size < 12:
        name, size = '', min(17, int(w / 3))
    yield rectangle(box, INK if primary else '#ddf5ee')
    if name:
        yield text(x + margin, y + h / 2 + size * .35, name, size, 'white' if primary else INK)
    yield text(x + w - margin if name else x + w / 2, y + h / 2 + size * .35, total, size,
               '#abf1de' if primary else TEAL, 'end' if name else 'middle')


def quantity(number, noun, suffix='s'):
    return f"{number:,} {noun}{'' if number == 1 else suffix}".replace(',', '.')


def draw_module(module, groups, box, previous):
    x, y, w, h = box
    title = quantity(count(groups), 'prueba')
    yield f'<g id="{module}"><title>{COMPONENTS[module]} · {title}</title>'
    yield from heading((x, y, w, 45), COMPONENTS[module], count(groups), True)
    for i, (area, block) in enumerate(area_boxes(module, groups, (x, y + 53, w, h - 53))):
        files = groups[area]
        yield f'<g><title>{area or COMPONENTS[module]} · {count(files)}</title>'
        if area:
            ax, ay, aw, ah = block
            yield from heading((ax, ay, aw, 34), area, count(files), False)
            block = ax, ay + 34, aw, ah - 34
        ordered = sorted(files.items(), key=lambda pair: -len(pair[1]))
        for j, ((path, cases), bounds) in enumerate(file_boxes(ordered, block)):
            opacity = ' opacity="0.5"' if path in previous else ''
            yield f'<g{opacity}><title>{escape(path)} · {len(cases)}</title>'
            green = GREENS[(j + 2 * i) % len(GREENS)]
            for (name, state), cell in zip(cases, cells(bounds, len(cases)), strict=True):
                cx, cy, cw, ch = cell
                gap = min(.4, cw / 10, ch / 10)
                color = {'passed': green, 'failed': RED, 'skipped': GOLD}[state]
                title = f'{Path(path).name} · {name} · {STATES[state]}'
                if path in previous:
                    title += ' (resultado anterior)'
                yield rectangle((cx + gap, cy + gap, cw - gap * 2, ch - gap * 2), color, title)
                if state != 'passed':
                    symbol, ink = ('×', 'white') if state == 'failed' else ('−', INK)
                    size = min(cw, ch)
                    yield text(cx + cw / 2, cy + ch / 2 + size * .33, symbol, round(size), ink, 'middle')
            yield '</g>'
        yield '</g>'
    yield '</g>'


def render(files, previous, label):
    modules = defaultdict(lambda: defaultdict(dict))
    totals = Counter()
    for path, cases in sorted(files.items()):
        module, area = classify(path)
        modules[module][area][path] = cases
        totals.update(state for _, state in cases)
    prior = sum(len(files[path]) for path in previous)
    footer = f"{quantity(totals.total() - prior, 'caso')} de esta validación · {quantity(prior, 'anterior', 'es')}"
    yield ('<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="1166" viewBox="0 0 1440 1166" '
           'font-family="Arial, Helvetica, sans-serif" role="img" aria-labelledby="title description" xml:lang="es">')
    yield '<title id="title">Batch Downloader · Mapa de pruebas por componente</title>'
    statuses = {key: quantity(totals[key], word.lower()) for key, word in STATES.items()}
    yield (f'<desc id="description">{escape(label)}. {footer}. {statuses["passed"]}, '
           f'{statuses["failed"]} y {statuses["skipped"]}.</desc>')
    yield rectangle((0, 0, 1440, 1166), 'white')
    yield text(22, 56, quantity(totals.total(), 'prueba'), 43)
    summary = f"{quantity(len(files), 'archivo')}  ·  {quantity(len(modules), 'componente')}"
    yield text(24, 87, summary, 23, INK, weight=400)
    for x, state, color, icon in [(600, 'passed', TEAL, '✓'), (905, 'failed', RED, '×'), (1150, 'skipped', GOLD, '−')]:
        yield rectangle((x, 40, 32, 32), color)
        yield text(x + 16, 66, icon, 28, INK if state == 'skipped' else 'white', 'middle')
        yield text(x + 45, 65, statuses[state], 26)
    for module, box in module_boxes(modules):
        yield from draw_module(module, modules[module], box, previous)
    if not files:
        yield text(720, 580, 'Aún no hay resultados para esta rama', 34, INK, 'middle')
    yield text(24, 1140, footer, 21, INK, weight=400)
    yield text(1416, 1140, label, 21, INK, 'end', 400)
    yield '</svg>'


def update(history, branch, version, label, reports, tracked):
    """Conserva las suites filtradas y evita que una ejecución lenta sustituya otra posterior."""
    snapshot = history.setdefault(branch, {'version': [], 'files': {}})
    if version >= snapshot['version']:
        snapshot.update(version=version, label=label)
        # Una ejecución antigua puede completar un archivo pendiente, nunca recuperar uno eliminado.
        snapshot['files'] = {p: snapshot['files'].get(p) for p in tracked}
    for report in reports:
        for path, cases in report.items():
            old = snapshot['files'].get(path)
            if path in snapshot['files'] and cases and (not old or old['version'] <= version):
                snapshot['files'][path] = {'version': version, 'cases': cases}


def draw(snapshot):
    files = {path: row['cases'] for path, row in snapshot['files'].items() if row}
    previous = {path for path in files if snapshot['files'][path]['version'] != snapshot['version']}
    return '\n'.join(render(files, previous, snapshot['label'])) + '\n'


def main():
    temp = Path(os.environ['RUNNER_TEMP'])
    output = temp / 'treemap'
    state = output / 'results.json'
    history = json.loads(state.read_text(encoding='utf-8')) if state.exists() else {}
    version = [int(os.environ['GITHUB_RUN_NUMBER']), int(os.environ['GITHUB_RUN_ATTEMPT'])]
    branch = os.environ.get('GITHUB_BASE_REF') or os.environ['GITHUB_REF_NAME']
    source = f'PR {os.environ["GITHUB_REF_NAME"].split("/")[0]}' if os.environ.get('GITHUB_BASE_REF') else branch
    if os.environ.get('VALIDATED_RUN'):
        source += ' (PR validada)'
    date = datetime.now(timezone.utc).strftime('%d/%m/%Y')
    label = f'Actions #{version[0]} · {source} · {os.environ["GITHUB_SHA"][:8]} · {date}'
    reports = [json.loads(p.read_text(encoding='utf-8')) for p in (temp / 'treemap-input').glob('*.json')]
    paths = subprocess.check_output(['git', 'ls-files', '-z', '--', '*/src/test/java/*.java',
                                     '*/tests/test_*.py', '*/tests/*.bats',
                                     f'{FRONTEND}/*.test.*', f'{FRONTEND}/*.spec.*'])
    tracked = paths.decode().split('\0')[:-1]
    publish = os.environ['GITHUB_JOB'] == 'treemap-publish'
    if not publish and branch in history:
        # La vista previa se compara con su base incluso si la PR es una reejecución anterior.
        history[branch]['version'] = []
        for row in history[branch]['files'].values():
            if row:
                row['version'] = []
    update(history, branch, version, label, reports, tracked)
    if publish:
        snapshot = max(history.values(), key=lambda item: item['version'])
        state.write_text(json.dumps(history, ensure_ascii=False, sort_keys=True) + '\n', encoding='utf-8')
    else:
        snapshot = history[branch]
    (output / 'tests-treemap.svg').write_text(draw(snapshot), encoding='utf-8')


if __name__ == '__main__':
    main()
