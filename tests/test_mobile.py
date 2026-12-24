import os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from flask import Flask, jsonify, session
import nutri_accounts as a
import nutri_mobile as m

class MobileTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        env=patch.dict(os.environ,{'SECRET_KEY':'test-secret-'*5,'DATABASE_URL':'','NUTRI_LOCAL_DB':'1','VERCEL':'','NUTRI_SECURE_COOKIE':'0'});env.start();self.addCleanup(env.stop)
        self.app=Flask(__name__,instance_path=tmp.name,template_folder=str(Path(a.__file__).parent/'templates'));self.app.testing=True;a.register(self.app);m.register(self.app)
        @self.app.get('/')
        def home():return jsonify(browser=not bool(a.user()))
        @self.app.post('/scan')
        def scan():return jsonify(id=a.save_scan({'product_name':'Test product','nutrition':{'items':[]},'score':{'available':True,'score':70}}))
        with self.app.app_context():a.init_db()
        self.client=self.app.test_client(use_cookies=False)
    def call(self,path,ctx,method='GET',data=None,extra=None):
        token,csrf=ctx;h={'X-Nutri-Mobile':'1','X-CSRF-Token':csrf,**(extra or {})}
        if token:h['Authorization']='Bearer '+token
        r=self.client.open(path,method=method,json=data,headers=h)
        d=r.get_json(silent=True) or {}
        return r,(r.headers.get('X-Nutri-Session',token),d.get('csrf',csrf))
    def signup(self,email):
        r,ctx=self.call('/api/mobile/session',('',''));self.assertEqual(r.status_code,200)
        r,ctx=self.call('/api/mobile/register',ctx,'POST',{'name':'Test','email':email,'password':'test-password-123','confirm':'test-password-123'});self.assertEqual(r.status_code,200);return ctx
    def test_auth_history_and_isolation(self):
        one=self.signup('one@example.com');two=self.signup('two@example.com')
        r,_=self.call('/api/mobile/session',one);self.assertEqual(r.json['user']['email'],'one@example.com');self.assertNotIn('password_hash',r.json['user'])
        r,_=self.call('/scan',one,'POST',{}, {'X-Scan-ID':'same-request-id-123'});sid=r.json['id'];self.assertTrue(sid)
        r,_=self.call('/scan',one,'POST',{}, {'X-Scan-ID':'same-request-id-123'});self.assertEqual(r.json['id'],sid)
        self.assertEqual(self.call('/api/mobile/history/'+sid,one)[0].status_code,200)
        self.assertEqual(self.call('/api/mobile/history/'+sid,two)[0].status_code,404)
        self.assertEqual(self.call('/api/mobile/history/'+sid+'/delete',two,'POST',{})[0].status_code,200)
        self.assertEqual(self.call('/api/mobile/history/'+sid,one)[0].status_code,200)
        self.assertEqual(self.call('/api/mobile/avatar',one,'POST',{'avatar_id':'avatar-09'})[0].status_code,200)
        self.assertEqual(self.call('/api/mobile/avatar',one,'POST',{'avatar_id':'../secret'})[0].status_code,400)
        self.assertEqual(self.call('/api/mobile/avatar',(one[0],'wrong'),'POST',{'avatar_id':'avatar-01'})[0].status_code,403)
        r,new=self.call('/api/mobile/password',one,'POST',{'old':'test-password-123','password':'new-password-123','confirm':'new-password-123'});self.assertEqual(r.status_code,200)
        self.assertEqual(self.call('/api/mobile/history',one)[0].status_code,401)
        self.assertEqual(self.call('/api/mobile/history',new)[0].status_code,200)
        r,out=self.call('/api/mobile/logout',new,'POST',{});self.assertEqual(r.status_code,200);self.assertEqual(out[0],'')
        self.assertEqual(self.call('/api/mobile/history',out)[0].status_code,401)
    def test_browser_session_unchanged(self):
        client=self.app.test_client()
        with client.session_transaction() as sess:sess['example']='browser'
        with client.session_transaction() as sess:self.assertEqual(sess['example'],'browser')
        r=client.get('/');self.assertNotIn('X-Nutri-Session',r.headers)

if __name__=='__main__':unittest.main()
