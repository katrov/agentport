"""Фоновый цикл единственного сервиса sessions. Источник состояния — SQLite, не браузер."""
import logging
import sqlite3
import subprocess
import threading
import time
from contextlib import closing

import orchestrator as store

LOG = logging.getLogger(__name__)
ACTIVE = ('claimed', 'working')
ACK_TIMEOUT = 180
LEAD_PLAN_ACK_TIMEOUT = 300
IDLE_WARNING = 1200
EXIT_GRACE = 15
RELEVANT = {'run', 'done', 'failed', 'conflict', 'cancelled', 'ask', 'message', 'integrated', 'review', 'stalled', 'attention', 'dependent-reset'}


class Scheduler:
    def __init__(self, runtime):
        self.runtime = runtime
        self.wake = threading.Event()
        self.cursor = 0
        self.warned = set()
        self.missing = {}

    def start(self):
        with closing(store.db()) as conn:
            self.cursor = conn.execute('SELECT COALESCE(MAX(id),0) FROM orchestration_events').fetchone()[0]
        threading.Thread(target=self._loop, name='team-scheduler', daemon=True).start()

    def _loop(self):
        while True:
            self.wake.clear()
            try:
                self.tick()
            except (OSError, sqlite3.Error, subprocess.SubprocessError, RuntimeError, ValueError):
                LOG.exception('team scheduler tick failed')
            except Exception:  # noqa: BLE001
                # Фоновый планировщик не должен навсегда останавливаться из-за
                # неожиданной ошибки в одной команде/задаче.
                LOG.exception('team scheduler tick failed unexpectedly')
            self.wake.wait(2)

    def _publish(self):
        with closing(store.db()) as conn:
            changes = store._rows(conn, 'SELECT * FROM orchestration_events WHERE id>? ORDER BY id LIMIT 250', (self.cursor,))
        for event in changes:
            self.runtime.publish(event)
            self.cursor = event['id']

    def _prune_worktrees(self, now):
        """Фоновая автоочистка worktree завершённых/интегрированных задач по TASK_WORKTREE_RETAIN_SECONDS."""
        retain = int(getattr(store, 'TASK_WORKTREE_RETAIN_SECONDS', 0) or 0)
        if retain <= 0:
            return
        cutoff = now - retain
        with closing(store.db()) as conn:
            stale = store._rows(
                conn,
                "SELECT DISTINCT t.id FROM tasks t JOIN worktrees w ON w.task_id = t.id "
                "WHERE t.status IN ('done', 'integrated', 'failed', 'cancelled') "
                "AND t.attempt > 0 AND t.retry_at = 0 "
                "AND MAX(COALESCE(t.finished_at, 0), t.updated_at) <= ?",
                (cutoff,),
            )
        for row in stale:
            try:
                store.prune_task(row['id'])
            except (KeyError, ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
                LOG.info('auto-prune task %s skipped: %s', row['id'], exc)

    def tick(self, now=None):
        now = int(time.time()) if now is None else now
        self._publish()
        self._prune_worktrees(now)
        try:
            # Workflow state is durable in SQLite; a failed workflow tick must
            # not stop ordinary team scheduling.
            import workflow_engine
            workflow_engine.tick()
            import workflow_schedules
            workflow_schedules.tick()
        except (OSError, sqlite3.Error, RuntimeError, ValueError):
            LOG.exception('workflow tick failed')
        with closing(store.db()) as conn:
            runs = store._rows(conn, 'SELECT * FROM team_runs WHERE finished_at IS NULL')
            active = store._rows(conn, "SELECT * FROM tasks WHERE status IN ('claimed','working') AND owner_session!=''")
        if not active and not runs:
            self._publish()
            return
        live = self.runtime.snapshot()
        if live is None:  # Проблема связи с tmux не означает, что все исполнители завершились.
            return
        ids = {(t['id'], t['attempt']) for t in active}
        self.warned.intersection_update(ids)
        self.missing = {k: v for k, v in self.missing.items() if k in ids}
        for task in active:
            try:
                self._supervise(task, live, now)
            except (ValueError, RuntimeError) as exc:
                LOG.info('task %s: %s', task['id'], exc)
        for run in runs:
            if run['status'] == 'paused':
                continue
            try:
                self._schedule(run, live, now)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, sqlite3.Error) as exc:
                self._attention(run, str(exc))
        self._publish()

    def _supervise(self, task, live, now):
        tid, attempt = task['id'], task['attempt']
        key = (tid, attempt)
        pane = live.get(task['owner_session'])
        owned = (pane and pane['role'] == 'worker' and pane['task'] == tid and pane['team'] == task['team_id']
                 and pane['attempt'] in (0, attempt))
        if not owned:
            if now - self.missing.setdefault(key, now) < EXIT_GRACE:
                return
            reason = 'Сессия исполнителя завершилась или сменилась'
        else:
            self.missing.pop(key, None)
            if task['status'] == 'claimed':
                if now - task['updated_at'] < ACK_TIMEOUT:
                    return
                reason = 'Исполнитель не подтвердил задачу за 3 минуты'
            else:
                if task['status'] == 'working' and task.get('lease_until') and now >= task['lease_until']:
                    stopper = getattr(self.runtime, 'stop_worker', None)
                    if stopper:
                        stopper(task)
                    with store._exclusive_launch(tid):
                        store._transition(
                            tid, 'failed', attempt=attempt,
                            summary='Истёк lease исполнителя; heartbeat не получен',
                            stop_reason='Истёк lease исполнителя',
                            expected_status=task['status'],
                        )
                    return
                team = store.get_team(task['team_id'])
                budget = int(team.get('budget_seconds') or 0) if team else 0
                if budget and task.get('started_at') and now - task['started_at'] >= budget:
                    stopper = getattr(self.runtime, 'stop_worker', None)
                    if stopper:
                        stopper(task)
                    with store._exclusive_launch(tid):
                        store._transition(
                            tid, 'failed', attempt=attempt,
                            summary=f'Превышен лимит времени задачи: {budget} с',
                            stop_reason='Превышен лимит времени задачи',
                            expected_status=task['status'],
                        )
                    return
                idle = now - max(task['updated_at'], pane['activity'])
                if idle < IDLE_WARNING and pane['state'] != 'waiting':
                    self.warned.discard(key)
                elif key not in self.warned:
                    # Простои и ожидание ввода не доказывают, что процесс завис.
                    store.message(task['team_id'], 'Проверьте исполнителя: ожидает ввода или давно нет активности',
                                  task_id=tid, kind='stalled')
                    self.warned.add(key)
                return
        retry = bool(task['member_id'] and not owned)
        if retry:
            team = store.get_team(task['team_id'])
            max_attempts = int(team.get('max_attempts') or store.MAX_ATTEMPTS_DEFAULT) if team else store.MAX_ATTEMPTS_DEFAULT
            retry = attempt < max_attempts
        if retry:
            delay = min(store.RETRY_BACKOFF_BASE * attempt, 600)
        else:
            delay = 0
        with store._exclusive_launch(tid):
            store._transition(tid, 'failed', attempt=attempt, summary=reason,
                              retry_at=now + delay if retry else 0,
                              stop_reason=reason,
                              expected_status=task['status'])

    def _attention(self, run, reason):
        with store._transaction() as conn:
            if conn.execute("UPDATE team_runs SET status='attention',updated_at=? WHERE id=? AND status='running'",
                            (store._now(), run['id'])).rowcount:
                store._event(conn, run['team_id'], 'attention', reason[:1000])

    def _expire_run(self, run):
        """Останавливает запуск по run_budget_seconds, активные задачи помечает failed."""
        now = store._now()
        with closing(store.db()) as conn:
            active = store._rows(
                conn, "SELECT * FROM tasks WHERE run_id=? AND status IN ('claimed','working')",
                (run['id'],),
            )
        stopper = getattr(self.runtime, 'stop_worker', None)
        for task in active:
            if stopper:
                try:
                    stopper(task)
                except (RuntimeError, ValueError, sqlite3.Error):
                    pass
        with store._transaction() as conn:
            conn.execute("UPDATE team_runs SET status='attention',updated_at=? WHERE id=?", (now, run['id']))
            for task in active:
                store._record_attempt(
                    conn, task, 'failed', 'Превышен лимит времени запуска',
                    task.get('started_at') or now, now, 'Превышен лимит времени запуска',
                )
                conn.execute(
                    "UPDATE tasks SET status='failed', result='Превышен лимит времени запуска', updated_at=? WHERE id=?",
                    (now, task['id']),
                )
                store._event(conn, run['team_id'], 'failed', 'Превышен лимит времени запуска', task['id'])
            store._event(conn, run['team_id'], 'attention', 'Превышен лимит времени запуска (run_budget_seconds)')
        self.wake.set()

    def _dispatch_reviewer(self, run, task, team, live):
        """Назначает свободного участника-ревьюера на завершённую задачу."""
        if team.get("human_review"):
            return
        reviewer_role = (team.get('reviewer_role') or '').casefold()
        for member in store.members(team['id']):
            if member['state'] != 'idle':
                continue
            if reviewer_role and member['role'].casefold() != reviewer_role:
                continue
            if member['id'] == task['member_id']:
                continue  # автор не ревьюит сам себя
            if not self.runtime.available(member):
                continue
            try:
                session = self.runtime.allocate(member['tool'])
            except RuntimeError:
                continue
            store.assign_reviewer(task['id'], member['id'], session)
            self.runtime.launch_reviewer(task['id'], session, member['tool'], member['model'], team)
            self.wake.set()
            return
        self._attention(run, 'Нет свободного ревьюера для готовой задачи')

    def _deliver(self, team, run, live):
        if not (team['lead_session'] or team['lead_tool']):
            return True
        pane = live.get(team['lead_session'])
        if not pane or pane['role'] != 'lead' or pane['team'] != team['id']:
            if run['lead_starts'] >= 2:
                self._attention(run, 'Лид завершил работу. Запустите лида и возобновите назначения.')
                return False
            if run['status'] != 'running':
                return False
            self.runtime.start_lead(team)
            with store._transaction() as conn:
                conn.execute("UPDATE team_runs SET lead_starts=lead_starts+1, last_event=COALESCE((SELECT MAX(id) FROM orchestration_events "
                             "WHERE team_id=? AND kind='run'),last_event) WHERE id=?", (team['id'], run['id']))
            return True
        with closing(store.db()) as conn:
            pending = store._rows(conn, 'SELECT id FROM orchestration_events WHERE team_id=? AND id>? '
                                  'AND kind IN (' + ','.join('?' for _ in RELEVANT) + ') ORDER BY id DESC LIMIT 1',
                                  (team['id'], run['last_event'], *RELEVANT))
        if not pending:
            return True
        if pane['state'] in ('working', 'waiting'):
            return False
        self.runtime.notify_lead(team, pending)
        with store._transaction() as conn:
            conn.execute('UPDATE team_runs SET last_event=? WHERE id=?', (pending[0]['id'], run['id']))
        return True

    def _schedule(self, run, live, now):
        team = store.get_team(run['team_id'])
        delivered = self._deliver(team, run, live)
        if run['status'] != 'running' or store.latest_run(team['id'])['status'] != 'running':
            return
        tasks = [t for t in store.list_tasks(team['id']) if t['run_id'] == run['id']]
        if not tasks:
            if now - run['updated_at'] >= LEAD_PLAN_ACK_TIMEOUT:
                self._attention(run, 'Лид не создал план. Проверьте сессию или добавьте задачи вручную.')
            return
        run_budget = int(team.get('run_budget_seconds') or 0)
        if run_budget and run['started_at'] and now - run['started_at'] >= run_budget:
            self._expire_run(run)
            return
        for t in tasks:
            if t['status'] == 'failed' and t['retry_at']:
                if t['retry_at'] <= now:
                    store.reopen_task(t['id'], attempt=t['attempt'])
                    self.wake.set()
                    return
            if t['status'] == 'done' and team['require_review'] and t['review_status'] == 'rejected':
                self._attention(run, f"Review отклонён для задачи {t['id']}")
                return
            if (t['status'] == 'done' and team['require_review']
                    and t['review_status'] == 'pending' and not t['reviewer_id']
                    and not team.get('human_review')):
                self._dispatch_reviewer(run, t, team, live)
                return
            if (t['status'] == 'done' and team['auto_integrate']
                    and t['repos'] != '[]' and not t.get('plan')):
                if team['require_review'] and t['review_status'] != 'approved':
                    continue
                store.enqueue(t['id'], t['attempt'], run_id=run['id'])
                return
        if team['require_review'] and team.get('human_review') and any(
            t['status'] == 'done' and t['review_status'] == 'pending' for t in tasks
        ):
            # Человек ещё не принял решение — запуск не завершается.
            return
        active = sum(t['status'] in ACTIVE for t in tasks)
        integrating = any(t['status'] == 'integrating' for t in tasks)
        queue = sorted((t for t in tasks if t['status'] == 'queued'), key=lambda t: (t['priority'], t['seq']))
        if not queue and any(t['retry_at'] for t in tasks):
            return
        if not queue and not active and not integrating:
            if any(t['status'] in ('failed', 'conflict', 'cancelled') for t in tasks):
                self._attention(run, 'Есть незавершённые задачи. Проверьте результаты перед возобновлением.')
            elif delivered:
                self._complete(run)
            return
        if active >= team['max_parallel'] or not queue:
            return
        free = [m for m in store.members(team['id']) if m['state'] == 'idle']
        ready = [t for t in queue if not t['blocked_by']]
        suitable = False
        for task in ready:
            for member in free:
                if task['role'] and member['role'].casefold() != task['role'].casefold():
                    continue
                if not self.runtime.available(member):
                    continue
                suitable = True
                try:
                    session = self.runtime.allocate(member['tool'])
                except RuntimeError:
                    continue  # Все слоты инструмента заняты другими командами.
                try:
                    store.assign_task(task['id'], session, member['tool'], member['model'], self.runtime.launch,
                                      member_id=member['id'], run_id=run['id'])
                except ValueError as exc:
                    if store.get_task(task['id'])['status'] == 'failed':
                        raise
                    LOG.debug('claim deferred: %s', exc)
                    break
                free.remove(member)
                active += 1
                break
            if active >= team['max_parallel'] or not free:
                break
        if not active and not integrating and not any(t['retry_at'] for t in tasks):
            if not suitable:
                self._attention(run, 'Нет доступного участника нужной роли' if ready else 'Задачи ждут непринятых зависимостей')
            elif now - max(run['updated_at'], max(t['updated_at'] for t in tasks)) >= IDLE_WARNING:
                self._attention(run, 'Проверьте свободные сессии и пересечения областей записи')

    def _complete(self, run):
        with store._transaction() as conn:
            if store._one(conn, """
                SELECT t.id FROM tasks t JOIN teams team ON team.id=t.team_id
                WHERE t.run_id=? AND (
                    t.status NOT IN ('done','integrated') OR
                    (team.auto_integrate=1 AND team.require_review=1 AND t.status='done' AND t.review_status!='approved')
                )
            """, (run['id'],)):
                return
            now = store._now()
            if conn.execute("UPDATE team_runs SET status='completed',finished_at=?,updated_at=? WHERE id=? AND status='running'",
                            (now, now, run['id'])).rowcount:
                store._event(conn, run['team_id'], 'completed', 'Все задачи запуска выполнены')
