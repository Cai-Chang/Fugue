"""Restore backed-up V0.1.0 source; retain current database, files and models."""
import argparse,hashlib,json,os,shutil,sqlite3,subprocess,time,uuid
from pathlib import Path

def verify_backup(backup):
    manifest=json.loads((backup/'source-manifest.json').read_text())
    for name,digest in manifest.items():
        p=(backup/name).resolve()
        if not p.is_relative_to(backup.resolve()):raise ValueError('Backup path escapes snapshot')
        if hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise ValueError('Backup changed: '+name)
    return manifest

def restore_source(root,backup):
    root=root.resolve();backup=backup.resolve();manifest=verify_backup(backup)
    # Older releases accept any session as the shared administrator. Never
    # carry a registered user's active cookie into that authorization model.
    database=root/'data/music.db'
    header=b''
    if database.exists():
        with database.open('rb') as stream:header=stream.read(16)
    if header==b'SQLite format 3\x00' and 'app/accounts.py' not in manifest:
        with sqlite3.connect(database) as con:
            if con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users'").fetchone():
                con.execute('PRAGMA foreign_keys=ON')
                con.execute('DELETE FROM sessions')
    archive=backup/'rollback-archives'/uuid.uuid4().hex;archive.mkdir(parents=True)
    for name in ['app','deploy','tests','.gitignore','README.md','requirements.txt']:
        source=(root/name).resolve()
        if not source.is_relative_to(root):raise ValueError('Source path escapes project')
        if source.exists():shutil.move(str(source),str(archive/name))
    for name in manifest:
        target=(root/name).resolve()
        if not target.is_relative_to(root):raise ValueError('Restore path escapes project')
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(backup/name,target)
    for name,digest in manifest.items():
        assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest,name
    return {'restored_source_files':len(manifest),'previous_release_archived':str(archive),'database_restored':False}

def archive_yue2_jobs(database,receipt):
    # V0.1.0 retries any failed/canceled type through ACE-Step. Archive these
    # records before restoring it, so a historical YuE2 retry cannot change engine.
    with sqlite3.connect(database) as con:
        con.row_factory=sqlite3.Row
        rows=[dict(r) for r in con.execute("SELECT id,state,cancel,stage FROM jobs WHERE type='generate_yue2' AND state IN ('queued','running','failed','canceled')")]
        receipt.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
        con.execute("UPDATE jobs SET state='archived',cancel=1,stage='YuE2已回退停用；原状态已归档，禁止改用ACE-Step重试',updated=? WHERE type='generate_yue2' AND state IN ('queued','running','failed','canceled')",(time.time(),))
    return len(rows)

def main():
    p=argparse.ArgumentParser();p.add_argument('--backup',type=Path);p.add_argument('--verify-only',action='store_true');p.add_argument('--local',action='store_true');a=p.parse_args()
    root=Path(__file__).resolve().parents[1]
    if a.backup:backup=a.backup.resolve()
    else:backup=Path(json.loads((root/'data/yue2-deployment.json').read_text())['backup']).resolve()
    allowed=(root.parent/'版本备份').resolve() if a.local else (root/'backups').resolve()
    if not backup.is_relative_to(allowed):raise ValueError('Backup must remain in the designated backup directory')
    manifest=verify_backup(backup)
    if a.verify_only:print('ROLLBACK_SNAPSHOT_VERIFIED',len(manifest));return
    if a.local:
        print(json.dumps(restore_source(root,backup),ensure_ascii=False));return
    subprocess.run(['systemctl','--user','stop','ai-music-platform.service'],check=True)
    archive_yue2_jobs(root/'data/music.db',backup/('rollback-job-states-'+uuid.uuid4().hex+'.json'))
    config=root/'data/yue2-settings.json'
    if config.exists():
        data=json.loads(config.read_text());data['enabled']=False;config.write_text(json.dumps(data))
    report=restore_source(root,backup)
    unit=Path.home()/'.config/systemd/user/ai-music-platform.service'
    shutil.copy2(backup/'systemd/ai-music-platform.service',unit)
    subprocess.run(['systemctl','--user','daemon-reload'],check=True)
    subprocess.run(['systemctl','--user','start','ai-music-platform.service'],check=True)
    (root/'data/yue2-rollback-last.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report),flush=True)
if __name__=='__main__':main()
