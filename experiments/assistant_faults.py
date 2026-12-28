"""Stop only this lab's assistant, then replace its listener with controlled HTTP failures."""
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import time
from bench import db, metadata, save, wait
from common import api, login
from market_lab import Lab, key
from nodes import demo, ensure_lab, fetch, pay


class Partial(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers['Content-Length']))
        self.send_response(200)
        self.send_header('Content-Type','application/x-ndjson')
        self.end_headers()
        self.wfile.write(b'{"type":"res')
        self.wfile.flush()
        if self.server.slow:
            self.server.entered.release()
            self.server.abort.wait(35)


def ask():
    start=time.monotonic()
    reply=api('/chat',dict(message='附近有抱石馆吗',consent=True),buyer,503)
    return dict(message=reply['message'],ms=round(1000*(time.monotonic()-start),2))


if __name__=='__main__':
    ensure_lab()
    assert demo['owned']('assistant') and demo['healthy']('assistant')
    result=dict(meta=metadata())
    with Lab(8) as lab:
        buyer=lab.users[0]
        platform=login('platform')
        demo['stop'](['assistant'])
        try:
            result['offline']=ask()
            assert fetch('/public/shops?size=2')
            order=pay(lab,1,key())
            card=int(db(f'SELECT id FROM cards WHERE order_id={order}'))
            visit=lab.merch('/verify',dict(cardId=card,requestId=key()))['visit']['id']
            assert fetch('/platform/events?orderId='+str(order),platform)['order']['cardId']==card
            fetch(f'/platform/shops/{lab.shop}/publish',platform,dict(published=False))
            fetch(f'/public/shops/{lab.shop}',status=404)
            fetch(f'/platform/shops/{lab.shop}/publish',platform,dict(published=True))
            result['core']=dict(order=order,card=card,visit=visit,unpublish=404)
            with ThreadingHTTPServer(('127.0.0.1',18741),Partial) as server:
                server.slow=False
                server.entered=threading.Semaphore(0)
                server.abort=threading.Event()
                thread=threading.Thread(target=server.serve_forever,daemon=True)
                thread.start()
                try:
                    result['incomplete']=ask()
                    server.slow=True
                    with ThreadPoolExecutor(6) as pool:
                        futures=[pool.submit(ask) for _ in range(6)]
                        assert all(server.entered.acquire(timeout=8) for _ in futures)
                        result['overflow']=ask()
                        assert '繁忙' in result['overflow']['message']
                        assert fetch('/public/shops/1',port=18740)['id']==1
                        result['stalled']=[f.result(timeout=34) for f in futures]
                finally:
                    server.abort.set()
                    server.shutdown()
                    thread.join()
            result['activeGrants']=int(db('SELECT COUNT(*) FROM guide_grants'))
            assert result['activeGrants']==0
        finally:
            demo['start']('assistant')
        result['restored']=api('/chat',dict(message='杭州明天下午抱石'))['trace']['status']
        save('assistant-faults.json',result)
        print('PASS unavailable, truncated stream, saturated assistant, grant cleanup and core flows',result['core'])
