import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import closing
from unittest import mock

from sessions import api

store = api.orchestrator
runtime = api.team_runtime
ROOT = pathlib.Path(__file__).resolve().parents[1]


class TeamRuntimeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.repo = self.root / 'demo'
        self.repo.mkdir()
        self.git(self.repo, 'init', '-b', 'main')
        self.git(self.repo, 'config', 'user.email', 'agent@example.test')
        self.git(self.repo, 'config', 'user.name', 'AgentPort')
        self.git(self.repo, 'commit', '--allow-empty', '-m', 'base')
        self.enterContext(mock.patch.multiple(store, DB_PATH=str(self.root / 'state.db'),
                                             WORK_ROOT=str(self.root / 'work'), PROJECTS_DIR=str(self.root)))
        self.team = store.create_team('demo', 'demo', goal='Build API')['id']
        self.member = store.change_member(self.team, {'name': 'Alice', 'tool': 'codex', 'role': 'dev',
                                                      'instructions': 'Check contracts'})
        self.host = mock.Mock()
        self.host.snapshot.return_value = {}
        self.host.allocate.side_effect = lambda tool: tool
        self.host.available.return_value = True
        self.scheduler = runtime.Scheduler(self.host)

    def git(self, repo, *args):
        return subprocess.run(['git', '-C', repo, *args], check=True, capture_output=True, timeout=10)

    def task(self, title, **kwargs):
        return store.create_task(self.team, title, **kwargs)['id']

    def finish(self, tid, name):
        t = store.get_task(tid)
        store.accept_task(tid, t['attempt'])
        path = pathlib.Path(store.workspaces_for_task(tid)[0]['path'])
        (path / name).write_text(name)
        self.git(path, 'add', name)
        self.git(path, 'commit', '-m', name)
        store.complete_task(tid, summary='added ' + name)

    def test_priority_pause_and_join_inherit_both_git_results(self):
        first = self.task('A', priority=2, role='dev', write_scopes=['demo:a'])
        second = self.task('B', priority=0, role='dev', write_scopes=['demo:b'])
        child = self.task('join', depends_on=[first, second], write_scopes=['demo:c'])
        with self.assertRaisesRegex(ValueError, 'blocked'):
            store.assign_task(child, 'codex')
        store.control_run(self.team, 'run')
        self.scheduler.tick()
        self.assertEqual(store.get_task(first)['status'], 'queued')
        self.assertEqual(store.get_task(second)['member_id'], self.member['id'])
        with self.assertRaises(ValueError):
            store.change_member(self.team, self.member, remove=True)
        store.control_run(self.team, 'pause')
        self.finish(second, 'b')
        self.scheduler.tick()
        self.assertEqual(store.get_task(child)['blocked_by'], [first])
        self.assertEqual(store.get_task(first)['status'], 'queued')
        store.control_run(self.team, 'resume')
        self.scheduler.tick()
        self.finish(first, 'a')
        self.scheduler.tick()
        repo = pathlib.Path(store.workspaces_for_task(child)[0]['path'])
        self.assertEqual((repo / 'a').read_text() + (repo / 'b').read_text(), 'ab')
        self.assertFalse((self.repo / 'a').exists())
        brief = (repo.parents[1] / 'TASK.md').read_text()
        self.assertIn('Check contracts', brief)
        self.assertIn('added a', brief)
        self.finish(child, 'c')
        self.scheduler.tick()
        self.assertEqual(store.latest_run(self.team)['status'], 'completed')
        self.assertEqual(store.members(self.team)[0]['state'], 'idle')

    def test_rejected_review_pauses_auto_integration(self):
        store.update_team(self.team, require_review=True, auto_integrate=True)
        tid = self.task('reviewed')
        store.control_run(self.team, 'run')
        self.scheduler.tick()
        self.finish(tid, 'reviewed')
        task = store.get_task(tid)
        store.review_task(tid, 'rejected', 'fix it', task['attempt'], 'qa')
        self.scheduler.tick()
        self.assertEqual(store.latest_run(self.team)['status'], 'attention')

    def test_human_review_waits_for_human_decision(self):
        store.update_team(self.team, require_review=True, human_review=True)
        tid = self.task('human-review')
        store.control_run(self.team, 'run')
        self.scheduler.tick()
        self.finish(tid, 'human')
        self.scheduler.tick()
        task = store.get_task(tid)
        self.assertEqual(task['status'], 'done')
        self.assertEqual(task['review_status'], 'pending')
        self.assertEqual(task['reviewer_id'], '')
        store.review_task(tid, 'approved', 'человек одобрил', task['attempt'], 'human')
        self.scheduler.tick()
        self.assertEqual(store.get_task(tid)['review_status'], 'approved')
        self.assertEqual(store.latest_run(self.team)['status'], 'completed')

    def test_role_capacity_and_failure_block_dependents(self):
        other = store.create_team('other', 'demo')['id']
        dev = self.task('dev', role='DEV', write_scopes=['demo:api/**'])
        with self.assertRaises(ValueError):
            store.create_task(other, 'external', depends_on=[dev])
        with self.assertRaises(ValueError):
            self.task('unknown', depends_on=['tk-missing'])
        qa = self.task('qa', role='qa', write_scopes=['demo:tests/**'])
        child = self.task('dependent', depends_on=[dev])
        store.change_member(self.team, {'name': 'Bob', 'tool': 'omp', 'role': 'qa'})
        store.update_team(self.team, max_parallel=1)
        store.control_run(self.team, 'run')
        self.scheduler.tick()
        self.assertEqual(store.get_task(dev)['status'], 'claimed')
        with self.assertRaisesRegex(ValueError, 'parallel'):
            store.assign_task(qa, 'omp')
        store.update_team(self.team, max_parallel=2)
        self.scheduler.tick()
        self.assertEqual(store.get_task(qa)['owner_session'], 'omp')
        store.complete_task(dev, 'failed', 'cannot build')
        store.complete_task(qa, 'failed', 'cannot test')
        self.scheduler.tick()
        self.assertEqual(store.latest_run(self.team)['status'], 'attention')
        self.assertEqual(store.get_task(child)['blocked_by'], [dev])

    def test_disabled_then_enabled_member(self):
        store.change_member(self.team, {'id': self.member['id'], 'enabled': False})
        tid = self.task('wait')
        store.control_run(self.team, 'run')
        self.scheduler.tick()
        self.assertEqual(store.latest_run(self.team)['status'], 'attention')
        store.change_member(self.team, {'id': self.member['id'], 'enabled': True})
        store.control_run(self.team, 'resume')
        self.scheduler.tick()
        self.assertEqual(store.get_task(tid)['status'], 'claimed')

    def test_task_budget_stops_worker(self):
        tid = self.task('budget')
        store.update_team(self.team, budget_seconds=10)
        store.control_run(self.team, 'run')
        self.scheduler.tick()
        task = store.get_task(tid)
        store.accept_task(tid, task['attempt'])
        task = store.get_task(tid)
        self.host.snapshot.return_value = {
            'codex': {'role': 'worker', 'state': 'working', 'activity': 0,
                      'team': self.team, 'task': tid, 'attempt': task['attempt']},
        }
        self.scheduler.tick(task['started_at'] + 10)
        failed = store.get_task(tid)
        self.assertEqual(failed['status'], 'failed')
        self.assertIn('лимит времени', failed['result'])
        self.host.stop_worker.assert_called_once_with(mock.ANY)

    def test_task_lease_expiry_stops_worker(self):
        tid = self.task('lease')
        store.control_run(self.team, 'run')
        self.scheduler.tick()
        task = store.get_task(tid)
        store.accept_task(tid, task['attempt'])
        task = store.get_task(tid)
        self.host.snapshot.return_value = {
            'codex': {'role': 'worker', 'state': 'working', 'activity': 0,
                      'team': self.team, 'task': tid, 'attempt': task['attempt']},
        }
        self.scheduler.tick(task['lease_until'] + 1)
        failed = store.get_task(tid)
        self.assertEqual(failed['status'], 'failed')
        self.assertIn('lease', failed['result'])
        self.host.stop_worker.assert_called_once_with(mock.ANY)

    def test_run_budget_marks_attempt_failed_and_stops_worker(self):
        tid = self.task('run-budget')
        store.update_team(self.team, run_budget_seconds=1)
        store.control_run(self.team, 'run')
        task = store.assign_task(tid, 'codex')[0]
        run = store.latest_run(self.team)
        self.scheduler._expire_run(run)
        task = store.get_task(tid)
        self.assertEqual(task['status'], 'failed')
        self.assertEqual(task['result'], 'Превышен лимит времени запуска')
        rows = store.task_attempts(tid)
        self.assertEqual(rows[-1]['status'], 'failed')
        self.assertEqual(rows[-1]['stop_reason'], 'Превышен лимит времени запуска')
        self.host.stop_worker.assert_called_once_with(mock.ANY)

    def test_lost_worker_retries_once_and_ignores_stale_attempt(self):
        tid = self.task('lost')
        store.control_run(self.team, 'run')
        self.scheduler.tick()
        store.accept_task(tid, 1)
        self.scheduler.tick(100)
        self.scheduler.tick(100 + runtime.EXIT_GRACE)
        self.assertEqual(store.get_task(tid)['status'], 'failed')
        self.scheduler.tick(200)
        self.scheduler.tick(201)
        self.assertEqual(store.get_task(tid)['attempt'], 2)
        with self.assertRaises(ValueError):
            store.complete_task(tid, 'failed', attempt=1)
        self.scheduler.tick(300)
        self.scheduler.tick(300 + runtime.EXIT_GRACE)
        self.assertEqual(store.latest_run(self.team)['status'], 'attention')
        self.assertEqual(self.host.launch.call_count, 2)

    def test_waiting_worker_not_killed_and_lead_receives_events_once(self):
        tid = self.task('help')
        store.set_lead(self.team, 'omp', 'omp')
        store.control_run(self.team, 'run')
        self.scheduler.tick()
        self.host.start_lead.assert_called_once()
        store.accept_task(tid, 1)
        store.message(self.team, 'Which API?', kind='ask', task_id=tid, attempt=1)
        self.host.snapshot.return_value = {
            'omp': {'role': 'lead', 'state': 'working', 'team': self.team},
            'codex': {'role': 'worker', 'state': 'waiting', 'activity': 0, 'team': self.team, 'task': tid, 'attempt': 1},
        }
        self.scheduler.tick()
        self.host.notify_lead.assert_not_called()
        self.host.snapshot.return_value['omp']['state'] = 'done'
        self.scheduler.tick()
        self.host.snapshot.return_value['codex']['state'] = 'working'
        runtime.Scheduler(self.host).tick()
        self.host.notify_lead.assert_called_once()
        self.assertEqual(store.get_task(tid)['status'], 'working')
        self.assertEqual(store.get_task(tid)['progress'], 'Which API?')

    def test_late_acceptance_is_rejected(self):
        tid = self.task('timeout')
        task, _, _ = store.assign_task(tid, 'codex')
        self.host.snapshot.return_value = {'codex': {'role': 'worker', 'team': self.team, 'task': tid, 'attempt': 1}}
        self.scheduler.tick(task['updated_at'] + runtime.ACK_TIMEOUT)
        with self.assertRaises(ValueError):
            store.accept_task(tid, 1)
        self.assertEqual(store.get_task(tid)['status'], 'failed')

    def test_integration_restart_and_changed_commits(self):
        tid = self.task('changes')
        store.assign_task(tid, 'codex')
        self.finish(tid, 'one')
        repo = store.workspaces_for_task(tid)[0]['path']
        self.git(repo, 'commit', '--allow-empty', '-m', 'changed')
        with self.assertRaisesRegex(ValueError, 'commits changed'):
            store.enqueue(tid)
        store.reopen_task(tid)
        store.assign_task(tid, 'codex')
        self.finish(tid, 'two')
        with mock.patch.object(store, '_ensure_worker') as start:
            store.enqueue(tid)
            start.reset_mock()
            store.resume_integrations()
            start.assert_called_once()
        with closing(store.db()) as conn, conn:
            conn.execute("UPDATE integration_queue SET status='running' WHERE task_id=?", (tid,))
        store.resume_integrations()
        self.assertEqual(store.get_task(tid)['status'], 'failed')
        self.assertIn('прервана', store.integration_queue()[0]['log'])

    @unittest.skipUnless(all(shutil.which(x) for x in ('tmux', 'curl', 'jq')), 'needs tmux, jq and curl')
    def test_real_tmux_worker_and_http_cli_without_browser(self):
        # Локальная программа вместо оплачиваемой модели: принимает реальный prompt,
        # выполняет Git и все переходы через штатный CLI и HTTP-сервер.
        socket = str(self.root / 'tmux.sock')

        def isolated_tmux(*args):
            return subprocess.run(['tmux', '-S', socket, '-f', '/dev/null', *args], text=True,
                                  capture_output=True, timeout=8, env=env)

        env = {**os.environ, 'AGENTPORT_STATE': str(self.root / 'sessions.json'), 'NO_PROXY': '*'}
        for name in ('AGENTPORT_TASK_ID', 'AGENTPORT_TEAM_ROLE', 'AGENTPORT_TASK_ATTEMPT'):
            env.pop(name, None)
        env.pop('TMUX', None)
        env.pop('TMUX_PANE', None)
        self.enterContext(mock.patch.object(api, 'tmux', isolated_tmux))
        self.addCleanup(isolated_tmux, 'kill-server')
        server = self.enterContext(api.ThreadingHTTPServer(('127.0.0.1', 0), api.Handler))
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .02}, daemon=True).start()
        self.addCleanup(server.shutdown)
        env['AGENTPORT_API'] = f'http://127.0.0.1:{server.server_port}/api/sessions'
        cli = ROOT / 'bin/agentport'
        program = self.root / 'worker'
        program.write_text(f'''#!/bin/bash
set -euo pipefail
exec 2>worker.err
IFS= read -r prompt
[[ $prompt == *"agentport task accept $AGENTPORT_TASK_ID"* && $AGENTPORT_TEAM_ROLE == worker ]]
[[ -f TASK.md && $PWD == "$AGENTPORT_WORKSPACE" ]]
"{cli}" task accept "$AGENTPORT_TASK_ID"
"{cli}" task progress "$AGENTPORT_TASK_ID" --message 'checking'
printf 'ok' > demo/demo/finished
git -C demo/demo add finished
git -C demo/demo commit -m finish
printf 'verified' > RESULT.md
"{cli}" task done "$AGENTPORT_TASK_ID"
''')
        program.chmod(0o700)
        self.enterContext(mock.patch.dict(api.BINARIES, {'localworker': str(program)}))
        store.change_member(self.team, {'id': self.member['id'], 'tool': 'localworker'})
        tid = self.task('finish')
        subprocess.run([cli, 'team', 'run', self.team], env=env, check=True, capture_output=True, timeout=5)
        events = api.queue.Queue()
        with api.EVENT_LOCK:
            api.EVENT_SUBSCRIBERS.append(events)
        self.addCleanup(api.EVENT_SUBSCRIBERS.remove, events)
        scheduler = runtime.Scheduler(api.TeamRuntime())
        scheduler.tick()
        task = store.get_task(tid)
        self.assertIn(task['status'], ('claimed', 'working', 'done'), store.events(self.team))
        root = pathlib.Path(store._workspace_dir(task))
        try:
            while events.get(timeout=15).get('status') != 'done':
                pass
        except api.queue.Empty:
            error_log = root / 'worker.err'
            self.fail(str(store.get_task(tid)) + (error_log.read_text() if error_log.exists() else 'no worker process'))
        deadline = time.monotonic() + 15
        data = {}
        while time.monotonic() < deadline:
            scheduler.tick()
            data = json.loads(subprocess.check_output([cli, 'team', 'show', self.team], env=env, timeout=5))
            if data['run']['status'] == 'completed':
                break
            time.sleep(.05)
        self.assertEqual(data['run']['status'], 'completed')
        self.assertEqual(data['tasks'][0]['result'], 'verified')
        self.assertEqual(data['tasks'][0]['progress'], 'checking')
        self.assertEqual((root / 'demo/demo/finished').read_text(), 'ok')

    def test_auto_prune_stale_worktrees(self):
        tid = self.task('stale-wt')
        store.assign_task(tid, 'codex')
        self.finish(tid, 'done-work')
        self.assertEqual(len(store.worktrees_for_team(self.team)), 1)
        wt_path = pathlib.Path(store.workspaces_for_task(tid)[0]['path'])
        self.assertTrue(wt_path.exists())

        now = store._now()
        # Пока срок TASK_WORKTREE_RETAIN_SECONDS не истёк, worktree сохраняется.
        self.scheduler.tick(now=now + store.TASK_WORKTREE_RETAIN_SECONDS - 10)
        self.assertEqual(len(store.worktrees_for_team(self.team)), 1)
        self.assertTrue(wt_path.exists())

        # После истечения срока worktree автоматически удаляется через prune_task.
        self.scheduler.tick(now=now + store.TASK_WORKTREE_RETAIN_SECONDS + 10)
        self.assertEqual(store.worktrees_for_team(self.team), [])
        self.assertFalse(wt_path.exists())
        self.assertTrue(any(e['kind'] == 'pruned' and e['task_id'] == tid for e in store.events(self.team)))
