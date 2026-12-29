from unittest.mock import patch
from types import SimpleNamespace
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from pathlib import Path
import app,os
os.environ.update(ADMIN_KEY='a'*32,CRON_SECRET='b'*32,TG_SESSION='',TG_API_HASH='hash',TG_API_ID='123')
db={}
async def redis(cmd,*args):
    if cmd=='SET':
        if args[0] in db:return None
        db[args[0]]=args[1]
    elif cmd=='GET':return db.get(args[0])
    elif args[1]==2:db[args[3]]=args[5]
    else:db.pop(args[2])
    return 'OK'
class Fake:
    sent=[]
    def __init__(self,*a,**kw):pass
    async def connect(self):pass
    async def disconnect(self):pass
    async def get_me(self):return app.types.User(id=1,username='owner',first_name='Owner')
    async def get_entity(self,n):return app.types.User(id=ord(n[1]),username=n[1:],first_name='Анна')
    async def iter_messages(self,u,limit):
        for t in (['СТОП'] if u.username=='btest' else []):
            yield SimpleNamespace(out=False,fwd_from=None,sender_id=u.id,raw_text=t,edit_date=None)
    async def send_message(self,u,msg,**kw):self.sent.append(msg)
app.redis=redis
app.TelegramClient=Fake
client=TestClient(app.app)
def call(action,**kw):
    r=client.post('/api/control',headers={'Authorization':'Bearer '+'a'*32},json=dict(action=action,**kw))
    assert r.status_code==200,r.text
    return r.json()
def tick():
    assert client.get('/api/tick',headers={'Authorization':'Bearer '+'b'*32}).status_code==200
assert client.get('/api/tick').status_code==401
assert client.post('/api/control').status_code==401
call('test',templates=['test'])
import asyncio
u=app.types.User(id=10,username='atest')
assert not asyncio.run(app.consent(Fake(),u,True))
assert asyncio.run(app.consent(Fake(),u,False))
j=call('start',users='@atest atest btest ctest',delay=1,templates=['1','2'])
tick();tick()
assert len(Fake.sent)==2
call('pause',id=j['id']);tick();call('resume',id=j['id'])
for n in (1,2):
    with patch('app.time.time',return_value=2000000000+n*120):tick()
j=call('status')
print(j)
assert j['status']=='done' and j['sent']==2 and Fake.sent[-1].startswith('2')
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.getenv('CHROME','/usr/bin/chromium'),args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':390,'height':844})
    page.goto(Path('public/index.html').resolve().as_uri())
    page.fill('#users','@alpha @ALPHA beta')
    assert page.inner_text('#count')=='Всего: 2'
    page.click('#add');page.fill('#msg','Привет, {name}')
    assert 'Анна' in page.inner_text('#bubble')
    page.click('#remove')
    page.click('#access')
    assert page.is_visible('#login')
    page.click('#close')
    for width in [320,390,1280]:
        page.set_viewport_size({'width':width,'height':844})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    browser.close()
print('OK')
