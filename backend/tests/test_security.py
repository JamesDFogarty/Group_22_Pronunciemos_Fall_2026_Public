"""Offline regression tests: no real credentials, databases, or AI calls."""
import ast
import asyncio
import base64
import json
import logging
import sys
from pathlib import Path
from unittest.mock import MagicMock
from datetime import datetime, timezone
import pytest
from fastapi import FastAPI, Depends, HTTPException, Form, Request, Query
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import security

@pytest.fixture
def application(monkeypatch):
    security.ip_limiter = security.WindowLimiter()
    security.user_limiter = security.WindowLimiter()
    def verify(token, check_revoked=False):
        assert check_revoked is True
        if token != 'valid-user-a':
            raise ValueError('invalid, expired or revoked token')
        return {'uid': 'user-a'}
    monkeypatch.setattr(security.auth, 'verify_id_token', verify)
    # Execute actual route definitions and security configuration, skipping only
    # startup imports/model downloads/Firebase initialization. Route bodies remain
    # unchanged. All DB calls are mocked and inspected.
    tree = ast.parse((Path(__file__).resolve().parents[1] / 'main.py').read_text())
    nodes = []
    for n in tree.body:
        if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            nodes.append(n)
        elif isinstance(n, ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('app','origins') for t in n.targets):
            nodes.append(n)
        elif isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute) and n.value.func.attr == 'add_middleware':
            nodes.append(n)
    class BaseSchema(BaseModel):
        id: str
    db = MagicMock()
    doc = MagicMock()
    doc.id = 'doc-a'
    doc.to_dict.return_value = {'id':'user-a','accuracy_rate':10}
    db.collection.return_value.where.return_value.get.return_value = [doc]
    ns = dict(globals(), BaseSchema=BaseSchema, db=db,
              FieldFilter=lambda *args: args, require_user=security.require_user,
              RequestGuard=security.RequestGuard, logger=logging.getLogger('test'),
              decode_audio=security.decode_audio, audio_extension=security.audio_extension)
    exec(compile(ast.Module(body=nodes,type_ignores=[]), 'actual_routes', 'exec'), ns)
    return TestClient(ns['app']), db, ns

AUTH = {'Authorization':'Bearer valid-user-a'}

@pytest.mark.parametrize('method,path,body',[
    ('get','/getUserStatistics?uid=user-a',None),
    ('post','/setUserStatistics',{'id':'user-a'}),
    ('patch','/updateAccuracy?uid=user-a&new_accuracy=90',None),
    ('patch','/updatePracticeSessions?uid=user-a&new_session_value=2',None),
    ('patch','/updateComboCount?uid=user-a&new_combo_count=2',None),
    ('patch','/updateStudyStreak?uid=user-a&new_streak=2',None),
    ('patch','/updateAchievements?uid=user-a&achievement=1',None),
    ('patch','/updateActivityHistory?uid=user-a&activity=hello',None),
    ('patch','/updateCompletedCombos?uid=user-a&topic=1&lesson=a&level=words',None),
    ('patch','/updateTopicProgress?uid=user-a&topic=1',None),
    ('post','/generateSentence?chunk=vowels&lesson=a&difficulty=words',None),
    ('post','/generateRegionalSentence?topic=regional_differences',None),
    ('post','/checkPronunciation',{'sentence':'hola','dialect':'latam','base64_data':'YQ=='}),
    ('post','/sendVoiceNote',{'base64_data':'YQ=='}),
    ('post','/get-coaching',{'sentence':'hola'}),
])
def test_every_private_route_rejects_anonymous(application,method,path,body):
    client, db, _ = application
    response = client.request(method,path,json=body)
    assert response.status_code == 401, response.text
    db.collection.assert_not_called()

@pytest.mark.parametrize('headers',[{'Authorization':'Bearer bad'}, {'Authorization':'Basic test'}, {}])
def test_invalid_login(application,headers):
    client,db,_=application
    assert client.get('/getUserStatistics?uid=user-a',headers=headers).status_code==401
    db.collection.assert_not_called()

@pytest.mark.parametrize('query',['uid=user-b','uid=user-b&uid=user-a','uid=user-a&uid=user-b'])
def test_other_account_query_blocked(application,query):
    client,db,_=application
    assert client.get('/getUserStatistics?'+query,headers=AUTH).status_code==403
    db.collection.assert_not_called()

def test_other_account_creation_blocked(application):
    client,db,_=application
    assert client.post('/setUserStatistics',json={'id':'user-b'},headers=AUTH).status_code==403
    db.collection.assert_not_called()

def test_owner_read_and_update_work(application):
    client,db,_=application
    assert client.get('/getUserStatistics?uid=user-a',headers=AUTH).json()['user_stats']['id']=='user-a'
    assert client.patch('/updateAccuracy?uid=user-a&new_accuracy=80',headers=AUTH).status_code==201
    db.collection.return_value.document.return_value.update.assert_called_once_with({'accuracy_rate':80})

@pytest.mark.parametrize('path',[
 '/updateAccuracy?uid=user-a&new_accuracy=101',
 '/updateAccuracy?uid=user-a&new_accuracy=-1',
 '/updateStudyStreak?uid=user-a&new_streak=-1',
 '/updateCompletedCombos?uid=user-a&topic=-1&lesson=a&level=words',
 '/updateTopicProgress?uid=user-a&topic=7',
 '/updateAchievements?uid=user-a&achievement=arbitrary',
])
def test_invalid_progress_rejected(application,path):
    client,db,_=application
    assert client.patch(path,headers=AUTH).status_code==422
    db.collection.assert_not_called()

def test_missing_profile_is_404(application):
    client,db,_=application
    db.collection.return_value.where.return_value.get.return_value=[]
    assert client.get('/getUserStatistics?uid=user-a',headers=AUTH).status_code==404

def test_errors_do_not_leak_details(application):
    client,db,_=application
    db.collection.side_effect=RuntimeError('SECRET DATABASE PATH')
    response=client.get('/getUserStatistics?uid=user-a',headers=AUTH)
    assert response.status_code==400
    assert 'SECRET' not in response.text

def test_validation_does_not_echo_audio(application):
    client,db,_=application
    response=client.post('/checkPronunciation',json={'base64_data':'PRIVATE_AUDIO'},headers=AUTH)
    assert response.status_code==422 and 'PRIVATE_AUDIO' not in response.text

def test_large_body(application):
    client,_,_=application
    assert client.post('/sendVoiceNote',content=b'x'*(security.MAX_BODY_BYTES+1),headers=AUTH).status_code==413

def test_chunked_body_limit():
    called=[];sent=[]
    async def downstream(*args):called.append(True)
    chunks=iter([{'type':'http.request','body':b'x'*security.MAX_BODY_BYTES,'more_body':True},
                 {'type':'http.request','body':b'x','more_body':False}])
    async def receive():return next(chunks)
    async def send(message):sent.append(message)
    scope={'type':'http','method':'POST','path':'/sendVoiceNote','headers':[],'client':('test',1)}
    asyncio.run(security.RequestGuard(downstream)(scope,receive,send))
    assert not called and sent[0]['status']==413

@pytest.mark.parametrize('value',['','not base64!','data:audio/webm,abc'])
def test_bad_audio_encoding(value):
    with pytest.raises(HTTPException):security.decode_audio(value)

def test_audio_size_and_mime():
    assert security.decode_audio('data:audio/webm;base64,YQ==')==b'a'
    with pytest.raises(HTTPException):security.decode_audio(base64.b64encode(b'x'*(security.MAX_AUDIO_BYTES+1)).decode())
    with pytest.raises(HTTPException):security.audio_extension('text/html')
    assert security.audio_extension('audio/webm;codecs=opus')=='.webm'

def test_rate_limits_and_capacity():
    limiter=security.WindowLimiter(capacity=1)
    assert limiter.allow('a',1)
    assert not limiter.allow('a',1)
    assert not limiter.allow('b',1)

def test_audio_user_limit(application):
    client,_,_=application
    for _ in range(20):
        assert client.post('/get-coaching',json={'sentence':'hola'},headers=AUTH).status_code==200
    assert client.post('/get-coaching',json={'sentence':'hola'},headers=AUTH).status_code==429

def test_health_and_disabled_debug(application):
    client,_,_=application
    assert client.get('/').status_code==200
    for path in ['/testAI','/docs','/openapi.json']:
        assert client.get(path,headers=AUTH).status_code==404

def test_cors_and_headers(application):
    client,_,_=application
    response=client.options('/checkPronunciation',headers={'Origin':'http://localhost:5173',
        'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'authorization,content-type'})
    assert response.status_code==200
    assert client.get('/').headers['X-Content-Type-Options']=='nosniff'
    assert client.get('/').headers['Cache-Control']=='no-store'

@pytest.mark.parametrize('fail',[False,True])
def test_transcription_temp_files_removed(application,fail):
    import tempfile
    from types import SimpleNamespace
    client,_,ns=application
    paths=[]
    def load(path,**kwargs):
        paths.append(Path(path));return [0] * 160, 16000
    def write(path,*args):Path(path).write_bytes(b'fake wav')
    def transcribe(**kwargs):
        assert Path(kwargs['file'].name).exists()
        if fail:raise RuntimeError('PRIVATE UPSTREAM DETAIL')
        return 'hola'
    ns.update(tempfile=tempfile,librosa=SimpleNamespace(load=load),sf=SimpleNamespace(write=write),
        openai=SimpleNamespace(audio=SimpleNamespace(transcriptions=SimpleNamespace(create=transcribe))))
    response=client.post('/sendVoiceNote',json={'base64_data':'YQ==','mime_type':'audio/webm'},headers=AUTH)
    assert response.status_code==(503 if fail else 200)
    if not fail:assert response.json()=={'transcript':'hola'}
    assert 'PRIVATE' not in response.text
    assert paths and all(not p.exists() and not p.parent.exists() for p in paths)

def test_auth_provider_outage_fails_closed(application,monkeypatch):
    client,db,_=application
    def unavailable(*a,**kw):raise RuntimeError('PRIVATE AUTH SERVICE DETAIL')
    monkeypatch.setattr(security.auth,'verify_id_token',unavailable)
    response=client.get('/getUserStatistics?uid=user-a',headers=AUTH)
    assert response.status_code==503 and 'PRIVATE' not in response.text
    db.collection.assert_not_called()
