"""Separate reusable library assets from immutable per-task reference snapshots."""
import time

def initialize(db):
    with db() as con:
        con.execute('CREATE TABLE IF NOT EXISTS video_internal_refs(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,source_key TEXT,created REAL NOT NULL)')
        # Only known canvas snapshots are migrated; never infer identity from a filename.
        con.execute('''INSERT OR IGNORE INTO video_internal_refs
          SELECT a.id,a.user_id,NULL,a.created FROM video_assets a
          JOIN video_jobs j ON j.user_id=a.user_id
          JOIN json_each(j.input,'$.references') r ON json_extract(r.value,'$.asset_id')=a.id
          WHERE json_type(j.input,'$.canvas_workflow')='object' ''')

def mark(con,aid,user_id,source_key):
    con.execute('INSERT OR IGNORE INTO video_internal_refs VALUES(?,?,?,?)',(aid,user_id,source_key,time.time()))
