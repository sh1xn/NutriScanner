"""Avatar regression tests. Run with python -m unittest discover -s tests -v."""
import unittest
import os, tempfile
from pathlib import Path
from unittest.mock import patch
from flask import Flask
import nutri_accounts as a

class AvatarTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        env=patch.dict(os.environ,{'SECRET_KEY':'test-secret-'*5,'DATABASE_URL':'','NUTRI_LOCAL_DB':'1','VERCEL':'','NUTRI_SECURE_COOKIE':'0'}); env.start(); self.addCleanup(env.stop)
        self.app=Flask(__name__,instance_path=tmp.name,template_folder=str(Path(__file__).resolve().parents[1]/'templates'))
        self.app.testing=True; a.register(self.app)
        with self.app.app_context(): a.init_db(); a.init_db()
        self.c=self.app.test_client()
    def csrf(self,c):
        with c.session_transaction() as s: return s['ns_csrf']
    def signup(self,c,email):
        c.get('/account/register'); return c.post('/account/register',data={'csrf':self.csrf(c),'email':email,'name':'Tester','password':'test-password-123','confirm':'test-password-123'})
    def test_persistence_and_isolation(self):
        self.assertEqual(self.signup(self.c,'one@example.com').status_code,302)
        self.assertIn(b'avatar-01.svg',self.c.get('/account/profile').data)
        self.assertEqual(self.c.post('/account/avatar',data={'csrf':self.csrf(self.c),'avatar_id':'avatar-09'}).json,{'avatar_id':'avatar-09'})
        self.c.post('/account/logout',data={'csrf':self.csrf(self.c)})
        self.c.get('/account/login'); self.c.post('/account/login',data={'csrf':self.csrf(self.c),'email':'one@example.com','password':'test-password-123'})
        self.assertIn(b'data-current="avatar-09"',self.c.get('/account/profile').data)
        other=self.app.test_client(); self.signup(other,'two@example.com')
        self.assertIn(b'data-current="avatar-01"',other.get('/account/profile').data)
    def test_invalid_and_unauthorized(self):
        self.assertEqual(self.c.post('/account/avatar',data={'avatar_id':'avatar-02'}).status_code,401)
        self.signup(self.c,'one@example.com')
        self.assertEqual(self.c.post('/account/avatar',data={'avatar_id':'avatar-02'}).status_code,403)
        for invalid in ('../secret','https://example.com/x','avatar-11',''):
            self.assertEqual(self.c.post('/account/avatar',data={'csrf':self.csrf(self.c),'avatar_id':invalid}).status_code,400)
        self.assertIn(b'data-current="avatar-01"',self.c.get('/account/profile').data)
