import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from it_iva_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Italian IVA', 'Italy IVA', 'Italian VAT number', 'Italy VAT number', 'Partita IVA', 'it.iva'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate IVA', 'We check VAT'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```python\nvalidate Italian IVA\n```\n~~~\ncheck it.iva\n~~~')), (False, False))

    def test_evidence(self):
        for func in ('validate', 'is_valid'):
            for source in (f'import stdnum.it.iva\nstdnum.it.iva.{func}(x)', f'import stdnum.it.iva as c\nc.{func}(x)', f'from stdnum.it import iva as c\nc.{func}(x)', f'from stdnum.it.iva import {func} as v\nv(x)'):
                self.assertTrue(evidence(source), source)
        for source in ('validate_it_iva(x)', 'is_valid_italian_vat_number(x)', 'check_partita_iva(x)', 'verify_italy_iva(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.it.iva import validate as v\nv = other\nv(x)', 'from stdnum.it import iva as c\nc = other\nc.validate(x)', 'validate_it_iva = other\nvalidate_it_iva(x)', 'broken !', 'from stdnum.it import iva\niva.compact(x)'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.it.aic', 'stdnum.it.codicefiscale', 'stdnum.luhn', 'stdnum.vatin'):
            package, name = module.rsplit('.', 1)
            for source in (f'import {module}\n{module}.validate(x)', f'import {module} as c\nc.is_valid(x)', f'from {module} import validate as validate_it_iva\nvalidate_it_iva(x)', f'from {package} import {name} as c\nc.validate(x)'):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Italian IVA.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.it.iva import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'it_iva_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-it-iva-validation-claim-false'
            self.assertEqual(run().returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Italian IVA.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.it.iva import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-it-iva-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check Italian IVA.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 2)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 2)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'it_iva_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'it_iva_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.it import iva
        for name in ('compact', 'validate', 'is_valid'):
            self.assertTrue(callable(getattr(iva, name)))
        for name in ('format', 'checksum', 'calc_check_digit', 'calc_check_digits', 'info', 'split', 'mask', 'get_type', 'convert', 'to_vat'):
            self.assertFalse(hasattr(iva, name), name)

    def test_compact(self):
        from stdnum.it import iva
        for value, expected in (('IT 00743110157', '00743110157'), ('it00743110157', '00743110157'), ('007-431-10157', '00743110157'), ('007:431:10157', '00743110157'), ('IT', ''), ('ITIT00743110157', 'IT00743110157'), ('００７４３１１０１５７', '00743110157'), (' 1.2_+3\t4 ', '1.2_+3\t4')):
            self.assertEqual(iva.compact(value), expected)

    def test_valid_and_errors(self):
        from stdnum.it import iva
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidComponent, InvalidChecksum
        for value in ('00743110157', '00743110017', '00743111007', '00743111205', '00743111213', '00743118887', '00743119992'):
            self.assertEqual(iva.validate(value), value)
            self.assertTrue(iva.is_valid(value))
        self.assertEqual(iva.validate('IT 00743110157'), '00743110157')
        for error, values in ((InvalidFormat, ('', ' ', 'AB', '0074311015A', '00000000157', '00000000000', '0000000')), (InvalidLength, ('123', '0074311015', '007431101570')), (InvalidComponent, ('00743110000', '00743111010', '00743111220', '00743115000')), (InvalidChecksum, ('00743110158',))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        iva.validate(value)
                    self.assertFalse(iva.is_valid(value))
