"""Accounts and private history. PostgreSQL in production, opt-in SQLite locally."""
import os, re, json, time, uuid, secrets, hashlib, sqlite3, base64
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
from flask import Blueprint, current_app, request, session, render_template, redirect, url_for, abort, flash, g, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

bp=Blueprint('accounts',__name__)
SCHEMA=Path(__file__).with_name('schema.sql')
AVATARS=tuple(f'avatar-{i:02d}' for i in range(1,11))
DEFAULT_AVATAR=AVATARS[0]

def now(): return datetime.now(timezone.utc).isoformat(timespec='microseconds')
def configured(): return bool(current_app.config.get('SECRET_KEY') and (os.getenv('DATABASE_URL') or (os.getenv('NUTRI_LOCAL_DB')=='1' and not os.getenv('VERCEL'))))

class DB:
    def __init__(self,conn,pg): self.conn=conn; self.pg=pg
    def execute(self,sql,params=()): return self.conn.execute(sql.replace('?', '%s') if self.pg else sql,params)

@contextmanager
def db():
    if not configured(): raise RuntimeError('Account storage not configured')
    url=os.getenv('DATABASE_URL')
    if url:
        import psycopg
        from psycopg.rows import dict_row
        conn=psycopg.connect(url,connect_timeout=5,row_factory=dict_row); pg=True
    else:
        p=Path(current_app.instance_path); p.mkdir(parents=True,exist_ok=True)
        conn=sqlite3.connect(p/'nutri_accounts.sqlite3',timeout=5); conn.row_factory=sqlite3.Row; conn.execute('PRAGMA foreign_keys=ON'); pg=False
    try:
        yield DB(conn,pg); conn.commit()
    except Exception:
        conn.rollback(); raise
    finally: conn.close()

def init_db():
    with db() as d:
        for stmt in SCHEMA.read_text().split(';'):
            if stmt.strip(): d.execute(stmt)
        # Idempotent, additive migration. Existing account and scan rows are retained.
        if d.pg:
            d.execute("ALTER TABLE ns_users ADD COLUMN IF NOT EXISTS avatar_id TEXT NOT NULL DEFAULT 'avatar-01'")
        else:
            if not any(r['name']=='avatar_id' for r in d.execute('PRAGMA table_info(ns_users)').fetchall()):
                d.execute("ALTER TABLE ns_users ADD COLUMN avatar_id TEXT NOT NULL DEFAULT 'avatar-01'")
        if d.pg:
            for table in ("ns_users", "ns_scans", "ns_auth_limits"):
                d.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
                d.execute(f"REVOKE ALL ON {table} FROM PUBLIC")

def csrf():
    if not configured(): return ''
    if 'ns_csrf' not in session: session['ns_csrf']=secrets.token_urlsafe(32)
    return session['ns_csrf']

def check_csrf():
    token=request.form.get('csrf') or request.headers.get('X-CSRF-Token','')
    if not session.get('ns_csrf') or not secrets.compare_digest(token,session['ns_csrf']): abort(403)

def user():
    if hasattr(g,'ns_user'): return g.ns_user
    g.ns_user=None
    if not configured() or not session.get('ns_uid'): return None
    try:
        with db() as d:
            row=d.execute('SELECT * FROM ns_users WHERE id=? AND session_version=?',(session['ns_uid'],session.get('ns_version',-1))).fetchone()
        g.ns_user=dict(row) if row else None
        if g.ns_user is not None and g.ns_user.get('avatar_id') not in AVATARS:
            g.ns_user['avatar_id']=DEFAULT_AVATAR
    except Exception: current_app.logger.exception('Account lookup failed')
    return g.ns_user

def require_user():
    u=user()
    if not u: abort(401)
    return u

def start_session(u):
    session.clear(); session.permanent=True; session['ns_uid']=u['id']; session['ns_version']=u['session_version']; csrf()

def throttle(email):
    # Persistent atomic counters, keyed independently by account and IP.
    stamp=int(time.time()); window=stamp//900
    allowed=True
    with db() as d:
        d.execute('DELETE FROM ns_auth_limits WHERE expires < ?',(stamp,))
        for value,limit in [('email:'+email,10),('ip:'+str(request.remote_addr),50)]:
            key=hashlib.sha256((value+str(window)).encode()).hexdigest()
            r=d.execute('INSERT INTO ns_auth_limits(bucket,attempts,expires) VALUES(?,1,?) ON CONFLICT(bucket) DO UPDATE SET attempts=ns_auth_limits.attempts+1 RETURNING attempts',(key,(window+1)*900)).fetchone()
            allowed=allowed and r['attempts']<=limit
    return allowed

def valid_password(p): return 10<=len(p)<=128
EMAIL=re.compile(r'[^\s@]+@[^\s@]+\.[^\s@]+')
@bp.route('/account/login',methods=['GET','POST'])
@bp.route('/account/register',methods=['GET','POST'])
def login():
    register=request.path.endswith('/register')
    if not configured(): return render_template('account.html',mode='unavailable'),503
    if user(): return redirect(url_for('accounts.profile'))
    if request.method=='POST':
        check_csrf(); email=request.form.get('email','').strip().lower(); password=request.form.get('password',''); name=request.form.get('name','').strip()
        try:
            if not throttle(email[:254]): flash('Too many attempts. Try again in 15 minutes.')
            elif len(email)>254 or not EMAIL.fullmatch(email) or not valid_password(password): flash('Enter a valid email and a password of 10–128 characters.')
            elif register:
                if not 1<=len(name)<=100 or password!=request.form.get('confirm'): flash('Check your name and matching passwords.')
                else:
                    u={'id':uuid.uuid4().hex,'session_version':0}
                    with db() as d:
                        r=d.execute('INSERT INTO ns_users(id,name,email,password_hash,created_at) VALUES(?,?,?,?,?) ON CONFLICT(email) DO NOTHING RETURNING id',(u['id'],name,email,generate_password_hash(password),now())).fetchone()
                    if r: start_session(u); return redirect(url_for('accounts.profile'))
                    flash('An account already exists for this email.')
            else:
                with db() as d: r=d.execute('SELECT * FROM ns_users WHERE email=?',(email,)).fetchone()
                # Dummy hash avoids a quick exit for unknown email.
                if check_password_hash(r['password_hash'] if r else current_app.config['NS_DUMMY_HASH'],password) and r:
                    start_session(r); return redirect(url_for('accounts.profile'))
                flash('Email or password is incorrect.')
        except Exception: current_app.logger.exception('Authentication failed'); flash('Accounts are temporarily unavailable.')
    return render_template('account.html',mode='register' if register else 'login')

@bp.post('/account/logout')
def logout():
    check_csrf(); session.clear(); return redirect('/')

@bp.post('/account/avatar')
def change_avatar():
    u=require_user(); check_csrf()
    avatar=request.form.get('avatar_id','')
    if avatar not in AVATARS: return jsonify(error='Choose an available avatar.'),400
    try:
        with db() as d:
            d.execute('UPDATE ns_users SET avatar_id=? WHERE id=?',(avatar,u['id']))
    except Exception:
        current_app.logger.exception('Avatar update failed')
        return jsonify(error='Could not save avatar. Check account storage and schema migration.'),503
    u['avatar_id']=avatar
    return jsonify(avatar_id=avatar)

@bp.route('/account/profile',methods=['GET','POST'])
def profile():
    u=user()
    if not u: return redirect('/account/login')
    if request.method=='POST':
        check_csrf(); old=request.form.get('old',''); new=request.form.get('password','')
        if not throttle(u['email']): flash('Too many attempts. Try later.')
        elif len(old)>128 or not check_password_hash(u['password_hash'],old) or not valid_password(new) or new!=request.form.get('confirm'): flash('Check your current and new passwords.')
        else:
            with db() as d:
                d.execute('UPDATE ns_users SET password_hash=?, session_version=session_version+1 WHERE id=?',(generate_password_hash(new),u['id']))
            u['session_version']+=1; start_session(u); flash('Password changed. Other sessions are signed out.')
        return redirect(url_for('accounts.profile'))
    with db() as d: count=d.execute('SELECT COUNT(*) AS n FROM ns_scans WHERE user_id=?',(u['id'],)).fetchone()['n']
    return render_template('account.html',mode='profile',profile=u,count=count)

def save_scan(payload,thumbnail=None):
    """Call only with server-generated scan results. Failures never invalidate a scan."""
    u=user()
    if not u: return None
    if not request.headers.get('X-CSRF-Token') or not secrets.compare_digest(request.headers['X-CSRF-Token'],session.get('ns_csrf','')): return None
    rid=request.headers.get('X-Scan-ID','')
    if not re.fullmatch(r'[a-zA-Z0-9_-]{16,100}',rid): return None
    name=str(payload.get('product_name') or 'Scanned product')[:150]; brand=str(payload.get('brand') or '')[:100]
    category=payload.get('category') or {}; classification=str(category.get('label') or (payload.get('score') or {}).get('verdict') or 'Unclassified')[:100]
    try:
        with db() as d:
            d.execute('INSERT INTO ns_scans(id,user_id,request_id,name,brand,classification,created_at,payload,thumbnail) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id,request_id) DO NOTHING',(uuid.uuid4().hex,u['id'],rid,name,brand,classification,now(),json.dumps(payload,ensure_ascii=False,allow_nan=False),thumbnail))
            r=d.execute('SELECT id FROM ns_scans WHERE user_id=? AND request_id=?',(u['id'],rid)).fetchone()
        return r['id']
    except Exception: current_app.logger.exception('Could not save scan'); return None

def scan_summary(r):
    a=json.loads(r['payload']); score=a.get('score') or {}; items=(a.get('nutrition') or {}).get('items',[])
    return {'id':r['id'],'name':r['name'],'brand':r['brand'],'classification':r['classification'],'created_at':r['created_at'],'score':score.get('score',score.get('value')) if score.get('available') else None,'calories':next((x['per_serving'] for x in items if x['key']=='energy'),None),'thumbnail':r['thumbnail'],'image':a.get('image') if str(a.get('image') or '').startswith('https://images.openfoodfacts.org/') else None}

@bp.get('/history')
def history():
    u=user()
    if not u: return render_template('account.html',mode='guest_history')
    q=request.args.get('q','')[:100]; cls=request.args.get('class','')[:100]; date=request.args.get('date','')[:10]; order='ASC' if request.args.get('sort')=='oldest' else 'DESC'
    page=max(1,min(100000,request.args.get('page',1,type=int) or 1)); where=['user_id=?']; args=[u['id']]
    if q: where.append('(LOWER(name) LIKE ? OR LOWER(brand) LIKE ?)'); args.extend(['%'+q.lower()+'%']*2)
    if cls: where.append('classification=?'); args.append(cls)
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}',date): where.append('created_at LIKE ?'); args.append(date+'%')
    with db() as d:
        rows=d.execute('SELECT * FROM ns_scans WHERE '+' AND '.join(where)+' ORDER BY created_at '+order+', id '+order+' LIMIT ? OFFSET ?',(*args,21,(page-1)*20)).fetchall()
        classes=d.execute('SELECT DISTINCT classification FROM ns_scans WHERE user_id=? ORDER BY classification',(u['id'],)).fetchall()
    return render_template('account.html',mode='history',records=[scan_summary(r) for r in rows[:20]],classes=classes,page=page,more=len(rows)>20)

@bp.get('/history/<sid>')
def detail(sid):
    u=require_user()
    with db() as d: r=d.execute('SELECT * FROM ns_scans WHERE id=? AND user_id=?',(sid,u['id'])).fetchone()
    if not r: abort(404)
    return render_template('account.html',mode='detail',record=scan_summary(r),payload=json.loads(r['payload']))

@bp.post('/history/<sid>/delete')
def delete(sid):
    u=require_user(); check_csrf()
    with db() as d: d.execute('DELETE FROM ns_scans WHERE id=? AND user_id=?',(sid,u['id']))
    return redirect(url_for('accounts.history'))

@bp.post('/history/clear')
def clear():
    u=require_user(); check_csrf()
    with db() as d: d.execute('DELETE FROM ns_scans WHERE user_id=?',(u['id'],))
    return redirect(url_for('accounts.history'))

def register(app):
    secret=os.getenv('SECRET_KEY','')
    app.config.update(SECRET_KEY=secret if len(secret)>=32 else None,SESSION_COOKIE_NAME='nutri_account',SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SECURE=bool(os.getenv('VERCEL') or os.getenv('NUTRI_SECURE_COOKIE')=='1'),SESSION_COOKIE_SAMESITE='Lax',PERMANENT_SESSION_LIFETIME=timedelta(days=14),NS_DUMMY_HASH=generate_password_hash(secrets.token_hex(16)))
    app.register_blueprint(bp)
    app.context_processor(lambda:{'account_user':user(),'account_csrf':csrf,'accounts_enabled':configured(),'account_avatars':AVATARS})
    @app.after_request
    def private_headers(response):
        if request.path in ('/','/basket','/basket.html','/scan') or request.path.startswith(('/account/','/history')):
            response.headers['Cache-Control']='private, no-store'
        return response
    @app.cli.command('init-accounts')
    def setup(): init_db(); print('Account schema ready.')
