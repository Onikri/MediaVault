"""Exercise deployment orchestration with a real private-data backup and fake Docker."""
import contextlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPT=Path(__file__).resolve().parents[1]/'deploy/oracle/update-existing.sh'
REVISION='a'*40


class ExistingUpdateTests(unittest.TestCase):
    def exercise(self,root,*,active=False,health_failure=False,resume_active=False,image_revision=None,prepare=None,on_stop=None,large=None):
        work=root/'legacy/media-vault/deploy/oracle';data=work/'data';data.mkdir(parents=True)
        for name,value in [('.env','private-fixture'),('compose.yaml','services: {}'),('release-v51.yaml','services: {}'),('Caddyfile','fixture')]:
            (work/name).write_text(value)
        (data/'service.key').write_bytes(b'private-fixture-key')
        with contextlib.closing(sqlite3.connect(data/'tasks.sqlite')) as db,db:
            db.executescript('CREATE TABLE tasks (id TEXT,status TEXT,data BLOB); CREATE TABLE settings (name TEXT,value BLOB);')
            db.execute('INSERT INTO tasks VALUES (?,?,?)',('task-fixture','running' if active else 'done',b'encrypted-task-fixture'))
            db.execute('INSERT INTO settings VALUES (?,?)',('oauth-fixture',b'encrypted-fixture'))
        if prepare:prepare(data)
        files=[str(work/'compose.yaml'),str(work/'release-v51.yaml')]
        old={'Id':'old','Image':'sha256:old','Config':{'Labels':{
            'com.docker.compose.service':'importer','com.docker.compose.project':'oracle',
            'com.docker.compose.project.working_dir':str(work),
            'com.docker.compose.project.config_files':','.join(files)}},
            'Mounts':[{'Destination':'/data','Source':str(data),'Type':'bind'}]}
        calls=[]
        def output(args,**kwargs):
            calls.append(args)
            if args==['docker','ps','-q']:return 'old'
            if args[:2]==['docker','inspect']:return json.dumps([old])
            if args[:2]==['docker','run']:return '7'
            if args[0]=='git':
                if 'get-url' in args:return 'https://github.com/Onikri/MediaVault.git'
                if 'status' in args:return ''
                if 'rev-parse' in args:return REVISION
            if args[:3]==['docker','exec','old']:return json.dumps({'application':'MediaVault','version':5,'oauthConfigured':True})
            if args[:2]==['docker','compose']:
                if 'ps' in args:return 'new'
                if 'exec' in args:
                    if not any('release-'+REVISION[:12] in arg for arg in args):return json.dumps({'application':'MediaVault','version':5,'oauthConfigured':True})
                    if health_failure:raise subprocess.CalledProcessError(1,args)
                    return json.dumps({'application':'MediaVault','version':7,'voiceDiscovery':True,'sourceQualities':True,'oauthConfigured':True})
            raise AssertionError(args)
        def run(args,**kwargs):
            calls.append(args)
            if on_stop and args[:2]==['docker','compose'] and 'stop' in args:on_stop()
            if args[:3]==['docker','image','inspect']:
                return subprocess.CompletedProcess(args,0 if image_revision else 1,stdout=image_revision or '',stderr='')
            return subprocess.CompletedProcess(args,0)
        code=SCRIPT.read_text().split("python3 - \"$@\" <<'PY'\n",1)[1].rsplit('\nPY',1)[0]
        # Relocate only host deployment directories into this isolated fixture.
        code=code.replace("'/opt/mediavault-releases'",repr(str(root/'releases'))).replace("'/opt/mediavault-backups'",repr(str(root/'backups'))).replace("'/var/tmp/mediavault-update-'",repr(str(root/'update-')))
        if large is not None:code=code.replace('LARGE=256*1024**2','LARGE='+str(large)).replace("ram=Path('/dev/shm')","ram=Path("+repr(str(root/'ram'))+")")
        try:
            with patch.object(sys,'argv',['update',REVISION,*(['--resume-active-jobs'] if resume_active else [])]),patch('subprocess.check_output',side_effect=output),patch('subprocess.run',side_effect=run),patch('time.sleep'),contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                exec(compile(code,str(SCRIPT),'exec'),{})
        except BaseException as error:return work,data,files,calls,error
        return work,data,files,calls,None

    def test_nested_legacy_compose_retains_all_overrides_and_private_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);work,data,files,calls,error=self.exercise(root)
            self.assertIsNone(error)
            up=next(c for c in calls if c[:2]==['docker','compose'] and 'up' in c)
            self.assertIn('--no-build',up);self.assertIn('--no-deps',up)
            for file in files:self.assertIn(file,up)
            self.assertIn(str(work/('release-'+REVISION[:12]+'.yaml')),up)
            self.assertEqual((work/'.env').read_text(),'private-fixture')
            self.assertEqual((data/'service.key').read_bytes(),b'private-fixture-key')

    def test_explicit_resume_validates_preserved_payloads_with_worker_disabled_first(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);work,data,files,calls,error=self.exercise(root,active=True,resume_active=True)
            self.assertIsNone(error)
            ups=[c for c in calls if c[:2]==['docker','compose'] and 'up' in c]
            maintenance=str(work/('maintenance-'+REVISION[:12]+'.yaml'))
            self.assertEqual(len(ups),2)
            self.assertIn(maintenance,ups[0]);self.assertNotIn(maintenance,ups[1])
            with contextlib.closing(sqlite3.connect(data/'tasks.sqlite')) as db,db:
                self.assertEqual(db.execute('SELECT status FROM tasks').fetchone()[0],'running')
            archive=next((root/'backups').glob('*/private-data.tar.gz'))
            if os.name!='nt':self.assertEqual(archive.stat().st_mode&0o777,0o600)
            with tarfile.open(archive) as saved:
                self.assertEqual(saved.extractfile('data/service.key').read(),b'private-fixture-key')
                self.assertIn('data/tasks.sqlite',saved.getnames())
            self.assertFalse(any(c[0]=='git' and str(root/'legacy') in ' '.join(c) for c in calls))

    def test_active_import_refuses_build_stop_and_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            *_,calls,error=self.exercise(Path(directory),active=True)
            self.assertIsInstance(error,SystemExit)
            self.assertFalse(any('build' in c or 'stop' in c or 'up' in c for c in calls))

    def test_exact_release_image_is_reused_without_rebuilding(self):
        with tempfile.TemporaryDirectory() as directory:
            *_,calls,error=self.exercise(Path(directory),image_revision=REVISION)
            self.assertIsNone(error)
            self.assertTrue(any(c[:3]==['docker','image','inspect'] for c in calls))
            self.assertFalse(any(c[:2]==['docker','build'] for c in calls))
            self.assertTrue(any(c[:2]==['docker','run'] for c in calls),'The reused image is still checked before deployment')

    def test_an_image_from_another_revision_is_not_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            *_,calls,error=self.exercise(Path(directory),image_revision='b'*40)
            self.assertIsNone(error)
            self.assertTrue(any(c[:2]==['docker','build'] for c in calls))

    def test_failed_health_restores_original_compose_without_new_override(self):
        with tempfile.TemporaryDirectory() as directory:
            work,data,files,calls,error=self.exercise(Path(directory),health_failure=True)
            self.assertIsInstance(error,RuntimeError)
            ups=[c for c in calls if c[:2]==['docker','compose'] and 'up' in c]
            self.assertEqual(len(ups),2)
            for file in files:self.assertIn(file,ups[-1])
            self.assertNotIn(str(work/('release-'+REVISION[:12]+'.yaml')),ups[-1])
            self.assertEqual((data/'service.key').read_bytes(),b'private-fixture-key')

    def test_backup_leaves_caches_out_and_copies_large_databases_while_stopped(self):
        def prepare(data):
            for relative in ['.codex-local/alloha-delivery/segments/a.ts','.codex-local/alloha-delivery/vod/b.mp4','temporary/c.part',
                             '.codex-local/export-browser/owner/Default/Cache/d','catalogue-maintenance/hc-html-cache/e.html']:
                (data/relative).parent.mkdir(parents=True,exist_ok=True);(data/relative).write_bytes(b'cache-fixture')
            profile=data/'.codex-local/alloha-delivery/profiles/one/Cookies';profile.parent.mkdir(parents=True);profile.write_bytes(b'cookie-fixture')
            with contextlib.closing(sqlite3.connect(data/'manga-discovery.sqlite')) as db,db:
                db.execute('CREATE TABLE titles (id TEXT)');db.executemany('INSERT INTO titles VALUES (?)',[('t'*40+str(i),) for i in range(400)])
            with contextlib.closing(sqlite3.connect(data/'places.sqlite')) as db,db:db.execute('CREATE TABLE places (owner TEXT)')
        seen={}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'ram').mkdir()
            def on_stop():
                backups=list((root/'backups').glob('*'));seen['files']=bool(list(backups[0].glob('private-files.tar.gz')));seen['databases']=bool(list(backups[0].glob('private-databases.tar.gz')))
            work,data,files,calls,error=self.exercise(root,prepare=prepare,on_stop=on_stop,large=20000)
            self.assertIsNone(error)
            self.assertEqual(seen,{'files':True,'databases':False},'ordinary files are archived before the stop, large databases after it')
            folder=next((root/'backups').glob('*'))
            with tarfile.open(folder/'private-files.tar.gz') as saved:
                names=saved.getnames()
                self.assertIn('data/.codex-local/alloha-delivery/profiles/one/Cookies',names)
                self.assertFalse([n for n in names if 'cache-fixture' in n or n.endswith(('a.ts','b.mp4','c.part','/Cache/d','e.html'))],names)
                self.assertFalse([n for n in names if n.endswith('.sqlite')],names)
            with tarfile.open(folder/'private-data.tar.gz') as saved:
                names=saved.getnames()
                self.assertIn('data/tasks.sqlite',names);self.assertIn('data/places.sqlite',names);self.assertIn('data/service.key',names)
                self.assertNotIn('data/manga-discovery.sqlite',names)
                self.assertTrue(any(n.startswith('configuration/') and n.endswith('.env') for n in names))
            with tarfile.open(folder/'private-databases.tar.gz') as saved:
                self.assertEqual(saved.getnames(),['data/manga-discovery.sqlite'])
                self.assertEqual(saved.extractfile('data/manga-discovery.sqlite').read(),(data/'manga-discovery.sqlite').read_bytes())
            self.assertEqual(list((root/'ram').iterdir()),[],'the RAM copy is removed')

    def test_large_wal_database_is_streamed_consistently_while_it_is_written(self):
        """Pairs written in one transaction stay paired although commits and
        checkpoints continue throughout the copy."""
        done=threading.Event();written=[];threads=[]
        def writer(path):
            with contextlib.closing(sqlite3.connect(path,timeout=30)) as db:
                db.execute('PRAGMA wal_autocheckpoint=20');number=0
                while not done.is_set():
                    number+=1
                    with db:
                        db.execute('UPDATE state SET value=?',(number,))
                        db.execute('INSERT INTO left_rows VALUES (?,?)',(number,'x'*700));db.execute('INSERT INTO right_rows VALUES (?,?)',(number,'y'*700))
                        db.execute('UPDATE titles SET id=? WHERE rowid=?',('u'*40+str(number),number%4000+1))
                    if number%40==0:db.execute('PRAGMA wal_checkpoint(PASSIVE)').fetchone()
                    written.append(number)
        def prepare(data):
            path=data/'manga-discovery.sqlite'
            with contextlib.closing(sqlite3.connect(path)) as db:
                db.execute('PRAGMA journal_mode=WAL')
                db.executescript('CREATE TABLE titles (id TEXT);CREATE TABLE state (value INTEGER);INSERT INTO state VALUES (0);CREATE TABLE left_rows (id INTEGER,body TEXT);CREATE TABLE right_rows (id INTEGER,body TEXT);')
                with db:db.executemany('INSERT INTO titles VALUES (?)',[('t'*400+str(i),) for i in range(20000)])
            thread=threading.Thread(target=writer,args=(path,));threads.append(thread);thread.start()
            while len(written)<50:time.sleep(.01)
        seen={}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'ram').mkdir()
            def on_stop():
                seen['archived']=bool(list(root.glob('backups/*/private-databases-online.tar.gz')))
                done.set();threads[0].join()
            try:work,data,files,calls,error=self.exercise(root,prepare=prepare,on_stop=on_stop,large=20000)
            finally:
                done.set();threads[0].join()
            self.assertIsNone(error)
            self.assertEqual(seen,{'archived':True},'the snapshot is archived before the importer stops')
            folder=next((root/'backups').glob('*'))
            self.assertFalse((folder/'private-databases.tar.gz').exists())
            self.assertEqual(list((root/'ram').iterdir()),[],'no uncompressed copy is left')
            restored=root/'restored';restored.mkdir()
            with tarfile.open(folder/'private-databases-online.tar.gz') as saved:
                self.assertEqual(saved.getnames(),['data/manga-discovery.sqlite','data/manga-discovery.sqlite-wal'])
                for name in saved.getnames():(restored/Path(name).name).write_bytes(saved.extractfile(name).read())
            with contextlib.closing(sqlite3.connect(restored/'manga-discovery.sqlite')) as db:
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
                self.assertEqual(db.execute('SELECT COUNT(*) FROM titles').fetchone()[0],20000)
                state=db.execute('SELECT value FROM state').fetchone()[0]
                self.assertGreaterEqual(state,50)
                for table in ('left_rows','right_rows'):
                    self.assertEqual(db.execute(f'SELECT COUNT(*),MAX(id) FROM {table}').fetchone(),(state,state))

    def test_a_backup_that_would_fill_the_disk_stops_nothing(self):
        def prepare(data):
            with contextlib.closing(sqlite3.connect(data/'manga-discovery.sqlite')) as db:
                db.execute('PRAGMA journal_mode=WAL');db.execute('CREATE TABLE titles (id TEXT)')
                with db:db.executemany('INSERT INTO titles VALUES (?)',[('t'*400+str(i),) for i in range(400)])
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'ram').mkdir()
            with patch('shutil.disk_usage',return_value=SimpleNamespace(total=10**12,used=0,free=2*1024**3)):
                work,data,files,calls,error=self.exercise(root,prepare=prepare,large=20000)
            self.assertIsInstance(error,RuntimeError)
            self.assertFalse(any('stop' in c or 'up' in c for c in calls))
            self.assertEqual(list(root.glob('backups/*/private-databases-online.tar.gz')),[])
            self.assertEqual(list(work.glob('release-'+REVISION[:12]+'.yaml')),[],'a retry is not blocked by a leftover override')
