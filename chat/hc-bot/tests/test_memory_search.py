from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ENTRY = Path('.agents/skills/router-memory/scripts/search.sh')


def sample(root):
    (root / ENTRY.parent).mkdir(parents=True)
    shutil.copy(ROOT / ENTRY, root / ENTRY)
    (root / 'scripts').mkdir()
    for script in (ROOT / 'scripts').glob('memory_*.py'):
        shutil.copy(script, root / 'scripts')
    files = {
        'memory/projects/local/index.md': '---\nkeywords:\n- OMP\n- extra\nverified: null\n---\n# 本地扩展\n',
        'memory/projects/upstream/index.md': '---\nkeywords: [omp]\nverified: 2026-10-01\n---\n# 上游仓库\n',
        'memory/omp.md': '# 文件名\n',
        'memory/title.md': '# 工具\n## 使用OMP\nOMP\n',
        'memory/body.md': '# 正文\n## 配置\nOMP 内容不回显\nOMP\n',
        'memory/noise.md': '# compile\n',
        'memory.md': '# 根入口\nOMP\n',
        'bots/builder/MEMORY.md': '# 角色\nOMP\n',
        'bots/builder/SOUL.md': '# 职责\nOMP\n',
    }
    for state in ('working', 'done', 'cancelled', '旧状态'):
        files[f'memory/active-tasks/{state}.md'] = f'---\nstatus: {state}\n---\n# 任务\nOMP\n'
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def search(root, *words):
    return subprocess.check_output([root / ENTRY, *words], text=True)


def test_default_and_expanded(tmp_path):
    sample(tmp_path)
    first = search(tmp_path, 'omp')
    assert first.index('omp.md') < first.index('本地扩展') < first.index('使用OMP') < first.index('配置')
    assert '待核实' in first and '上游仓库' in first and '别名' in first
    assert 'working.md' in first and '旧状态.md' in first
    assert first.count('body.md') == 1 and '内容不回显' not in first and 'extra' not in first
    assert 'noise.md' not in first and 'done.md' not in first and 'cancelled.md' not in first
    full = search(tmp_path, '--all', 'OMP')
    for name in ('noise.md', 'memory.md', 'builder/MEMORY.md', 'builder/SOUL.md', 'done.md', 'cancelled.md'):
        assert name in full
    assert 'noise.md' in search(tmp_path, 'omp', 'mpi')


def test_hyphenated_alias(tmp_path):
    sample(tmp_path)
    (tmp_path / 'memory/tool.md').write_text('---\nkeywords: [oh-my-pi]\n---\n# upstream\n')
    (tmp_path / 'memory/other.md').write_text('# oh-my-pilot\n')
    first = search(tmp_path, 'oh-my-pi')
    assert 'tool.md' in first and 'other.md' not in first
    assert '[子串: oh-my-pi] memory/other.md' in search(tmp_path, '--all', 'oh-my-pi')


def test_literal_flag(tmp_path):
    sample(tmp_path)
    (tmp_path / 'memory/flag.md').write_text('---\nkeywords: [--status]\n---\n# option\n')
    hits = search(tmp_path, 'omp', '--status')
    assert 'omp.md' in hits and 'flag.md' in hits
    assert 'flag.md' in search(tmp_path, '--status')
