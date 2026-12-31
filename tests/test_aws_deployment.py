"""Local deployment contracts; no AWS credentials, network calls or host changes."""
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
import shlex
import subprocess
from pathlib import Path
import sys
import tarfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]/'infra/aws/scripts'
sys.path.insert(0, str(SCRIPTS))
import database_backup as backup
import deploy_release
import run_operation


class DeploymentTests(unittest.TestCase):
    def artifact(self, directory):
        root = Path(directory)
        commit = 'a'*40
        files = {'src/module.py': b'print("hello")\n'}
        manifest = {'source_commit': commit, 'python': '3.12', 'architecture': 'aarch64',
                    'files': {k: sha256(v).hexdigest() for k,v in files.items()}}
        files['MANIFEST.json'] = json.dumps(manifest, sort_keys=True, indent=2).encode()+b'\n'
        archive = root/'release.tar.gz'
        with tarfile.open(archive, 'w:gz') as stream:
            for name, data in files.items():
                info = tarfile.TarInfo(name); info.size=len(data)
                stream.addfile(info, io.BytesIO(data))
        return archive, sha256(archive.read_bytes()).hexdigest(), commit

    def test_release_hash_inventory_and_identity(self):
        with TemporaryDirectory() as d:
            archive, digest, commit = self.artifact(d)
            self.assertEqual(deploy_release.verify(archive, digest, commit)['source_commit'], commit)
            for bad_hash, bad_commit in [('0'*64, commit), (digest, 'b'*40)]:
                with self.assertRaises(ValueError):
                    deploy_release.verify(archive, bad_hash, bad_commit)

    def test_release_rejects_traversal_and_symlinks(self):
        with TemporaryDirectory() as d:
            archive = Path(d)/'evil.tar'
            for name, kind in [('../escape', tarfile.REGTYPE), ('link',tarfile.SYMTYPE)]:
                with tarfile.open(archive,'w') as stream:
                    entry=tarfile.TarInfo(name);entry.type=kind;entry.linkname='/etc/passwd'
                    stream.addfile(entry)
                with self.assertRaises(ValueError):
                    deploy_release.verify(archive,sha256(archive.read_bytes()).hexdigest(),'a'*40)

    def test_deployment_refuses_active_or_enabled_timers_before_any_write(self):
        with patch('deploy_release.os.geteuid',return_value=0),patch('deploy_release.platform.machine',return_value='aarch64'):
            with self.assertRaisesRegex(ValueError,'Pause collection'):
                deploy_release.deploy(Path('/missing'),'a'*64,'b'*40,
                    run_command=lambda *a,**kw:SimpleNamespace(returncode=0))
            with self.assertRaisesRegex(ValueError,'Disable timers'):
                deploy_release.deploy(Path('/missing'),'a'*64,'b'*40,
                    run_command=lambda args,**kw:SimpleNamespace(returncode=0 if args[1]=='is-enabled' else 3))

    def test_running_jobs_block_migration(self):
        """A running oneshot service is 'activating': `systemctl is-active` exits 3 for it, so its state has to be read."""
        script=(SCRIPTS/'migrate_local.sh').read_text()
        loop=script[script.index('for name in '):script.index('exec runuser')]
        for busy,timer,code in (('discover-probe','none',2),('collect','none',2),('none','auto-activate',2),('none','none',0)):
            fake=f"""systemctl() {{
              if [[ $1 == show ]]; then [[ ${{@: -1}} == jobwatch-{busy}.service ]] && echo activating || echo inactive
              else [[ ${{@: -1}} == jobwatch-{timer}.timer ]] || return 3; fi; }}\n"""
            result=subprocess.run(['bash','-euo','pipefail','-c',fake+loop],capture_output=True,text=True)
            self.assertEqual(result.returncode,code,result.stderr)

    def test_filesystem_deployment_replay_preserves_database_with_mocked_host_commands(self):
        with TemporaryDirectory() as d:
            archive,digest,commit=self.artifact(d)
            root=Path(d)/'host';(root/'etc/systemd/system').mkdir(parents=True)
            data=root/'var/lib/jobwatch-postgresql/pgdata/evidence'
            data.parent.mkdir(parents=True);data.write_bytes(b'immutable database evidence')
            commands=[]
            def run(args,**kwargs):
                commands.append(args)
                if args[0]=='systemctl':return SimpleNamespace(returncode=1 if args[1].startswith('is-') else 0,stdout='inactive\n')
                if args[:3]==['python3.12','-m','venv']:
                    venv=Path(args[3]);(venv/'bin').mkdir(parents=True)
                    (venv/'bin/jobwatch-pg-ops').write_text('fixture executable')
                return SimpleNamespace(returncode=0)
            with patch('deploy_release.os.geteuid',return_value=0),patch('deploy_release.platform.machine',return_value='aarch64'),redirect_stdout(io.StringIO()):
                deploy_release.deploy(archive,digest,commit,installation_root=root,run_command=run)
                first=list(commands);commands.clear()
                deploy_release.deploy(archive,digest,commit,installation_root=root,run_command=run)
            self.assertTrue(any(c[0]=='python3.12' for c in first))
            self.assertFalse(any(c[0]=='python3.12' for c in commands))
            self.assertFalse(any(c[0]=='systemctl' and c[1] in ('start','enable','restart')
                                 for c in first+commands))
            self.assertEqual((root/'opt/jobwatch/current').resolve(),root/'opt/jobwatch/releases'/commit)
            self.assertEqual(data.read_bytes(),b'immutable database evidence')
            failed=root.parent/'failed-host';(failed/'etc/systemd/system').mkdir(parents=True)
            def fail_install(args,**kwargs):
                if len(args)>1 and args[1]=='install':raise subprocess.CalledProcessError(1,args)
                return run(args,**kwargs)
            with patch('deploy_release.os.geteuid',return_value=0),patch('deploy_release.platform.machine',return_value='aarch64'):
                with self.assertRaises(subprocess.CalledProcessError):
                    deploy_release.deploy(archive,digest,commit,installation_root=failed,run_command=fail_install)
                with self.assertRaisesRegex(ValueError,'Incomplete'):
                    deploy_release.deploy(archive,digest,commit,installation_root=failed,run_command=run)

    def test_deployment_rejects_wrong_host_before_writes(self):
        with patch('deploy_release.os.geteuid',return_value=0),patch('deploy_release.platform.machine',return_value='x86_64'):
            with self.assertRaisesRegex(ValueError,'ARM64'):
                deploy_release.deploy(Path('/missing'),'a'*64,'b'*40)

    def test_s3_upload_requires_validated_checksum_and_version_without_read_permission(self):
        with TemporaryDirectory() as d:
            archive=Path(d)/'backup.dump';archive.write_bytes(b'PGDMP fixture')
            archive.with_suffix('.json').write_text('{"hash":"test"}')
            calls=[]
            def run(args,**kwargs):
                calls.append(args)
                return SimpleNamespace(returncode=0,stdout=json.dumps({'ChecksumSHA256':args[args.index('--checksum-sha256')+1],'VersionId':'fixture'}))
            result=backup.upload(archive,{'region':'eu-north-1','bucket':'fixture'},run_command=run)
            self.assertEqual(len(result),2)
            self.assertEqual(json.loads(archive.with_suffix('.json').read_text())['archive_object']['version_id'],'fixture')
            self.assertTrue(all(c[1:3]==['s3api','put-object'] and 'AES256' in c for c in calls))
            def missing_receipt(*args,**kwargs):return SimpleNamespace(returncode=0,stdout='{}')
            with self.assertRaises(backup.BackupError):
                backup.upload(archive,{'region':'eu-north-1','bucket':'fixture'},run_command=missing_receipt)

    def test_safe_summary_preserves_partial_failure_and_positive_only(self):
        with TemporaryDirectory() as d:
            config=Path(d)/'aws.json';config.write_text(json.dumps({'region':'eu-north-1','log_group':'test','log_stream':'operations'}))
            calls=[]
            def run(args,**kwargs):
                calls.append(args)
                if args[0]=='aws':return SimpleNamespace(returncode=1,stdout='',stderr='private-secret')
                data={'counts':{'published':1,'failed':1},'selected_sources':2,'positive_only':1,'absence_safe':0,
                      'sources':[{'source_id':1,'status':'published','coverage':'positive_only','vacancies':3,'notes':'private-note'}]}
                return SimpleNamespace(returncode=1,stdout=json.dumps(data),stderr='password=private-secret')
            output=io.StringIO()
            with redirect_stdout(output):
                code=run_operation.run('collect',config_path=config,run_command=run)
            self.assertEqual(code,1)
            rendered=output.getvalue()+json.dumps(calls)
            self.assertNotIn('private-secret',rendered);self.assertNotIn('private-note',rendered)
            self.assertEqual(json.loads(output.getvalue())['positive_only'],1)

    def test_summary_reports_failure_codes_and_never_other_error_text(self):
        with TemporaryDirectory() as d:
            config = Path(d) / 'aws.json'
            config.write_text(json.dumps({'region': 'eu-north-1', 'log_group': 'test', 'log_stream': 'operations'}))
            rows = [{'source_id': 1, 'status': 'failed', 'error': {'code': 'x', 'reason': 'rate_limited'}},
                    {'source_id': 2, 'status': 'failed', 'error': {'reason': 'Private text'}},
                    {'source_id': 3, 'status': 'failed', 'error': 'Private text'}]
            data = json.dumps({'sources': rows, 'failure_reasons': {'rate_limited': 1, 'Private text': 2}})
            output = io.StringIO()
            with redirect_stdout(output):
                run_operation.run('collect', config_path=config,
                                  run_command=lambda *a, **k: SimpleNamespace(returncode=1, stdout=data))
            summary = json.loads(output.getvalue())
            self.assertEqual(summary['failure_reasons'], {'rate_limited': 1})
            self.assertEqual([r.get('reason') for r in summary['sources']], ['rate_limited', None, None])
            self.assertNotIn('Private', output.getvalue())

    def test_candidate_only_captures_the_explicit_source_and_reports_numeric_budget(self):
        with TemporaryDirectory() as d:
            config = Path(d) / 'aws.json'
            config.write_text(json.dumps({'region': 'eu-north-1', 'log_group': 'test', 'log_stream': 'operations'}))
            calls = []

            def run(args, **kwargs):
                calls.append(args)
                return SimpleNamespace(returncode=0, stdout=json.dumps({
                    'request_attempts': 2, 'sources': [{'source_id': 7, 'request_attempts': 2,
                    'captured_bytes': 123, 'details': 'ignored'}]}))

            output = io.StringIO()
            with patch.dict('os.environ', JOBWATCH_CAPTURE_GREENHOUSE_SOURCE_ID='7'), redirect_stdout(output):
                self.assertEqual(run_operation.run('collect', config_path=config, run_command=run), 0)
            self.assertEqual(calls[0][-2:], ['--capture-greenhouse', '7'])
            summary = json.loads(output.getvalue())
            self.assertEqual(summary['request_attempts'], 2)
            self.assertEqual(summary['sources'][0]['captured_bytes'], 123)
            self.assertNotIn('ignored', output.getvalue())
            with patch.dict('os.environ', JOBWATCH_CAPTURE_GREENHOUSE_SOURCE_ID=''):
                with self.assertRaises(ValueError):
                    run_operation.run('collect', config_path=config, run_command=run)
            self.assertEqual(len(calls), 2)

    def test_worker_result_reports_every_outcome_and_only_confirmed_success_as_zero(self):
        unit = 'jobwatch-conditions.service'
        cases = ((unit, 'success', '0', 0), (unit, 'exit-code', '1', 1), (unit, 'oom-kill', 'KILL', 1),
                 (unit, 'timeout', 'TERM', 1), (unit, '', '', 1), (unit, 'success', '', 1),
                 ('jobwatch-workday-conditions.service', 'exit-code', '2', 2))
        with TemporaryDirectory() as d:
            config = Path(d) / 'aws.json'
            config.write_text(json.dumps({'region': 'eu-north-1', 'log_group': 'test', 'log_stream': 'operations'}))

            def report(environ, returncode=0):
                output = io.StringIO()
                with redirect_stdout(output), patch('sys.stderr', io.StringIO()):
                    code = run_operation.worker_result(environ, config_path=config,
                        run_command=lambda *a, **k: SimpleNamespace(returncode=returncode))
                return code, json.loads(output.getvalue())

            for name, result, status, expected in cases:
                with self.subTest(result=result, status=status):
                    code, summary = report({'MONITOR_UNIT': name, 'MONITOR_SERVICE_RESULT': result,
                                            'MONITOR_EXIT_STATUS': status})
                    self.assertEqual((code, summary['exit_code']), (0, expected))
                    self.assertEqual(summary['operation'], run_operation.WORKERS[name])
            self.assertEqual(report({'MONITOR_UNIT': unit, 'MONITOR_SERVICE_RESULT': 'success',
                                     'MONITOR_EXIT_STATUS': '0'}, returncode=1)[0], 1)
            with self.assertRaises(ValueError):
                run_operation.worker_result({'MONITOR_UNIT': 'other.service'}, config_path=config)

    def test_condition_workers_report_through_a_separate_unit_and_named_alarms(self):
        release = SCRIPTS.parents[2] / 'docs/ontology/releases/v0.1'
        alarms = (release / 'worker-alarms.tf').read_text()
        for unit, operation in run_operation.WORKERS.items():
            text = (release / 'systemd' / unit).read_text()
            # One unit for both outcomes would receive no result variables from systemd.
            for outcome, reporter in (('OnSuccess', 'succeeded'), ('OnFailure', 'failed')):
                self.assertIn(f'{outcome}=jobwatch-worker-{reporter}@%N.service\n', text)
                self.assertIn('run_operation.py worker-result\n',
                              (release / f'systemd/jobwatch-worker-{reporter}@.service').read_text())
            self.assertIn('RestrictAddressFamilies=AF_UNIX\n', text)
            self.assertRegex(alarms, rf'{operation} += "')
        first, second = ((release / 'systemd/jobwatch-collect.service.d' / name).read_text()
                         for name in ('ontology.conf', 'sponsorship.conf'))
        self.assertNotIn('jobwatch-workday-conditions', first)
        for outcome in ('OnSuccess', 'OnFailure'):
            self.assertIn(outcome + '=jobwatch-conditions.service\n', first)
            self.assertIn(outcome + '=jobwatch-workday-conditions.service\n', second)

    def test_timer_and_host_scripts_have_no_automatic_cutover(self):
        root=SCRIPTS.parent
        deploy=(SCRIPTS/'deploy_release.py').read_text()
        self.assertNotIn("['systemctl', 'enable'",deploy)
        self.assertNotIn("['systemctl', 'start'",deploy)
        host=(SCRIPTS/'bootstrap_host.sh').read_text()
        self.assertIn("listen_addresses = '127.0.0.1'",host)
        self.assertIn('create_main_cluster = false',host)
        self.assertIn('RequiresMountsFor=/var/lib/jobwatch-postgresql',host)
        self.assertIn('Nonempty uninitialized PGDATA',host)
        collect=(root/'systemd/jobwatch-collect.service').read_text()
        self.assertIn('User=jobwatch-collector',collect)
        self.assertIn('Restart=on-failure',collect)
        self.assertNotIn('migrate',collect)
        self.assertNotIn('git ',collect)
        for name, variable, role in (
            ('jobwatch-collect.service','JOBWATCH_DATABASE_URL','jobwatch_collector'),
            ('jobwatch-discover-refresh.service','JOBWATCH_DATABASE_URL','jobwatch_collector'),
            ('jobwatch-discover-probe.service','JOBWATCH_DATABASE_URL','jobwatch_collector'),
            ('jobwatch-auto-stage.service','JOBWATCH_DATABASE_URL','jobwatch_owner'),
            ('jobwatch-auto-validate.service','JOBWATCH_DATABASE_URL','jobwatch_collector'),
            ('jobwatch-auto-activate.service','JOBWATCH_DATABASE_URL','jobwatch_owner'),
            ('jobwatch-backup.service','JOBWATCH_MIGRATION_DATABASE_URL','jobwatch_migrator')):
            lines=(root/'systemd'/name).read_text().splitlines()
            line=next(v for v in lines if v.startswith('Environment=') and variable in v)
            assignments=dict(v.split('=',1) for v in shlex.split(line[len('Environment='):]))
            self.assertEqual(assignments[variable],f'host=/run/jobwatch-postgresql dbname=jobwatch user={role}')

    def test_discovery_operations_allowlist_counters_and_omit_private_text(self):
        with TemporaryDirectory() as d:
            config=Path(d)/'aws.json';config.write_text(json.dumps({'region':'eu-north-1','log_group':'test','log_stream':'operations'}))
            for op in ('discover-refresh', 'discover-probe'):
                def run(args,**kwargs):
                    if args[0]=='aws':return SimpleNamespace(returncode=0,stdout='',stderr='')
                    payload={'boards_probed':40,'candidates_inserted':3,'candidates_updated':1,
                             'priority_vacancies':1,'review_vacancies':3,'requests_made':55,'bytes_read':123456,
                             'status_counts':{'active_uk_relevant':2},'identity_checks':{'verified_official_link':1},
                             'halted_reason':None,'directories':{'greenhouse':{'total':10,'inserted':2,'sha256':'secret-ignored'}},
                             'extra_untrusted':'https://secret.example/token'}
                    return SimpleNamespace(returncode=0,stdout=json.dumps(payload),stderr='dsn=secret')
                output=io.StringIO()
                with redirect_stdout(output):
                    self.assertEqual(run_operation.run(op,config_path=config,run_command=run),0)
                text=output.getvalue()
                self.assertNotIn('secret',text)
                parsed=json.loads(text)
                self.assertEqual(parsed['operation'],op)
                self.assertEqual(parsed['boards_probed'],40)


if __name__=='__main__':unittest.main()
