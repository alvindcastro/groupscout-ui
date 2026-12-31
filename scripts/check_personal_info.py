#!/usr/bin/env python3
"""Looks for contact details and names of real people in files that get published:
fixtures, documentation, build logs and the tracker export.

  check_personal_info.py             every tracked file
  check_personal_info.py --staged    what the next commit would hold
  check_personal_info.py FILE...     these files; - reads standard input, such as a build log
  check_personal_info.py --hash      the line for the allow list, for a value on standard input

A finding names the file, the line and the kind. It never repeats the value, because
this output is often published too. Values that may stay are in .personal-info-allow,
as a hash with a reason.

It finds what has a recognizable form. It can't find a name in running text, a home
address, a picture, or anything in a file that it can't read as text, and it knows
nothing about older commits. Fixtures therefore have to be invented from the start:
555 numbers, example.com addresses, and the names listed below.

The same file is in all three GroupScout repositories. Change all of them.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import unicodedata

EMAIL = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
EMAIL_OK = re.compile(r'(?i)[@.]example(?:\.(?:com|org|net|local|co\.uk))?$|\.(?:example|test|invalid|localhost)$|@users\.noreply\.github\.com$|^(?:noreply|no-reply|git)@|'
                      r'^(?:alerts@groupscout\.ai|onboarding@resend\.dev)$|\.(?:png|svg|jpg|service|js|ts|md)$')
PHONE = re.compile(r'(?<![\w.$/-])(?:\+?1[ .-]?)?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}(?![\w-])')
PHONE_OK = re.compile(r'555[ .-]?\d{4}$|^\D*1?\D*555')
# A name is only recognizable behind a word that announces one.
PERSON = re.compile(r'(?i:\b(?:applicant|contact(?: person)?|manager|owner|attn|attention|signed by|prepared by))["\']?\s*[:=]\s*["\']?((?:[A-Z][a-z]+[ -]){1,3}[A-Z][a-z]+)\b')
IN_BRACKETS = re.compile(r'\b(?:Ltd|Inc|Corp|LLP|Architects?|Construction|Contracting)\.? \((?P<n>[A-Z][a-z]+ [A-Z][a-z]+)\)')
INVENTED = {'jane doe', 'john doe', 'jane smith', 'john smith', 'alex example', 'jane roe', 'sam sample'}
NOT_A_NAME = re.compile(r'(?i)\b(?:ltd|inc|corp|company|city|hotel|project|manager|management|team|sales|construction|contracting|builders?|homes|group|services?|operator|operations|agent|assistant|claude|'
                        r'engineering|architects?|architecture|development|properties|holdings|example|name|none|unknown|required|person|contact|department|office|authority|airport|school|university|house|events?|'
                        r'productions?|pictures|films?|studios?|electric|mechanical|general|contractor|applicant|owner|not|the|and|for|review|lead|leads|data|system|test|slack|email|phone|workspace|repository|github)\b')
KINDS = (('an email address', EMAIL, EMAIL_OK), ('a phone number', PHONE, PHONE_OK))


def digest(value):
    return hashlib.sha256(re.sub(r'\W+', ' ', value).strip().lower().encode()).hexdigest()[:16]


def allowed(root):
    known, files = set(), []
    try:
        with open(os.path.join(root, '.personal-info-allow'), encoding='utf-8') as f:
            for line in f:
                if line.strip() and not line.startswith('#'):
                    entry, _, reason = line.strip().partition(' ')
                    if not reason:
                        raise SystemExit(f'.personal-info-allow: {entry} has no reason')
                    files.append(entry[5:]) if entry.startswith('file:') else known.add(entry)
    except FileNotFoundError:
        pass
    return known, files


def findings(text, known):
    for n, line in enumerate(text.split('\n'), 1):
        line = unicodedata.normalize('NFKC', line)  # full-width digits, for one
        # As in the tracker's JSON.
        line = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m[1], 16)), re.sub(r'\\[nrt]', '  ', line))
        for kind, pattern, fine in KINDS:
            for m in pattern.finditer(line):
                if not fine.search(m[0]) and digest(m[0]) not in known:
                    yield n, kind, m[0]
        for m in list(PERSON.finditer(line)) + list(IN_BRACKETS.finditer(line)):
            name = m[1]
            if name.lower() not in INVENTED and not NOT_A_NAME.search(name) and digest(name) not in known:
                yield n, 'what looks like a name', name


def decode(data, name):
    if data[:5] == b'%PDF-':
        if not shutil.which('pdftotext'):
            return None
        return subprocess.run(['pdftotext', '-', '-'], input=data, capture_output=True).stdout.decode('utf-8', 'replace')
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return data.decode('utf-16', 'replace')
    return None if b'\0' in data[:8000] else data.decode('utf-8', 'replace')


def content(path):
    with open(path, 'rb') as f:
        return f.read()


def git(root, *args):
    return subprocess.run(['git', '-C', root, *args], check=True, capture_output=True).stdout


def main(argv):
    root = git('.', 'rev-parse', '--show-toplevel').decode().strip()
    if argv == ['--hash']:
        print(digest(sys.stdin.read()), 'reason')
        return 0
    known, skipped = allowed(root)
    if argv and argv != ['--staged']:
        items = ((p, sys.stdin.buffer.read() if p == '-' else content(p)) for p in argv)
    else:
        staged = argv == ['--staged']
        names = git(root, *(['diff', '--cached', '--name-only', '--diff-filter=ACMR', '-z'] if staged else ['ls-files', '-z'])).decode().split('\0')
        names = [p for p in names if p and p not in skipped]
        read = (lambda p: git(root, 'show', ':' + p)) if staged else (lambda p: content(os.path.join(root, p)))
        items = ((p, read(p)) for p in names if staged or os.path.isfile(os.path.join(root, p)))
    count = files = 0
    unread = []
    for name, data in items:
        text = decode(data, name)
        if text is None:
            unread.append(name)
            continue
        files += 1
        for n, kind, _ in findings(text, known):
            count += 1
            print(f'{name}:{n} holds {kind}')
    print(f'{files} files checked, {count} findings, {len(unread)} not readable as text' + (': ' + ', '.join(unread[:10]) if unread else ''))
    return 1 if count else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
