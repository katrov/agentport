"""Сборка базы задачи в хранилище объектов Git, без checkout и временных веток."""

import subprocess


def _git(repo_path, *args):
    result = subprocess.run(
        ["git", "-C", repo_path, *args], capture_output=True, text=True, errors="replace", timeout=60,
    )
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        if args[0] == "merge-tree" and result.returncode == 1:
            raise RuntimeError(f"Конфликт зависимостей в {repo_path}: {detail}")
        raise RuntimeError(f"Не удалось собрать базу задачи в {repo_path}: {detail}")
    return result.stdout.strip()


def prepare_base(repo_path, base, commits):
    """Вернуть SHA базы с результатами зависимостей, не меняя refs, индекс и рабочие файлы."""
    # Сначала исключаем всех предков: более поздняя задача уже могла
    # разрешить конфликт между двумя ранними результатами.
    deps = dict.fromkeys(commit for commit in commits if commit)
    heads = iter(_git(repo_path, "merge-base", "--independent", "--", base, *deps).splitlines())
    current = next(heads)
    for head in heads:
        tree = _git(repo_path, "merge-tree", "--write-tree", "--name-only", current, head).splitlines()[0]
        current = _git(
            repo_path, "-c", "user.name=AgentPort", "-c", "user.email=agent@agentport.local",
            "commit-tree", tree, "-p", current, "-p", head, "-m", "Merge task dependencies",
        )
    return current
