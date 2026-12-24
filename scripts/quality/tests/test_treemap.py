"""Prueba los informes que alimentan el README y su publicación por rama."""
from contextlib import redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

import yaml

from scripts.quality import collect_results, treemap

ROOT = Path(__file__).resolve().parents[3]
SCRAPER = 'api/scraper/tests/test_catalog_fetcher.py'
WEB = collect_results.FRONTEND + '/src/App.test.tsx'


class TestTreemap(unittest.TestCase):
    def test_junit_preserves_cases_without_publishing_logs_or_parameter_values(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / 'junit.xml'
            report.write_text("""
                <testsuites><testsuite>
                  <testcase classname="tests.test_catalog_fetcher" name="test_fetch[private]"/>
                  <testcase classname="tests.test_catalog_fetcher" name="test_fetch[secret]">
                    <failure>trace</failure>
                  </testcase>
                  <testcase classname="tests.test_catalog_fetcher" name="test_db"><skipped/></testcase>
                  <testcase classname="tests.test_catalog_fetcher" name="test_api"><error/></testcase>
                </testsuite></testsuites>""", encoding='utf-8')
            cases = collect_results.junit_cases('scraper', [report])
        self.assertEqual({SCRAPER: [['test_fetch [1]', 'passed'], ['test_fetch [2]', 'failed'],
                                    ['test_db', 'skipped'], ['test_api', 'failed']]}, cases)

    def test_unittest_keeps_failures_and_counts_subtests_once(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stderr(StringIO()):
            target = Path(directory)
            source = target / 'sample' / 'tests'
            source.mkdir(parents=True)
            (source / 'test_example.py').write_text("""
import unittest
class Example(unittest.TestCase):
    def test_error(self):
        for number in range(2):
            with self.subTest(number=number):
                self.fail('expected')
    def test_skip(self):
        self.skipTest('expected')
""", encoding='utf-8')
            self.assertEqual(1, collect_results.run_unittest(str(source), target))
            result = json.loads((target / 'sample.json').read_text(encoding='utf-8'))
            self.assertEqual([['Example.test_error', 'failed'], ['Example.test_skip', 'skipped']],
                             next(iter(result.values())))

    def test_partial_runs_keep_only_tracked_files_and_never_mix_branches(self):
        history = {}
        initial = {SCRAPER: [['test_fetch', 'passed']], WEB: [['a < b & c', 'failed']]}
        treemap.update(history, 'main', [1, 1], 'original', [initial], set(initial))
        treemap.update(history, 'development', [2, 1], 'dev', [{WEB: [['dev', 'passed']]}], set(initial))
        treemap.update(history, 'main', [4, 1], 'new', [{SCRAPER: [['new', 'skipped']]}], set(initial))
        treemap.update(history, 'main', [3, 1], 'late', [{SCRAPER: [['late', 'passed']]}], set(initial))
        svg = ElementTree.fromstring(treemap.draw(history['main']))
        self.assertEqual(2, len(svg.findall('.//{*}rect/{*}title')))
        self.assertIn('new · Omitida', ''.join(svg.itertext()))
        self.assertIn('a < b & c · Fallida (resultado anterior)', ''.join(svg.itertext()))
        self.assertNotIn('dev', ''.join(svg.itertext()))
        treemap.update(history, 'main', [4, 2], 'retry', [], {WEB})
        treemap.update(history, 'main', [3, 2], 'late retry', [initial], set(initial))
        self.assertEqual({WEB}, set(history['main']['files']))

    def test_latest_branch_is_public_and_pr_preview_cannot_change_its_history(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'treemap'
            output.mkdir()
            state = output / 'results.json'
            svg = output / 'tests-treemap.svg'
            env = dict(RUNNER_TEMP=directory, GITHUB_JOB='treemap-publish', GITHUB_SHA='12345678',
                       GITHUB_RUN_ATTEMPT='1', GITHUB_BASE_REF='', VALIDATED_RUN='')
            with patch.dict(os.environ, env), \
                    patch.object(treemap.subprocess, 'check_output', return_value=SCRAPER.encode() + b'\0'):
                for branch, number in [('development', '5'), ('main', '4')]:
                    os.environ.update(GITHUB_REF_NAME=branch, GITHUB_RUN_NUMBER=number)
                    collect_results.write_report(Path(directory) / 'treemap-input', 'scraper',
                                                 {SCRAPER: [[branch, 'passed']]})
                    treemap.main()
                self.assertIn('development · Correcta', svg.read_text(encoding='utf-8'))
                before = state.read_bytes()
                os.environ.update(GITHUB_JOB='treemap-preview', GITHUB_REF_NAME='2/merge', GITHUB_BASE_REF='main')
                collect_results.write_report(Path(directory) / 'treemap-input', 'scraper', {})
                treemap.main()
                self.assertIn('main · Correcta (resultado anterior)', svg.read_text(encoding='utf-8'))
                self.assertEqual(before, state.read_bytes())

    def test_script_directories_and_new_python_files_get_their_own_areas(self):
        for folder, expected in [('quality', 'Calidad'), ('deployment', 'Despliegue'),
                                 ('linux-installer', 'Instalador')]:
            self.assertEqual(('scripts', expected), treemap.classify(f'scripts/{folder}/tests/test_a.py'))
        self.assertEqual(('scraper', 'Otros'), treemap.classify('api/scraper/tests/test_future.py'))

    def test_only_pushes_and_dispatches_to_code_branches_can_publish(self):
        jobs = yaml.safe_load((ROOT / '.github/workflows/quality.yml').read_text(encoding='utf-8'))['jobs']
        preview, publish = jobs['treemap-preview'], jobs['treemap-publish']
        self.assertEqual('read', preview['permissions']['contents'])
        self.assertEqual('write', publish['permissions']['contents'])
        self.assertIn("github.event_name == 'push'", publish['if'])
        self.assertIn("github.event_name == 'workflow_dispatch'", publish['if'])
        self.assertNotIn('pull_request', publish['if'])
        for branch in ('main', 'development'):
            self.assertIn(f"github.ref == 'refs/heads/{branch}'", publish['if'])
        self.assertIn('!cancelled()', publish['if'])
        self.assertEqual(preview['needs'], publish['needs'])
        for job in set(publish['needs']) - {'changes'}:
            uploads = [s for s in jobs[job]['steps'] if 'upload-artifact' in s.get('uses', '')]
            self.assertEqual(1, len(uploads), job)
            self.assertIn('!cancelled()', uploads[0]['if'])
        pushes = [s for s in publish['steps'] if 'git push' in s.get('run', '')]
        self.assertEqual(["github.job == 'treemap-publish'"], [s['if'] for s in pushes])
        self.assertIn('HEAD:refs/heads/test-results', pushes[0]['run'])
