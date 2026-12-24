"""Recoge solo archivo, nombre y estado de cada caso. Los logs y propiedades quedan en el runner."""
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree

FRONTEND = 'services/webapp/src/main/resources/frontend'
PYTHON = {'scraper': 'api/scraper', 'semantic': 'services/semantic-service'}
INSTALLER = 'scripts/linux-installer/tests'


def write_report(directory, suite, cases):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f'{suite}.json').write_text(json.dumps(cases, ensure_ascii=False), encoding='utf-8')


def junit_cases(job, reports):
    """Traduce las convenciones de Surefire, pytest, Vitest y Bats a rutas del repositorio."""
    files = defaultdict(list)
    variants = Counter()
    for report in sorted(reports):
        root = ElementTree.parse(report).getroot()
        for case in root.iter('testcase'):
            classname = case.get('classname', '')
            name = case.attrib['name']
            if job == 'java':
                # ArchUnit solo indica el nombre corto en classname.
                package = report.stem.removeprefix('TEST-').split('$')[0].replace('.', '/')
                path = (report.parents[2] / 'src/test/java' / f'{package}.java').as_posix()
            elif job in PYTHON:
                module = classname.removeprefix('tests.').split('.')
                end = next((i for i, part in enumerate(module) if part.startswith('test_')), 0)
                path = f'{PYTHON[job]}/tests/' + '/'.join(module[:end + 1]) + '.py'
                # Los parámetros pueden contener URLs y credenciales de las fixtures.
                if '[' in name:
                    name = name.split('[')[0]
                    variants[classname, name] += 1
                    name = f'{name} [{variants[classname, name]}]'
            elif job == 'frontend':
                path = f'{FRONTEND}/{classname}'
            elif job == 'linux-installer':
                path = f'{INSTALLER}/{classname}'
            else:
                raise ValueError(f'Suite desconocida: {job}')
            state = ('failed' if case.find('failure') is not None or case.find('error') is not None
                     else 'skipped' if case.find('skipped') is not None else 'passed')
            files[path].append([name, state])
    return files


class RecordingResult(unittest.TextTestResult):
    """Cuenta cada método una vez, aunque tenga varios subtests."""

    def startTest(self, test):
        super().startTest(test)
        self.cases[test] = 'passed'

    def startTestRun(self):
        self.cases = {}

    def stopTestRun(self):
        for test, _ in self.skipped + self.expectedFailures:
            if test in self.cases:
                self.cases[test] = 'skipped'
        for test, _ in self.failures + self.errors:
            self.cases[getattr(test, 'test_case', test)] = 'failed'
        for test in self.unexpectedSuccesses:
            self.cases[test] = 'failed'


def run_unittest(source, directory):
    tests = unittest.defaultTestLoader.discover(source)
    result = unittest.TextTestRunner(verbosity=2, resultclass=RecordingResult).run(tests)
    files = defaultdict(list)
    for test, state in result.cases.items():
        module, _, name = test.id().partition('.')
        files[f'{source}/{module}.py'].append([name, state])
    write_report(directory, Path(source).parent.name, files)
    return 0 if result.wasSuccessful() else 1


def main():
    directory = Path(os.environ.get('TEST_REPORT_DIR', Path(os.environ.get('RUNNER_TEMP', '.')) / 'test-reports'))
    if len(sys.argv) > 1:
        return run_unittest(sys.argv[1], directory)
    job = os.environ['GITHUB_JOB']
    if job == 'java':
        reports = list(Path().glob('*/*/target/surefire-reports/TEST-*.xml'))
    else:
        reports = [directory / 'junit.xml']
    if reports and reports[0].is_file():
        write_report(directory, 'bats' if job == 'linux-installer' else job, junit_cases(job, reports))


if __name__ == '__main__':
    sys.exit(main())
