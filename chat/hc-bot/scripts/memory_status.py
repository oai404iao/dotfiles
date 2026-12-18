from pathlib import Path

TASKS = Path('.local/tasks')
LEGACY_TASKS = Path('memory/active-tasks')


def task_directory(root):
    current, old = root / TASKS, root / LEGACY_TASKS
    if old.is_symlink():
        if old.resolve() != current or not current.is_dir():
            raise ValueError(f'invalid task directory link: {old}')
    elif old.exists():
        if current.is_symlink() or not current.exists():
            return old
        if not old.samefile(current):
            raise ValueError(f'conflicting task directories: {old}, {current}')
    return current


CLOSED_STATUSES = ('done', 'cancelled')
ACTIVE_STATUSES = ('pending', 'working', 'blocked', *CLOSED_STATUSES, 'unknown')
