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
IDLE_WARNING = 1200
EXIT_GRACE = 15
RETRY_DELAY = 10
RELEVANT = {'run', 'done', 'failed', 'conflict', 'cancelled', 'ask', 'message', 'integrated', 'review', 'stalled', 'attention'}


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
            self.wake.wait(2)

    def _publish(self):
        with closing(store.db()) as conn:
            changes = store._rows(conn, 'SELECT * FROM orchestration_events WHERE id>? ORDER BY id LIMIT 250', (self.cursor,))
        for event in changes:
            self.runtime.publish(event)
            self.cursor = event['id']

    def tick(self, now=None):
        now = int(time.time()) if now is None else now
        self._publish()
        with closing(store.db()) as conn:
            runs = store._rows(conn, 'SELECT * FROM team_runs WHERE finished_at IS NULL')
            active = store._rows(conn, "SELECT * FROM tasks WHERE status IN ('claimed','working') AND owner_session!=''")
        if not active and not runs:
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
        retry = bool(task['member_id'] and attempt == 1 and not owned)
        with store._exclusive_launch(tid):
            store._transition(tid, 'failed', attempt=attempt, summary=reason,
                              retry_at=now + RETRY_DELAY if retry else 0,
                              expected_status=task['status'])

    def _attention(self, run, reason):
        with store._transaction() as conn:
            if conn.execute("UPDATE team_runs SET status='attention',updated_at=? WHERE id=? AND status='running'",
                            (store._now(), run['id'])).rowcount:
                store._event(conn, run['team_id'], 'attention', reason[:1000])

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
            if now - run['updated_at'] >= ACK_TIMEOUT:
                self._attention(run, 'Лид не создал план. Проверьте сессию или добавьте задачи вручную.')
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
            if t['status'] == 'done' and team['auto_integrate'] and t['repos'] != '[]':
                if team['require_review'] and t['review_status'] != 'approved':
                    continue
                store.enqueue(t['id'], t['attempt'], run_id=run['id'])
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
