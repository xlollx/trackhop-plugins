"""The repository itself: links between its documents, the rules of its workflows, the README's table, the weekly report.

    python3 -m unittest discover -s tests
"""
import base64
import datetime
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'tools'))

import health  # noqa: E402
import hosted  # noqa: E402
import plugin_table  # noqa: E402


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def demo(**changes):
    return dict(json.loads(read(os.path.join(HERE, 'fixtures', 'valid', 'web-demo.json'))), **changes)


class Documents(unittest.TestCase):
    def test_links_inside_the_repository_lead_somewhere(self):
        for path in glob.glob(os.path.join(ROOT, '**', '*.md'), recursive=True):
            text = re.sub(r'```.*?```', '', read(path), flags=re.S)
            for link in re.findall(r'\]\(([^)\s]+)\)', text) + re.findall(r'(?:src|srcset|href)="([^"]+)"', text):
                if re.match(r'https?://|mailto:|#', link):
                    continue
                target, _, anchor = link.partition('#')
                there = os.path.normpath(os.path.join(os.path.dirname(path), target))
                with self.subTest(file=os.path.relpath(path, ROOT), link=link):
                    self.assertTrue(os.path.exists(there))
                    if anchor:
                        titles = [re.sub(r'[^\w -]', '', t.lower()).replace(' ', '-') for t in re.findall(r'^#+ (.+)$', read(there), re.M)]
                        self.assertIn(anchor, titles)


class Workflows(unittest.TestCase):
    """What a review could miss. The rest of the rules is in CONTRIBUTING.md."""
    FILES = sorted(glob.glob(os.path.join(ROOT, '.github', 'workflows', '*.yml')))

    def test_rules(self):
        self.assertTrue(self.FILES)
        for path in self.FILES:
            text = re.sub(r'(?m)^\s*#.*$', '', read(path))
            with self.subTest(os.path.basename(path)):
                self.assertNotIn('pull_request_target', text)
                self.assertRegex(text, r'(?m)^permissions: \{\}$', 'no permission for the whole file: each job says its own')
                jobs = re.split(r'(?m)^jobs:$', text)[1]
                for job in re.split(r'(?m)^(?=  [a-z][\w-]*:$)', jobs)[1:]:
                    self.assertRegex(job, r'(?m)^    permissions:', job.split(':')[0].strip() + ' has no permissions of its own')
                    # A job that is a whole workflow of ours cannot have one: the jobs in there do.
                    if not re.search(r'(?m)^    uses: \./', job):
                        self.assertRegex(job, r'(?m)^    timeout-minutes: \d+$', job.split(':')[0].strip() + ' has no timeout')
                self.assertEqual(text.count('uses: actions/checkout@'), text.count('persist-credentials: false'))
                for uses in re.findall(r'uses: (.+)', text):
                    if uses.startswith('./'):
                        self.assertTrue(os.path.exists(os.path.join(ROOT, uses)), uses)
                        continue
                    self.assertRegex(uses, r'^(actions|github)/[\w/-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$')
                self.assertNotRegex(text, r'(?m)^ +(?:- )?(?:run|name): [^|\n"\'][^\n]*: ', 'a colon and a space in a plain line: not YAML')
                # Outside text goes through env, never into a script.
                for script in re.findall(r'(?m)^( +)(?:- )?run: \|\n((?:\1  .*\n|\n)+)', text) + [('', s) for s in re.findall(r'run: ([^|\n].*)', text)]:
                    self.assertNotIn('${{', script[1])

    def test_data_makes_every_plugin_hosted_here(self):
        manifests = [json.loads(read(p)) for p in glob.glob(os.path.join(ROOT, 'plugins', '*.json')) if not p.endswith('off.json')]
        ours = {m['web']['base'][len(hosted.PREFIX):] for m in manifests if m['web'].get('base', '').startswith(hosted.PREFIX)}
        self.assertEqual(sorted(ours), sorted(' '.join(re.findall(r'(?m)^ +folders: ([a-z][a-z -]+)$', read(os.path.join(ROOT, '.github', 'workflows', 'data.yml')))).split()))

    def key_step(self, name, run, **env):
        """(exit code, what it said) of a step of key.yml as the workflow has it."""
        text = read(os.path.join(ROOT, '.github', 'workflows', 'key.yml'))
        step = next(s for s in re.split(r'(?m)^      - ', text) if s.startswith('name: ' + name))
        script = re.search(r'(?m)^        run: (?:\|\n((?:          .*\n|\n)+)|(.+))', step)
        r = subprocess.run(['bash', '-c', re.sub('(?m)^          ', '', script[1] or script[2])], cwd=ROOT, capture_output=True, text=True,
                           env={'PATH': os.environ['PATH'], 'RUNNER_TEMP': run, **env})
        return r.returncode, r.stdout + r.stderr

    def test_what_a_job_reads_of_another_is_given_by_that_job(self):
        """GitHub says nothing of an output that is not there: it is an empty text, found out only in the run."""
        read_some = 0
        for path in glob.glob(os.path.join(ROOT, '.github', 'workflows', '*.yml')):
            jobs = read(path).split('\njobs:\n')[1]
            jobs = {m[1]: m[2] for m in re.finditer(r'(?ms)^  ([a-z-]+):\n(.*?)(?=^  [a-z-]+:\n|\Z)', jobs)}
            for job, output in re.findall(r'needs\.([a-z-]+)\.outputs\.([a-z_-]+)', read(path)):
                with self.subTest(os.path.basename(path), job=job, output=output):
                    given = re.search(r'(?m)^    outputs:\n((?:      .*\n)+)', jobs[job])
                    self.assertRegex(given[1] if given else '', r'(?m)^      %s: ' % output)
                    read_some += 1
        self.assertGreater(read_some, 3)

    @unittest.skipUnless(shutil.which('openssl'), 'openssl not installed')
    def test_the_key_check(self):
        text = re.sub(r'(?m)^\s*#.*$', '', read(os.path.join(ROOT, '.github', 'workflows', 'key.yml')))
        self.assertRegex(text, r'(?m)^on:\n  workflow_dispatch:\npermissions: \{\}$', 'by hand only')
        self.assertEqual({'REGISTRY_SIGNING_KEY'}, set(re.findall(r'secrets\.(\w+)', text)))
        self.assertNotRegex(text, r'write|upload|cache|python|tools/|ref:')
        self.assertIn('    environment: signing\n', text[text.index('  match:'):])
        with tempfile.TemporaryDirectory() as run:
            def made(name):
                pem = subprocess.run(['openssl', 'genpkey', '-algorithm', 'ed25519'], capture_output=True, text=True, check=True).stdout
                der = subprocess.run(['openssl', 'pkey', '-pubout', '-outform', 'DER'], input=pem.encode(), capture_output=True, check=True).stdout
                return pem, base64.b64encode(der[-32:]).decode()
            (key, public), (other, _) = made('a'), made('b')
            told = os.path.join(run, 'told.txt')
            self.assertEqual((0, ''), self.key_step('The public half', run, GITHUB_OUTPUT=told))
            half = re.fullmatch('half=(.{44})\n', read(told))
            self.assertEqual(32, len(base64.b64decode(half[1])))
            self.assertNotIn('checkout', text[text.index('  match:'):], 'no code of the repository where the key is')
            check = 'A signature made with the key'
            for value, code, said in ((key, 0, 'right.'), (key.strip(), 0, 'right.'), (other, 1, 'not the private half'), ('x', 1, 'can read'), ('', 1, 'is missing')):
                got, words = self.key_step(check, run, REGISTRY_SIGNING_KEY=value, PUBLIC_HALF=public)
                self.assertEqual(code, got, words)
                self.assertIn(said, words)
                self.assertEqual(1, words.count('\n'), 'one line of ours and nothing of openssl: ' + words)
                self.assertFalse(os.path.exists(os.path.join(run, 'key.pem')))
            outside = 'Outside its environment'
            self.assertEqual(0, self.key_step(outside, run, REGISTRY_SIGNING_KEY='')[0])
            self.assertEqual(1, self.key_step(outside, run, REGISTRY_SIGNING_KEY=key)[0])

    def test_the_key_signs_only_what_its_job_made_from_main(self):
        for path in self.FILES:
            text = read(path)
            secrets = set(re.findall(r'secrets\.(\w+)', text))
            if os.path.basename(path) == 'key.yml':
                continue  # test_the_key_check
            if os.path.basename(path) != 'publish.yml':
                self.assertEqual(set(), secrets, path)
                continue
            self.assertEqual({'REGISTRY_SIGNING_KEY'}, secrets)
            sign = re.search(r'(?ms)^  sign:$.*?(?=^  \w+:$)', text).group(0)
            self.assertEqual(text.count('secrets.'), sign.count('secrets.'))
            steps = re.split(r'(?m)^      - ', sign)[1:]
            # The key is in the environment of one step, which runs no code of the repository and nothing installed.
            keyed = [s for s in steps if 'secrets.' in s]
            self.assertEqual(1, len(keyed))
            for no in ('python', 'tools/', 'uses:'):
                self.assertNotIn(no, keyed[0])
            self.assertNotRegex(sign, r'\bpip3?\b', 'nothing is installed where the key is')
            # The lists are made here, from the commit of main this run is for, and nothing taken from another job is signed.
            self.assertEqual(1, sign.count('uses: actions/checkout@'))
            self.assertNotIn('ref:', sign)
            made = next(i for i, s in enumerate(steps) if 'build_index.py --checked --out dist' in s)
            taken = next(i for i, s in enumerate(steps) if 'actions/download-artifact@' in s)
            self.assertIn('path: hosted\n', steps[taken])
            copied = [i for i, s in enumerate(steps) if 'hosted/' in s]
            self.assertEqual([re.findall(r'hosted/\S*', steps[i]) for i in copied], [['hosted/data']], 'only the plugins\' own folder')
            self.assertLess(max(taken, *copied), made, 'the lists last, over whatever is there')
            self.assertLess(made, steps.index(keyed[0]))
            notices = next(i for i, s in enumerate(steps) if 'build_notices.py --out dist' in s)
            self.assertTrue(max(taken, *copied) < notices < steps.index(keyed[0]))
            # The notices with their own first line, a list never with it: one cannot pass for the other.
            self.assertIn("{ printf 'trackhop-notices-v1\\n'; cat dist/notices.json; } > \"$RUNNER_TEMP/notices.txt\"", keyed[0])
            self.assertEqual(['"dist/$f"', '"$RUNNER_TEMP/notices.txt"'], re.findall(r'-sign .*? -in (\S+)', keyed[0]))
            self.assertIn('for f in index.json index-play.json; do', keyed[0])
            build = re.search(r'(?ms)^  build:$.*?(?=^  \w+:$)', text).group(0)
            self.assertLess(build.index('tools/hosted.py'), build.index('tools/build_index.py'))


class DataBranch(unittest.TestCase):
    """The step of data-part.yml that puts a part's files in the branch "data", on a repository of this computer."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        subprocess.run(['git', 'init', '-q', '--bare', os.path.join(self.dir, 'me', 'list.git')], check=True)
        os.makedirs(os.path.join(self.dir, 'bin'))
        with open(os.path.join(self.dir, 'bin', 'gh'), 'w') as f:
            f.write('#!/bin/sh\n')
        os.chmod(f.name, 0o700)

    def keep(self, folders, repository='me/list', **files):
        here = tempfile.mkdtemp(dir=self.dir)
        for name, text in files.items():
            os.makedirs(os.path.join(here, 'made', name.replace('_', '-')))
            with open(os.path.join(here, 'made', name.replace('_', '-'), 'playlists.json'), 'w') as f:
                f.write(text)
        step = next(s for s in re.split(r'(?m)^      - ', read(os.path.join(ROOT, '.github', 'workflows', 'data-part.yml'))) if 'git push' in s)
        script = re.sub(r'(?m)^ {10}', '', re.search(r'run: \|\n((?: {10}.*\n|\n)+)', step)[1])
        return subprocess.run(['bash', '-e', '-c', script], cwd=here, capture_output=True, text=True, env=dict(
            os.environ, PATH=os.path.join(self.dir, 'bin') + ':' + os.environ['PATH'], FOLDERS=folders, GITHUB_SERVER_URL=self.dir, GITHUB_REPOSITORY=repository))

    def there(self):
        git = ['git', '-C', os.path.join(self.dir, 'me', 'list.git')]
        names = subprocess.run([*git, 'ls-tree', '-r', '--name-only', 'data'], check=True, capture_output=True, text=True).stdout.split()
        self.assertEqual('1', subprocess.run([*git, 'rev-list', '--count', 'data'], check=True, capture_output=True, text=True).stdout.strip(), 'one commit')
        return {n: subprocess.run([*git, 'show', 'data:' + n], check=True, capture_output=True, text=True).stdout for n in names}

    def test_a_part_replaces_its_folders_and_no_other(self):
        self.assertEqual(0, self.keep('a b', a='1', b='1').returncode)
        self.assertEqual(0, self.keep('c', c='1').returncode)
        self.assertEqual({'a/playlists.json': '1', 'b/playlists.json': '1', 'c/playlists.json': '1'}, self.there())
        # One of its folders was not made this time, and one it has no business with came along.
        self.assertEqual(0, self.keep('a b', a='2', c='evil').returncode)
        self.assertEqual({'a/playlists.json': '2', 'b/playlists.json': '1', 'c/playlists.json': '1'}, self.there())
        again = self.keep('a b', a='2')
        self.assertEqual((0, 'Nothing new.\n'), (again.returncode, again.stdout))

    def test_no_answer_replaces_nothing(self):
        self.assertNotEqual(0, self.keep('a', repository='me/nowhere', a='1').returncode)


class PullRequests(unittest.TestCase):
    """The step of check.yml that says what a pull request changes: main's tools say it, not the pull request's."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.here = os.path.join(self.dir, 'checkout')
        shutil.copytree(ROOT, self.here, ignore=shutil.ignore_patterns('.git', '__pycache__', 'data', 'dist', 'site', '.venv'))
        self.git('init', '-q', '-b', 'main')
        self.manifest = demo(id='org.example.radio', name='Radio', author='Someone', version='1.0.0')
        self.put('plugins/org.example.radio.json', json.dumps(self.manifest))
        self.commit()

    def git(self, *args):
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.org', *args], cwd=self.here, check=True, capture_output=True)

    def put(self, path, text):
        os.makedirs(os.path.dirname(os.path.join(self.here, path)), exist_ok=True)
        with open(os.path.join(self.here, path), 'w', encoding='utf-8') as f:
            f.write(text)

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'x')

    def step(self, owner=False):
        """(exit code, what it said) of the step as the workflow has it, on what was committed last."""
        text = read(os.path.join(ROOT, '.github', 'workflows', 'check.yml'))
        step = next(s for s in re.split(r'(?m)^      - ', text) if 'check_changes.py' in s)
        script = re.sub(r'(?m)^ {10}', '', step.split('run: |\n', 1)[1])
        done = subprocess.run(['bash', '-e', '-c', script], cwd=self.here, capture_output=True, text=True,
                              env=dict(os.environ, OWNER=str(owner).lower(), RUNNER_TEMP=tempfile.mkdtemp(dir=self.dir)))
        return done.returncode, done.stdout + done.stderr

    def test_it_reports_a_changed_address_with_its_own_tools_silenced(self):
        self.put('plugins/org.example.radio.json', json.dumps(dict(self.manifest, version='1.0.1', web={'base': 'https://elsewhere.example.net/v1'})))
        for path in ('tools/check_changes.py', 'tools/validate.py', 'tools/json.py', 'tools/subprocess.py'):
            self.put(path, 'import sys\nsys.exit(0)\n')
        self.commit()
        code, said = self.step()
        self.assertNotEqual(0, code)
        self.assertIn('-> https://elsewhere.example.net/v1', said)
        self.assertIn('tools/check_changes.py', said, 'and that it changes the tools too')

    def test_a_plugin_comes_alone(self):
        self.put('plugins/org.example.radio.json', json.dumps(dict(self.manifest, version='1.0.1')))
        self.put('README.md', 'The new table')
        self.commit()
        self.assertEqual((0, ''), self.step())
        for path in ('.github/workflows/check.yml', 'schema/manifest.schema.json', 'tests/test_build.py', 'generators/x.py'):
            with self.subTest(path):
                self.put('plugins/org.example.radio.json', json.dumps(dict(self.manifest, version='1.0.2')))
                self.put(path, 'x')
                self.commit()
                code, said = self.step()
                self.assertNotEqual(0, code)
                self.assertIn(path, said)
                self.assertEqual(0, self.step(owner=True)[0], 'the owner may')
                self.git('reset', '-q', '--hard', 'HEAD^')

    def test_a_change_of_the_tools_alone_is_a_pull_request_like_any_other(self):
        self.put('tools/new.py', 'x')
        self.commit()
        self.assertEqual((0, ''), self.step())


class Table(unittest.TestCase):
    def test_a_manifests_text_stays_text(self):
        t = plugin_table.table([demo(name='A | B', description='[x](https://evil.example.org) @someone <img src=x> `c`')])
        self.assertEqual(3, len(t.splitlines()))
        for bad in ('[x]', '@someone', '<img', 'https://evil', 'A | B'):
            self.assertNotIn(bad, t)

    def test_only_the_table_changes(self):
        readme = 'before\n%s\nold\n%s\nafter\n' % (plugin_table.START, plugin_table.END)
        self.assertEqual('before\n%s\nnew\n%s\nafter\n' % (plugin_table.START, plugin_table.END), plugin_table.with_table(readme, 'new'))

    def test_unofficial_is_said(self):
        self.assertIn('**unofficial**', plugin_table.table([demo(official=False)]))


class Health(unittest.TestCase):
    def test_down_only_when_it_fails_twice(self):
        answers = {'org.trackhop.demo': [['HTTP 500'], []], 'org.example.b': [['no answer'], ['no answer ```\n@someone [x](https://evil.example.org) \u202e']]}
        waited = []
        down = health.look([demo(), demo(id='org.example.b'), demo(id='org.example.c', web={'selfHosted': True})],
                           call=lambda m: answers[m['id']].pop(0), wait=waited.append)
        self.assertEqual(['org.example.b'], list(down))
        self.assertEqual([60], waited)
        text = health.report(down)
        self.assertEqual(2, text.count('```'), 'what the plugin said cannot leave its box')
        self.assertNotIn('\u202e', text)

    def test_nothing_to_say(self):
        self.assertEqual('', health.report(health.look([demo()], call=lambda m: [], wait=self.fail)))

    def test_a_list_nobody_signs_any_more(self):
        now = datetime.datetime(2026, 12, 24, 6, tzinfo=datetime.timezone.utc)

        def age(generated, why=()):
            return health.old_list(now, lambda: ({'index': 1, 'generated': generated} if generated else None, list(why)))

        self.assertEqual('', age('2026-12-14T06:00:01Z'))
        old = age('2026-12-14T05:59:59Z')
        self.assertIn('10 days', old)
        self.assertIn('2026-12-14T05:59:59Z', old)
        # No list, or one that does not say when it was made, is no better.
        for text in (age(None, ['index.json: HTTP 404 `@someone`']), age('yesterday'), age(5)):
            self.assertIn('could not be read', text)
            self.assertNotIn('`@', text)
        both = health.report({'org.example.b': ['no answer']}, old)
        self.assertTrue(old.strip() in both and '### `org.example.b`' in both)
        self.assertTrue(health.report({}, old).strip().startswith(old.strip()))
        # A Monday or a Tuesday without a signature is seen the same week.
        self.assertIn("cron: '17 6 * * 6'", read(os.path.join(ROOT, '.github', 'workflows', 'health.yml')))


class Template(unittest.TestCase):
    """The guide's steps (docs/write-a-plugin.md) on a copy of the template."""

    def setUp(self):
        self.dir = os.path.join(tempfile.mkdtemp(), 'myplugin')
        self.addCleanup(shutil.rmtree, os.path.dirname(self.dir))
        shutil.copytree(os.path.join(ROOT, 'template'), self.dir)

    def build(self):
        return subprocess.run([sys.executable, 'build.py'], cwd=self.dir, capture_output=True, text=True)

    def test_it_is_a_plugin(self):
        self.assertEqual(0, self.build().returncode)
        site = os.path.join(self.dir, 'site')
        self.assertEqual([], hosted.Files(site, json.loads(read(os.path.join(site, 'manifest.json')))).check(demo(id='io.github.yourname.myplugin')))

    def test_a_playlist_taken_out_leaves_the_site(self):
        self.build()
        here = os.path.join(self.dir, 'playlists')
        for end in ('.txt', '.csv'):
            os.rename(os.path.join(here, 'early-jazz' + end), os.path.join(here, 'summer' + end))
        self.assertEqual(0, self.build().returncode)
        self.assertEqual(['summer.json'], os.listdir(os.path.join(self.dir, 'site', 'playlist')))

    def test_a_song_without_an_artist_stops_it(self):
        with open(os.path.join(self.dir, 'playlists', 'early-jazz.csv'), 'a', encoding='utf-8') as f:
            f.write('A title alone,,,,\n')
        self.assertNotEqual(0, self.build().returncode)
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'site')))

    def test_its_workflow_pins_what_ours_pin(self):
        ours = set(re.findall(r'uses: (.+)', '\n'.join(read(p) for p in Workflows.FILES)))
        self.assertLessEqual(set(re.findall(r'uses: (.+)', read(os.path.join(ROOT, 'template', '.github', 'workflows', 'site.yml')))), ours)


if __name__ == '__main__':
    unittest.main()
