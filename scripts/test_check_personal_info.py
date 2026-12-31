"""python3 -m unittest discover -s scripts

Everything here is invented. The parts are joined so that this file passes its own check."""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_personal_info as check  # noqa: E402

PHONE = '604' + '-987-' + '6543'
EMAIL = 'pat.doe' + '@' + 'some-builder.ca'
NAME = 'Pat ' + 'Tester'


def kinds(text, known=()):
    return [k for _, k, _ in check.findings(text, set(known))]


class Findings(unittest.TestCase):
    def test_found(self):
        for text, kind in {
            f'call {PHONE}': 'a phone number', 'call (604)' + ' 987-6543': 'a phone number', 'call +1 ' + PHONE: 'a phone number', PHONE.replace('-', '.'): 'a phone number',
            'call ' + PHONE.translate({ord(c): ord(c) + 0xFEE0 for c in '0123456789'}): 'a phone number',
            f'write to {EMAIL}': 'an email address', f'"owner":"{EMAIL}"': 'an email address', f'mailto:{EMAIL}?x': 'an email address',
            f'Applicant: {NAME}': 'what looks like a name', f'"manager": "{NAME}"': 'what looks like a name', f'Hill Construction ({NAME})': 'what looks like a name',
        }.items():
            with self.subTest(kind):
                self.assertEqual(kinds(text), [kind])

    def test_in_the_tracker(self):
        self.assertEqual(sorted(kinds('{"id":"x","description":"Seen.\\nApplicant: ' + NAME + '\\n' + PHONE + '","owner":"' + EMAIL + '"}')), ['a phone number', 'an email address', 'what looks like a name'])

    def test_json_escapes(self):
        self.assertEqual(kinds('GroupScout \\u003calerts@groupscout.ai\\u003e'), [])
        self.assertEqual(kinds('\\u003c' + EMAIL + '\\u003e'), ['an email address'])

    def test_fine(self):
        for text in ('604-555-0142', '(604) 555-0142', 'jane@example.com', 'x@mail.example.org', 'x@example.local', '1+x@users.noreply.github.com', 'Applicant: Jane Doe',
                     'Contractor: Hill Construction Ltd', 'Manager: Project Manager', 'Owner: Example Builders', '91457106-0561-43b9-a6ab-2eadcd19c4f5', '26 900020 000 00 BB 2026/10/05 $2,000,000.00',
                     'sha256:3041234567890', '2026-12-31 1798735522', 'actions/checkout@v7.0.1', 'logo@2x.png', '192.168.100.2000', 'contact: unknown'):
            with self.subTest(text):
                self.assertEqual(kinds(text), [])

    def test_allow_list_holds_no_values(self):
        entry = check.digest(PHONE)
        self.assertNotIn('987', entry)
        self.assertEqual(kinds(PHONE, [entry]), [])
        self.assertEqual(kinds('(604)' + ' 987 6543', [entry]), [])  # however it is written
        self.assertEqual(len(kinds(EMAIL, [entry])), 1)

    def test_known_limits(self):
        """What it can't see. If one of these is found one day, tell the documentation."""
        for text in (f'I spoke with {NAME} about the project', '6049876543', 'pat.doe at some-builder dot ca', '1234 Example Street, unit 5'):
            with self.subTest(text):
                self.assertEqual(kinds(text), [])


class Files(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(t.name)
        subprocess.run(['git', 'init', '-q'], check=True)

    def write(self, name, data):
        with open(name, 'wb') as f:
            f.write(data if isinstance(data, bytes) else data.encode())
        subprocess.run(['git', 'add', name], check=True)

    def run_check(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = check.main(list(args))
        for value in (PHONE, EMAIL, NAME):
            self.assertNotIn(value, out.getvalue())
        return code, out.getvalue()

    def test_names_the_place_only(self):
        self.write('notes.md', f'fine\ncall {PHONE}\n')
        self.assertEqual(self.run_check(), (1, 'notes.md:2 holds a phone number\n1 files checked, 1 findings, 0 not readable as text\n'))

    def test_staged_version_counts(self):
        self.write('notes.md', f'write to {EMAIL}\n')
        with open('notes.md', 'w') as f:
            f.write('clean now, but not staged\n')
        self.assertEqual(self.run_check('--staged')[0], 1)
        self.assertEqual(self.run_check()[0], 0)

    def test_allow_list(self):
        self.write('a.md', PHONE)
        self.write('b.md', EMAIL)
        self.write('.personal-info-allow', f'# why\n{check.digest(PHONE)} switchboard\nfile:b.md fixture\n')
        self.assertEqual(self.run_check()[0], 0)
        self.write('.personal-info-allow', check.digest(PHONE) + '\n')
        with self.assertRaises(SystemExit):
            check.main([])

    def test_says_what_it_could_not_read(self):
        self.write('photo.bin', b'\x00\x01' + PHONE.encode())
        self.write('utf16.log', ('call ' + PHONE).encode('utf-16'))
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn('1 not readable as text: photo.bin', out)

    def test_build_log(self):
        with open('log.txt', 'w') as f:
            f.write(f'--- FAIL: got "{PHONE}"\n')
        self.assertEqual(self.run_check('log.txt')[0], 1)


if __name__ == '__main__':
    unittest.main()
