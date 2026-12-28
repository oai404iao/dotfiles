from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name('tasks.sh')
ROOT = Path.home() / '.local/state/agents/tmp'


class TasksTest(unittest.TestCase):
    def setUp(self):
        ROOT.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix='tasks-test-', dir=ROOT)
        self.base = Path(self.temp.name)
        self.directory = self.base / 'records'

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, *args, code=0):
        result = subprocess.run([str(SCRIPT), '--directory', str(self.directory), *args], text=True, capture_output=True)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def test_withdrawal_without_task(self):
        args = ('block', '--object', '蓝图', '--scope', '测试环境代确认',
                '--source', 'S18:42', '--target', 'memory.md#测试')
        task = self.run_cli(*args, '--router', 't1').strip()
        self.assertEqual(task, self.run_cli(*args, '--router', 't2').strip())
        self.run_cli('search', '--router', 't2', '--status', 'blocked', code=1)
        found = self.run_cli('search', '--status', 'blocked')
        self.assertEqual(found.count('status: blocked'), 1)
        self.assertIn('测试环境代确认', found)
        self.assertIn('workers: []', found)
        self.assertIn('router: t1', found)

    def test_competing_edit(self):
        task = self.run_cli('add', '--title', 'Review').strip()
        before = sha256(self.run_cli('show', task).encode()).hexdigest()
        self.run_cli('update', task, '--router', 't2', '--expect', before)
        self.run_cli('status', task, 'done', '--expect', before, code=2)
        self.run_cli('delete', task, '--expect', before, code=2)
        self.assertIn(task, self.run_cli('search', '--router', 't2', '--status', 'pending'))

    def test_crud_search(self):
        body = self.base / 'body'; body.write_text('Original literal a.*b historical worker t95\n')
        one = self.run_cli('add', '--title', 'Alpha', '--router', 't9', '--worker', 't9', '--keyword', 'Magic', '--body-file', str(body)).strip()
        two = self.run_cli('add', '--title', 'Beta', '--router', 't95', '--worker', 't95', '--depends-on', one).strip()
        self.run_cli('update', two, '--artifact', '/work/report.md')
        linked = self.run_cli('show', two)
        self.assertIn('depends_on:\n- ' + one, linked)
        self.assertIn('artifacts:\n- /work/report.md', linked)
        self.run_cli('update', two, '--clear-depends-on')
        self.assertNotIn(one, self.run_cli('show', two))
        self.assertIn(one, self.run_cli('search', '--router', 't9', '--worker', 't9', 'MAGIC'))
        self.assertNotIn(two, self.run_cli('search', '--router', 't9'))
        self.assertNotIn(two, self.run_cli('search', '--worker', 't9'))
        self.assertNotIn(one, self.run_cli('search', '--worker', 't95'))
        self.assertIn(one, self.run_cli('search', 'a.*b'))
        self.run_cli('search', 'aZZb', code=1)
        self.run_cli('search', '--router', 't9', '--worker', 't95', code=1)
        self.assertIn(two, self.run_cli('search'))
        body.write_text('Changed\n')
        self.run_cli('update', one, '--body-file', str(body), '--clear-workers', '--keyword', 'new')
        self.run_cli('status', one, 'working')
        shown = self.run_cli('show', one)
        self.assertIn('# Alpha\nChanged', shown); self.assertIn('status: working', shown)
        self.assertTrue(one.startswith('task-')); self.assertNotIn('title:', shown)
        self.run_cli('search', '--worker', 't9', code=1)
        self.run_cli('delete', one)
        self.run_cli('show', one, code=2)
        self.run_cli('delete', one, code=2)

    def test_status_writes_and_history(self):
        self.run_cli('add', '--title', 'Bad', '--status', 'custom', code=2)
        task = self.run_cli('add', '--title', 'Legacy').strip()
        path = self.directory / f'{task}.md'
        legacy = path.read_text().replace('status: pending', 'status: 已交付未联调')
        path.write_text(legacy)
        self.run_cli('update', task, '--status', 'custom', code=2)
        self.run_cli('status', task, 'custom', code=2)
        self.assertEqual(self.run_cli('search', '--status', '已交付未联调'), legacy)
        for state in ('done', 'cancelled'):
            closed = self.run_cli('add', '--title', 'Closed', '--status', state).strip()
            self.assertNotIn(closed, self.run_cli('search'))
            self.assertIn(closed, self.run_cli('search', '--all'))
            self.assertIn(closed, self.run_cli('search', '--status', state))
            self.assertIn(closed, self.run_cli('search', '--id', closed))
        self.assertEqual(self.run_cli('search'), legacy)

    def test_manual_and_errors(self):
        self.directory.mkdir()
        file = self.directory / 'manual.md'
        file.write_text('---\nid: manual\ntype: active\nrouter: t9\nworkers: [t9]\nstatus: pending\nkeywords: [hello]\nverified: 2024-01-01\nsource: manual\nextra: {nested: value}\n---\n# Manual\nbody\n')
        original = file.read_text()
        self.assertEqual(self.run_cli('show', 'manual'), original)
        self.run_cli('update', 'manual', '--title', 'New')
        text = file.read_text()
        self.assertIn('nested: value', text); self.assertIn('verified: 2024-01-01', text); self.assertIn('# New\nbody', text)
        self.run_cli('update', 'manual', '--verified', 'observed')
        self.assertIn('verified: observed', self.run_cli('show', 'manual'))
        self.run_cli('show', '../manual', code=2)
        file.write_text('---\nid: [broken\n---\n')
        self.run_cli('search', code=2)
        file.write_text(original.replace('id: manual', 'id: other'))
        self.run_cli('search', code=2)

    def test_metadata_filters_and_updates(self):
        one = self.run_cli('add', '--title', 'One', '--router', 't94',
                           '--worker', 't126', '--worker', 'dev/t1',
                           '--keyword', 'picture', '--keyword', '相册').strip()
        two = self.run_cli('add', '--title', 'Two', '--router', 't95',
                           '--worker', 't127').strip()
        results = self.run_cli('search', '--router', 't94', '--router', 't95')
        self.assertIn(one, results); self.assertIn(two, results)
        self.assertIn(one, self.run_cli('search', '--worker', 't127', '--worker', 'dev/t1', '相册'))
        self.assertIn(one, self.run_cli('search', '--id', one))
        self.run_cli('search', '--id', one, 'pictur', code=1)
        self.run_cli('search', '--id', one, '--router', 't95', code=1)
        self.run_cli('update', one, '--router', 't96', '--worker', 't128',
                     '--clear-keywords', '--source', '用户确认', '--status', 'blocked')
        self.run_cli('search', '--worker', 't126', code=1)
        self.run_cli('search', '相册', code=1)
        self.assertIn(one, self.run_cli('search', '--router', 't96', '--worker', 't128', '--status', 'blocked'))
        before = self.run_cli('show', one)
        self.assertIn('source: 用户确认', before)
        self.run_cli('update', one, '--clear-workers', '--worker', 't129', code=2)
        self.assertEqual(before, self.run_cli('show', one))


if __name__ == '__main__':
    unittest.main()
