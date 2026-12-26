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
        'memory/body.md': '# 正文\n## 配置\nOMP 命中行\nOMP\n',
        'memory/noise.md': '# compile\n',
        'memory.md': '# 根入口\nOMP\n',
        'bots/builder/MEMORY.md': '# 角色\nOMP\n',
        'bots/builder/SOUL.md': '# 职责\nOMP\n',
    }
    for state in ('working', 'done', 'cancelled', '旧状态'):
        files[f'.local/tasks/{state}.md'] = f'---\nstatus: {state}\n---\n# 任务\nOMP\n'
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def search(root, *words):
    return subprocess.check_output([root / ENTRY, *words], text=True)


def test_default_and_expanded(tmp_path):
    sample(tmp_path)
    (tmp_path / 'memory/active-tasks').symlink_to('../.local/tasks')
    first = search(tmp_path, 'omp')
    assert first.count('.local/tasks/working.md') == 1 and 'active-tasks/' not in first
    assert first.index('使用OMP') < first.index('配置') < first.index('omp.md') < first.index('本地扩展')
    assert '待核实' not in first and '2026-10-01' not in first and '上游仓库' in first and '别名' in first
    assert 'working.md' in first and '旧状态.md' in first
    assert first.count('body.md') == 1 and '3: OMP 命中行' in first and 'extra' not in first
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


def test_sections_and_history(tmp_path):
    sample(tmp_path)
    page = tmp_path / 'memory/projects/local/test.md'
    page.write_text('---\nkeywords: [OMP, 工具链]\nsource: S19\n---\n# 工具\n## 本机\nOMP 已启用\n## 生产\nOMP 未启用\n## 其他\n不相关\n')
    hits = search(tmp_path, '--show', '--project', 'local', 'OMP')
    assert hits.count('test.md:') == 2 and '7: OMP 已启用' in hits and '9: OMP 未启用' in hits
    assert 'S19' not in hits and '不相关' not in hits and '上游仓库' not in hits
    alias = search(tmp_path, '--show', '工具链')
    assert '仅定位' in alias and '已启用' not in alias
    folder = tmp_path / '.local/journal'
    folder.mkdir(mode=0o700)
    (folder / '2026-12-17.md').write_text('## OMP 搁置\n出处：Pi S20\n')
    (folder / '2026-12-18.md').write_text('## OMP 重启\n')
    (folder.parent / 'memory-drafts.md').write_text('## OMP 草案\n')
    full = search(tmp_path, '--all', '--show', 'OMP')
    assert '草案' not in full and '搁置' not in full
    history = search(tmp_path, '--journal', '--since', '2026-12-17', '--until', '2026-12-18', '--show', 'OMP')
    assert '非现状' in history and 'Pi S20' not in history and '重启' not in history and 'test.md' not in history


def test_source_is_not_searchable(tmp_path):
    sample(tmp_path)
    (tmp_path / 'memory/report.md').write_text('---\nsource: Router 核对 t20g 报告\n---\n# 项目\n## 本机\n仅本机启用\n')
    result = subprocess.run([tmp_path / ENTRY, '--all', '--show', 't20g'], capture_output=True, text=True)
    assert result.returncode == 1 and 'report.md' not in result.stdout


def test_evidence_ranks_joint_matches_and_keeps_source_lines(tmp_path):
    sample(tmp_path)
    (tmp_path / 'memory.md').write_text('# 根入口\n## 生产通用\n私有正文\n')
    (tmp_path / 'memory/projects/local/services.md').write_text(
        '---\nkeywords: [别名, "试用"]\n---\n\n# 服务\n## 开发\nAlma\n'
        '## 生产\nAlma Server\nAndroid 配对\n```\n## 假标题\n```\n'
    )
    hits = search(tmp_path, 'Alma', 'Android', '生产')
    assert hits.index('services.md:8') < hits.index('services.md:6')
    assert '9: Alma Server' in hits and '10: Android 配对' in hits
    assert 'memory.md:2' in hits and '私有正文' not in hits
    alias = search(tmp_path, '--show', '别名')
    assert '候选' in alias and '开发' in alias and '生产' in alias
    assert 'Alma' not in alias and '假标题' not in alias
    page = search(tmp_path, '--worker', '--read', 'memory/projects/local/services.md#生产')
    assert '10: Android 配对' in page and '开发' not in page


def test_no_worker_private_sources_or_stopped_content(tmp_path):
    sample(tmp_path)
    page = 'memory/projects/local/index.md'
    (tmp_path / page).write_text('---\nkeywords: [项目别名]\n---\n# 项目\n## 正常\n可见\n## 旧权限\n停用值\n### 附加\n停用值\n')
    (tmp_path / '.local/tasks/block.md').write_text(
        '---\nstatus: blocked\n---\n# 撤回待处理：测试\n待处理原文位置：' + page + '#旧权限\n')
    (tmp_path / 'memory/user').mkdir()
    (tmp_path / 'memory/user/profile.md').write_text('# OMP 画像\n')
    assert '可见' in search(tmp_path, '--worker', '--read', page)
    assert '停用' not in search(tmp_path, '--worker', '--read', page)
    (tmp_path / '.local/tasks/task-old.md').write_text('# 撤回前的原件\n停用值\n')
    (tmp_path / '.local/tasks/withdrawn.md').write_text(
        '---\nstatus: blocked\n---\n# 撤回待处理：原件\n待处理原文位置：task-old\n')
    assert 'task-old.md' not in search(tmp_path, '--all', '--show', '可见', '停用')
    (tmp_path / '.local/tasks/withdrawn.md').write_text(
        '---\nstatus: blocked\n---\n# 撤回待处理：原件\n待处理原文位置：.local/tasks/task-old.md\n')
    assert 'task-old.md' not in search(tmp_path, '--all', '--show', '可见', '停用')
    worker = search(tmp_path, '--worker', 'OMP')
    assert 'profile' not in worker and '任务' not in worker and 'memory.md' not in worker
    (tmp_path / '.local/sleep-issues').mkdir()
    (tmp_path / '.local/sleep-issues/forget-x.json').touch()
    for args in [('--all', '--show', '可见'), ('--worker', '--read', page), ('--journal', 'OMP')]:
        result = subprocess.run([tmp_path / ENTRY, *args], text=True, capture_output=True)
        assert result.returncode != 0 and '暂停' in result.stderr and '可见' not in result.stdout


def test_read_includes_visible_descendants_but_not_peers(tmp_path):
    sample(tmp_path)
    page = 'memory/projects/local/index.md'
    (tmp_path / page).write_text('# 偏好\n## 回复语言\n默认简体中文。\n### 例外\n发给访客的信要用英文。\n'
                                 '#### 凭据\n不公开\n## 下一节\n无关内容。\n')
    section = search(tmp_path, '--worker', '--read', page + '#回复语言')
    assert '3: 默认简体中文。' in section and '5: 发给访客的信要用英文。' in section
    assert '不公开' not in section and '下一节' not in section and '无关内容' not in section
