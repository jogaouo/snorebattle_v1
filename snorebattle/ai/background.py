"""非阻塞的背景程序管道；主執行緒只排工作、收結果。"""
import json,queue,subprocess,sys,threading
from pathlib import Path
from .worker import encode_observation

class BackgroundAgent:
    def __init__(self,profile,seed,*,entry=None):
        self.closed=False;self.busy=False;self.ready=False;self.serial=0;self.request=None
        self.inbox=queue.Queue();self.outbox=queue.Queue();self.stderr=[]
        entry=Path(entry) if entry else Path(__file__).resolve().parents[2]/'ai_worker.py'
        if not entry.is_file():raise OSError('找不到背景運算程式：'+str(entry))
        options=dict(stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',bufsize=1,cwd=str(entry.parent))
        if sys.platform=='win32':options['creationflags']=subprocess.CREATE_NO_WINDOW
        self.process=subprocess.Popen([sys.executable,'-X','utf8',str(entry)],**options)
        self.writer=threading.Thread(target=self._write,daemon=True);self.reader=threading.Thread(target=self._read,daemon=True)
        self.error_reader=threading.Thread(target=self._read_errors,daemon=True)
        self.writer.start();self.reader.start();self.error_reader.start()
        self.outbox.put(dict(type='init',profile=profile,seed=seed))
    def _write(self):
        try:
            while not self.closed:
                data=self.outbox.get()
                if data is None:return
                self.process.stdin.write(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n')
                self.process.stdin.flush()
        except (OSError,ValueError,TypeError) as error:
            if not self.closed:self.inbox.put(dict(type='error',error='背景傳送失敗：'+str(error)))
    def _read(self):
        try:
            for line in self.process.stdout:
                try:self.inbox.put(json.loads(line))
                except ValueError:self.inbox.put(dict(type='error',error='背景回應格式錯誤'))
        except (OSError,ValueError):pass
        finally:
            if not self.closed:self.inbox.put(dict(type='error',error='背景運算程序已停止'))
    def _read_errors(self):
        try:
            for line in self.process.stderr:
                self.stderr.append(line.rstrip());self.stderr[:]=self.stderr[-8:]
        except (OSError,ValueError):pass
    def submit(self,o,game_id,turn):
        if self.closed:raise ValueError('背景運算已關閉')
        if self.busy:raise ValueError('背景運算仍在進行')
        self.serial+=1;self.request=self.serial;self.busy=True
        self.outbox.put(dict(type='turn',request=self.request,game_id=game_id,turn=turn,observation=encode_observation(o)))
        return self.request
    def poll(self):
        messages=[]
        while True:
            try:message=self.inbox.get_nowait()
            except queue.Empty:break
            if message['type']=='ready':self.ready=True
            elif message['type'] in ('done','error') and message.get('request') in (None,self.request):self.busy=False
            messages.append(message)
        return messages
    def close(self):
        if self.closed:return
        self.closed=True;self.busy=False;self.outbox.put(None)
        if self.process.poll() is None:self.process.terminate()
        # 等待收尾在另一個執行緒，避免退出／切頁卡住畫面。
        threading.Thread(target=self._reap,daemon=True).start()
    def _reap(self):
        try:self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:self.process.kill();self.process.wait()
        for stream in (self.process.stdin,self.process.stdout,self.process.stderr):
            try:stream.close()
            except (OSError,ValueError):pass
