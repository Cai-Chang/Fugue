"""Account migration and request-scoped ownership; legacy admin stays usable."""
import hashlib,hmac,re,secrets,time
from contextvars import ContextVar
from fastapi import HTTPException

current_user=ContextVar('fugue_user',default=None)

def initialize(con):
    con.executescript('''
    CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,username TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,role TEXT NOT NULL,created REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS session_users(token TEXT PRIMARY KEY REFERENCES sessions(token) ON DELETE CASCADE,user_id TEXT NOT NULL REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS project_owners(project_id TEXT PRIMARY KEY REFERENCES projects(id),user_id TEXT NOT NULL REFERENCES users(id));
    ''')
    admin=con.execute("SELECT id FROM users WHERE role='admin' ORDER BY created LIMIT 1").fetchone()
    if not admin:
        encoded=con.execute("SELECT value FROM settings WHERE key='password'").fetchone()['value']
        uid=secrets.token_hex(16)
        con.execute('INSERT INTO users VALUES(?,?,?,?,?)',(uid,'admin',encoded,'admin',time.time()))
    else:uid=admin['id']
    con.execute('INSERT OR IGNORE INTO project_owners SELECT id,? FROM projects',(uid,))
    # Sessions issued by the earlier single-admin release belong to that admin.
    con.execute('INSERT OR IGNORE INTO session_users SELECT token,? FROM sessions',(uid,))

def password_hash(password):
    salt=secrets.token_hex(16)
    return salt+':'+hashlib.pbkdf2_hmac('sha256',password.encode(),salt.encode(),300000).hex()

def password_matches(password,encoded):
    salt,expected=encoded.split(':')
    return hmac.compare_digest(hashlib.pbkdf2_hmac('sha256',password.encode(),salt.encode(),300000).hex(),expected)

def username(value):
    name=value.strip().lower()
    if not re.fullmatch(r'[a-z0-9][a-z0-9_.-]{2,31}',name):raise ValueError('账号须为3–32位字母、数字、下划线、点或短横线，并以字母或数字开头')
    return name

def scope(column='id'):
    user=current_user.get()
    if user is None or user['role']=='admin':return '1=1',()
    return column+' IN (SELECT project_id FROM project_owners WHERE user_id=?)',(user['id'],)

def authorize(con,pid,include_deleted=False):
    condition,params=scope('id')
    deleted='' if include_deleted else ' AND id NOT IN (SELECT project_id FROM deleted_projects)'
    if not con.execute('SELECT id FROM projects WHERE id=? AND '+condition+deleted,(pid,*params)).fetchone():raise HTTPException(404,'项目不存在或无权访问')

def require_admin():
    user=current_user.get()
    if not user or user['role']!='admin':raise HTTPException(403,'仅管理员可以切换模型服务')
