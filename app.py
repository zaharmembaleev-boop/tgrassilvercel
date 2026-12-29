import asyncio,json,os,secrets,time
import httpx
from fastapi import FastAPI,Request,HTTPException
from fastapi.responses import RedirectResponse,JSONResponse
from telethon import TelegramClient,types,errors
from telethon.sessions import StringSession
from logic import names,render,consent

app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
env=os.environ
KEY='post:v1'
LOCK=KEY+':lock'

@app.get('/')
def home():
    return RedirectResponse('/index.html')

def auth(req,key):
    secret=env.get(key,'')
    if len(secret)<32 or not secrets.compare_digest(req.headers.get('authorization','').encode(),('Bearer '+secret).encode()):
        raise HTTPException(401,'Проверьте ключ доступа.')

async def redis(*args):
    async with httpx.AsyncClient(timeout=5) as client:
        r=await client.post(env['UPSTASH_REDIS_REST_URL'],headers={'Authorization':'Bearer '+env['UPSTASH_REDIS_REST_TOKEN']},json=args)
        r.raise_for_status()
        return r.json()['result']

async def load():
    return json.loads(await redis('GET',KEY) or '{"status":"empty"}')

async def save(job,token):
    script="if redis.call('get',KEYS[1])==ARGV[1] then return redis.call('set',KEYS[2],ARGV[2]) end"
    if not await redis('EVAL',script,2,LOCK,KEY,token,json.dumps(job,ensure_ascii=False)):
        raise RuntimeError('lock')

def validated(data,test=False):
    ts=data['templates']
    if not isinstance(ts,list) or not 1<=len(ts)<=20 or any(not isinstance(t,str) or not t.strip() or len(t)>3500 for t in ts):
        raise ValueError()
    if test:
        return ts
    users=names(data['users'])
    delay=int(data['delay'])
    if not 1<=delay<=1440 or len(users)>500:
        raise ValueError()
    return dict(require_chat_opt_in=False,status='running',users=users,templates=ts,delay=delay,log=[],sent=0,ids=[],next=0,error='',id=secrets.token_hex(10))

async def telegram(job,token,test=None):
    c=TelegramClient(StringSession(env['TG_SESSION']),int(env['TG_API_ID']),env['TG_API_HASH'],
                     request_retries=0,connection_retries=1,flood_sleep_threshold=0,receive_updates=False)
    try:
        await c.connect()
        me=await c.get_me()
        if not me or me.bot:
            raise RuntimeError('session')
        if test:
            await c.send_message('me',render(test[0],me.username or 'example',me.first_name),parse_mode=None,link_preview=False)
            return
        name=job['users'][len(job['log'])]
        try:
            u=await c.get_entity('@'+name)
        except (ValueError,errors.UsernameInvalidError,errors.UsernameNotOccupiedError):
            u=None
        result='Профиль не найден'
        if isinstance(u,types.User) and not u.deleted and not u.bot and u.id!=me.id and (u.username or '').lower()==name:
            result='Нет подписки или отписка' if job.get('require_chat_opt_in',True) else 'Отписка'
            if u.id in job['ids']:
                result='Повтор'
            elif await consent(c,u,job.get('require_chat_opt_in',True)):
                ts=job['templates']
                msg=render(ts[job['sent']%len(ts)],name,u.first_name)
                job['ids'].append(u.id)
                job['log'].append([name,'Проверьте чат вручную'])
                job['status']='paused'
                job['error']='Отправка не подтверждена. Перед продолжением проверьте чат.'
                await save(job,token)
                await c.send_message(u,msg,parse_mode=None,link_preview=False)
                job['sent']+=1
                job['log'].pop()
                result='Отправлено'
        job['log'].append([name,result])
        job['status']='done' if len(job['log'])==len(job['users']) else 'running'
        job['error']=''
        job['next']=int(time.time())+60*job['delay']
        await save(job,token)
    finally:
        await c.disconnect()

async def execute(action,data):
    if action=='status':
        return await load()
    token=secrets.token_hex(16)
    if not await redis('SET',LOCK,token,'NX','EX',150):
        raise HTTPException(409,'Идёт обработка. Повторите через несколько секунд.')
    try:
        job=await load()
        state=job['status']
        if action=='tick':
            if state=='running' and time.time()>=job['next']:
                try:
                    await asyncio.wait_for(telegram(job,token),35)
                except Exception as exc:
                    job=await load()
                    job.update(status='paused',error=job.get('error') or 'Проверьте Telegram и настройки: '+type(exc).__name__)
                    if isinstance(exc,errors.FloodWaitError):
                        job['next']=int(time.time())+exc.seconds
                        job['error']+=' • Пауза Telegram, секунд: '+str(exc.seconds)
                    await save(job,token)
            return {}
        if action=='test':
            ts=validated(data,True)
            try:
                await asyncio.wait_for(telegram(job,token,ts),35)
            except Exception as exc:
                raise HTTPException(502,'Ошибка Telegram: '+type(exc).__name__)
            return job
        if data.get('id')!=job.get('id'):
            raise HTTPException(409,'Обновите состояние кампании.')
        if action=='start' and state in ('empty','done','cancelled'):
            job=validated(data)
        elif action=='pause' and state=='running':
            job['status']='paused'
        elif action=='resume' and state=='paused':
            job.update(status='done' if len(job['users'])==len(job['log']) else 'running',error='')
        elif action=='cancel' and state=='paused':
            job['status']='cancelled'
        else:
            raise HTTPException(409,'Действие недоступно. Обновите состояние.')
        await save(job,token)
        return job
    finally:
        await redis('EVAL',"if redis.call('get',KEYS[1])==ARGV[1] then return redis.call('del',KEYS[1]) end",1,LOCK,token)

@app.get('/api/tick')
async def tick(request:Request):
    auth(request,'CRON_SECRET')
    return JSONResponse(await execute('tick',{}),headers={'Cache-Control':'no-store'})

@app.post('/api/control')
async def control(request:Request):
    auth(request,'ADMIN_KEY')
    if len(await request.body())>400000:
        raise HTTPException(413,'Слишком большой запрос.')
    try:
        data=await request.json()
        action=data['action']
        if action not in ('status','start','pause','resume','cancel','test'):
            raise ValueError()
        return JSONResponse(await execute(action,data),headers={'Cache-Control':'no-store'})
    except HTTPException:
        raise
    except (TypeError,ValueError,KeyError):
        raise HTTPException(400,'Проверьте данные формы и переменные Vercel.')
    except Exception:
        raise HTTPException(503,'Проверьте подключение к Redis и переменные Vercel.')
