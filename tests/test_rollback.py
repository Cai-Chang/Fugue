import hashlib,json
import sqlite3
from pathlib import Path
from deploy.rollback_v010 import restore_source,archive_yue2_jobs

def test_rollback_restores_code_and_keeps_current_user_data(tmp_path):
    root=tmp_path/'project';backup=root/'backups/baseline';backup.mkdir(parents=True)
    old=b'baseline code\n';(backup/'app').mkdir();(backup/'app/main.py').write_bytes(old)
    (backup/'source-manifest.json').write_text(json.dumps({'app/main.py':hashlib.sha256(old).hexdigest()}))
    (root/'app').mkdir();(root/'app/main.py').write_text('new release');(root/'app/new_engine.py').write_text('new engine')
    (root/'data').mkdir();(root/'data/music.db').write_bytes(b'current data sentinel')
    report=restore_source(root,backup)
    assert (root/'app/main.py').read_bytes()==old and not (root/'app/new_engine.py').exists()
    assert (root/'data/music.db').read_bytes()==b'current data sentinel'
    assert (Path(report['previous_release_archived'])/'app/new_engine.py').read_text()=='new engine'

def test_legacy_rollback_cannot_retry_yue2_as_ace(tmp_path):
    database=tmp_path/'music.db';receipt=tmp_path/'states.json'
    with sqlite3.connect(database) as c:
        c.execute('CREATE TABLE jobs(id TEXT,type TEXT,state TEXT,cancel INT,stage TEXT,updated REAL)')
        c.executemany('INSERT INTO jobs VALUES(?,?,?,0,?,0)',[('a','generate_song','failed','ace failed'),('y','generate_yue2','canceled','cancelled'),('done','generate_yue2','needs_review','listen')])
    assert archive_yue2_jobs(database,receipt)==1
    with sqlite3.connect(database) as c:
        states=dict(c.execute('SELECT id,state FROM jobs'))
    assert states=={'a':'failed','y':'archived','done':'needs_review'}
    assert json.loads(receipt.read_text())[0]['state']=='canceled'
