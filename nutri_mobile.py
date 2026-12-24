"""Optional additive native API adapter. Original browser routes are unchanged.

Register only after nutri_accounts.register(app), on a test deployment first.
Native signed sessions use a different signing salt from browser cookies.
"""
import json
import re
import uuid
from flask import Blueprint, current_app, request, session, jsonify, abort
from flask.sessions import SecureCookieSessionInterface
from itsdangerous import BadSignature
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.exceptions import HTTPException
import nutri_accounts as a

bp = Blueprint('nutri_mobile', __name__, url_prefix='/api/mobile')

class MobileSessions(SecureCookieSessionInterface):
    salt = 'nutriscanner-native-v1'
    def __init__(self, browser): self.browser = browser
    def mobile(self, req):
        return req.path.startswith('/api/mobile/') or (req.path in ('/scan','/api/basket/analyse-product') and req.headers.get('X-Nutri-Mobile') == '1')
    def open_session(self, app, req):
        if not self.mobile(req): return self.browser.open_session(app, req)
        serializer = self.get_signing_serializer(app)
        if serializer is None: return None
        authorization = req.headers.get('Authorization','')
        if not authorization.startswith('Bearer '): return self.session_class()
        token = authorization[7:]
        if len(token) > 4096: return self.session_class()
        try: return self.session_class(serializer.loads(token, max_age=int(app.permanent_session_lifetime.total_seconds())))
        except BadSignature: return self.session_class()
    def save_session(self, app, sess, response):
        if not self.mobile(request): return self.browser.save_session(app,sess,response)
        response.headers['Cache-Control'] = 'private, no-store'
        response.headers.add('Vary','Authorization')
        # Do not issue tokens on every read: concurrent API calls must not rotate them.
        if sess.modified:
            serializer = self.get_signing_serializer(app)
            response.headers['X-Nutri-Session'] = serializer.dumps(dict(sess)) if sess and serializer else ''

@bp.errorhandler(HTTPException)
def http_error(exc): return jsonify(error=exc.description), exc.code

@bp.before_request
def guard():
    if not a.configured(): return jsonify(error='Accounts unavailable: server storage is not configured.'),503
    if request.method == 'POST':
        # Only JSON; browser sites cannot submit a form with this MIME type and custom header.
        if not request.is_json: abort(415)
        a.check_csrf()

@bp.after_request
def private(response):
    response.headers['Cache-Control']='private, no-store'
    return response

def public_user(u):
    if not u: return None
    with a.db() as d:
        count=d.execute('SELECT COUNT(*) AS n FROM ns_scans WHERE user_id=?',(u['id'],)).fetchone()['n']
    return {**{k:u[k] for k in ('id','name','email','created_at','avatar_id')},'count':count}

def state():
    u=a.user()
    if not u and session.get('ns_uid'): session.clear()
    return jsonify(user=public_user(u),csrf=a.csrf())

@bp.get('/session')
def bootstrap(): return state()

def payload():
    value=request.get_json(silent=True)
    return value if isinstance(value,dict) else {}

def text(data,key):
    value=data.get(key,'')
    return value if isinstance(value,str) else ''

def fail(error,status=400): return jsonify(error=error),status

@bp.post('/login')
@bp.post('/register')
def authenticate():
    # Same rules, database and account/session helpers as accounts.login.
    if a.user(): return state()
    data=payload(); email=text(data,'email').strip().lower(); password=text(data,'password'); name=text(data,'name').strip()
    try:
        if not a.throttle(email[:254]): return fail('Too many attempts. Try again in 15 minutes.',429)
        if len(email)>254 or not a.EMAIL.fullmatch(email) or not a.valid_password(password): return fail('Enter a valid email and a password of 10–128 characters.')
        if request.path.endswith('/register'):
            if not 1<=len(name)<=100 or password!=text(data,'confirm'): return fail('Check your name and matching passwords.')
            u={'id':uuid.uuid4().hex,'session_version':0}
            with a.db() as d:
                r=d.execute('INSERT INTO ns_users(id,name,email,password_hash,created_at) VALUES(?,?,?,?,?) ON CONFLICT(email) DO NOTHING RETURNING id',(u['id'],name,email,generate_password_hash(password),a.now())).fetchone()
            if not r:return fail('An account already exists for this email.',409)
        else:
            with a.db() as d: u=d.execute('SELECT * FROM ns_users WHERE email=?',(email,)).fetchone()
            if not (check_password_hash(u['password_hash'] if u else current_app.config['NS_DUMMY_HASH'],password) and u): return fail('Email or password is incorrect.',401)
        a.start_session(u)
        return jsonify(authenticated=True,csrf=a.csrf())
    except Exception:
        current_app.logger.exception('Native authentication failed')
        return fail('Accounts are temporarily unavailable.',503)

@bp.post('/logout')
def logout():
    session.clear()
    return jsonify(ok=True,csrf='')

@bp.post('/avatar')
def avatar():
    u=a.require_user(); avatar_id=text(payload(),'avatar_id')
    if avatar_id not in a.AVATARS: return fail('Choose an available avatar.')
    try:
        with a.db() as d: d.execute('UPDATE ns_users SET avatar_id=? WHERE id=?',(avatar_id,u['id']))
    except Exception:
        current_app.logger.exception('Native avatar update failed')
        return fail('Could not save avatar. Check account storage and schema migration.',503)
    return jsonify(avatar_id=avatar_id)

@bp.post('/password')
def password():
    u=a.require_user(); data=payload(); old=text(data,'old'); new=text(data,'password')
    if not a.throttle(u['email']): return fail('Too many attempts. Try later.',429)
    if len(old)>128 or not check_password_hash(u['password_hash'],old) or not a.valid_password(new) or new!=text(data,'confirm'): return fail('Check your current and new passwords.')
    with a.db() as d:
        d.execute('UPDATE ns_users SET password_hash=?, session_version=session_version+1 WHERE id=?',(generate_password_hash(new),u['id']))
    u['session_version']+=1; a.start_session(u)
    return jsonify(message='Password changed. Other sessions are signed out.',csrf=a.csrf())

@bp.get('/history')
def history():
    u=a.require_user(); q=request.args.get('q','')[:100]; cls=request.args.get('class','')[:100]; date=request.args.get('date','')[:10]; order='ASC' if request.args.get('sort')=='oldest' else 'DESC'
    page=max(1,min(100000,request.args.get('page',1,type=int) or 1)); where=['user_id=?']; args=[u['id']]
    if q: where.append('(LOWER(name) LIKE ? OR LOWER(brand) LIKE ?)'); args.extend(['%'+q.lower()+'%']*2)
    if cls: where.append('classification=?'); args.append(cls)
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}',date): where.append('created_at LIKE ?'); args.append(date+'%')
    with a.db() as d:
        rows=d.execute('SELECT * FROM ns_scans WHERE '+' AND '.join(where)+' ORDER BY created_at '+order+', id '+order+' LIMIT ? OFFSET ?',(*args,21,(page-1)*20)).fetchall()
        classes=d.execute('SELECT DISTINCT classification FROM ns_scans WHERE user_id=? ORDER BY classification',(u['id'],)).fetchall()
    return jsonify(records=[a.scan_summary(r) for r in rows[:20]],classes=[dict(c) for c in classes],page=page,more=len(rows)>20)

@bp.get('/history/<sid>')
def detail(sid):
    u=a.require_user()
    with a.db() as d:r=d.execute('SELECT * FROM ns_scans WHERE id=? AND user_id=?',(sid,u['id'])).fetchone()
    if not r:abort(404)
    return jsonify(record=a.scan_summary(r),payload=json.loads(r['payload']))

@bp.post('/history/<sid>/delete')
def delete(sid):
    u=a.require_user()
    with a.db() as d:d.execute('DELETE FROM ns_scans WHERE id=? AND user_id=?',(sid,u['id']))
    return jsonify(ok=True)

@bp.post('/history/clear')
def clear():
    u=a.require_user()
    with a.db() as d:d.execute('DELETE FROM ns_scans WHERE user_id=?',(u['id'],))
    return jsonify(ok=True)

def register(app):
    if not isinstance(app.session_interface, SecureCookieSessionInterface):
        raise RuntimeError('Review custom session interface before adding native support.')
    app.session_interface=MobileSessions(app.session_interface)
    app.register_blueprint(bp)
