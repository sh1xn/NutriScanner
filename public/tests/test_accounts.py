"""Local Flask integration tests. Run after installing requirements."""
import os,tempfile,unittest,re
from unittest.mock import patch
try:
    from flask import Flask,jsonify
    import nutri_accounts as a
except ImportError:
    Flask=None

@unittest.skipUnless(Flask,'Flask dependencies not installed')
class AccountTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.env=patch.dict(os.environ,{'SECRET_KEY':'x'*64,'DATABASE_URL':'','NUTRI_LOCAL_DB':'1','VERCEL':'','NUTRI_SECURE_COOKIE':'0'}); self.env.start(); self.addCleanup(self.env.stop)
        from pathlib import Path
        self.app=Flask(__name__,instance_path=self.tmp.name,template_folder=str(Path(__file__).resolve().parents[1]/'templates')); self.app.testing=True; a.register(self.app)
        @self.app.get('/')
        def home(): return 'guest allowed'
        @self.app.post('/test-save')
        def save(): return jsonify(id=a.save_scan({'product_name':'Test product','nutrition':{'items':[]},'score':{'available':True,'score':70}}))
        with self.app.app_context(): a.init_db()
        self.client=self.app.test_client()
    def token(self,c):
        with c.session_transaction() as session: return session['ns_csrf']
    def register(self,c,email):
        c.get('/account/register'); return c.post('/account/register',data={'csrf':self.token(c),'name':'Test','email':email,'password':'test-password-123','confirm':'test-password-123'})
    def test_registration_login_history_isolation(self):
        self.assertEqual(self.register(self.client,'one@example.com').status_code,302)
        hdr={'X-CSRF-Token':self.token(self.client),'X-Scan-ID':'same-request-id-123'}
        sid=self.client.post('/test-save',headers=hdr).json['id']; self.assertTrue(sid)
        self.assertEqual(self.client.post('/test-save',headers=hdr).json['id'],sid)
        self.assertEqual(self.client.get('/history/'+sid).status_code,200)
        other=self.app.test_client(); self.assertEqual(self.register(other,'two@example.com').status_code,302)
        self.assertEqual(other.get('/history/'+sid).status_code,404)
        other.post('/history/'+sid+'/delete',data={'csrf':self.token(other)})
        self.assertEqual(self.client.get('/history/'+sid).status_code,200)
        self.assertEqual(self.client.post('/history/'+sid+'/delete').status_code,403)
        self.client.post('/account/logout',data={'csrf':self.token(self.client)})
        self.assertEqual(self.client.get('/history/'+sid).status_code,401)
        self.client.get('/account/login'); self.assertEqual(self.client.post('/account/login',data={'csrf':self.token(self.client),'email':'one@example.com','password':'test-password-123'}).status_code,302)
        self.assertEqual(self.client.get('/history/'+sid).status_code,200)
        self.client.post('/history/clear',data={'csrf':self.token(self.client)})
        self.assertEqual(self.client.get('/history/'+sid).status_code,404)
    def test_duplicate_and_invalid_login(self):
        self.register(self.client,'one@example.com'); other=self.app.test_client()
        self.assertIn(b'already exists',self.register(other,'one@example.com').data)
        other.get('/account/login'); self.assertIn(b'incorrect',other.post('/account/login',data={'csrf':self.token(other),'email':'one@example.com','password':'wrong-password-123'}).data)

if __name__=='__main__': unittest.main()
