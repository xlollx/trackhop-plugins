#!/usr/bin/env python3
"""Calls every listed plugin with a fixed address the way Trackhop does, looks how old the list is, and writes what is wrong.

    python3 tools/health.py --out report.md

The report is Markdown, empty when every plugin answers and the published list was signed in the last ten days. What a plugin answered is quoted as plain text:
it can hold no link, no mention and no markup. Used by the weekly workflow (.github/workflows/health.yml).
A plugin gets a second try, a minute later, before it is called down. Exit code 0 in both cases.
"""
import argparse
import datetime
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import build_index  # noqa: E402
import conformance  # noqa: E402

MAX_LINES = 10
OLD_LIST_DAYS = 10  # older, and Trackhop adds no plugin from it; from 30 days on it tells the user


def plain(text):
    """One line of a code block: printable ASCII, no backtick, short."""
    return ''.join(c if ' ' <= c <= '~' and c != '`' else '?' for c in str(text))[:200]


def look(manifests, call=lambda m: conformance.Plugin(m['web']['base']).run(m['id']), wait=time.sleep, pause=60):
    """{id: problems} of the plugins that do not answer as they should, twice in a row."""
    first = [m for m in manifests if m['web'].get('base') and call(m)]
    if not first:
        return {}
    wait(pause)
    again = {m['id']: call(m) for m in first}
    return {pid: found for pid, found in again.items() if found}


def published():
    """(the list on the site, problems)."""
    site = conformance.Plugin(conformance.HOSTED.rstrip('/'))
    return site.call('index.json'), site.problems


def old_list(now, read=published):
    """What to say of the published list: nothing while it is new enough."""
    index, why = read()
    try:
        made = datetime.datetime.strptime(index['generated'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
    except (KeyError, TypeError, ValueError):
        return '\n'.join(['The published list could not be read, or does not say when it was made.', '', '```text'] + [plain(p) for p in why[:MAX_LINES]] + ['```', ''])
    if now - made <= datetime.timedelta(days=OLD_LIST_DAYS):
        return ''
    return ('The published list was signed at %s, over %d days ago: Trackhop adds no plugin from it any more, and one taken out of the list keeps working. '
            'See the last runs of *Publish* (GitHub stops the weekly ones after 60 days without activity here).\n' % (index['generated'], OLD_LIST_DAYS))


def report(down, list_text=''):
    if not down:
        return list_text
    out = [list_text] if list_text else []
    out += ['These listed plugins do not answer as Trackhop expects. Each was tried twice, a minute apart.', '']
    for pid, found in sorted(down.items()):
        out += ['### `%s`' % pid, '', '```text'] + [plain(p) for p in found[:MAX_LINES]]
        if len(found) > MAX_LINES:
            out.append('and %d more' % (len(found) - MAX_LINES))
        out += ['```', '']
    out += ['To look closer: `python3 tools/conformance.py <address>`. This issue is updated every week and closes by itself.', '']
    return '\n'.join(out)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out', required=True)
    args = ap.parse_args(argv[1:])
    manifests, problems = build_index.load(os.path.join(ROOT, 'plugins'))
    if problems:
        print('\n'.join(problems))
        return 1
    down = look(manifests)
    list_text = old_list(datetime.datetime.now(datetime.timezone.utc))
    with open(args.out, 'w', encoding='utf-8') as f:
        f.write(report(down, list_text))
    print('%d plugins, %d down' % (len(manifests), len(down)), file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
