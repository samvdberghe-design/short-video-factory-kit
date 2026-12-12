import socket,subprocess,sys,shutil,webbrowser
from pathlib import Path
root=Path(__file__).resolve().parent
for port,cmd,label in [(9155,[sys.executable,'review_bridge.py'],'bridge'),(9154,[shutil.which('npx.cmd'),'remotion','studio','--port=9154','--no-open'],'studio')]:
 with socket.socket() as s:
  if s.connect_ex(('127.0.0.1',port))==0:continue
 subprocess.Popen(cmd,cwd=root,creationflags=subprocess.CREATE_NO_WINDOW,stdout=(root/(label+'.stdout.log')).open('a'),stderr=(root/(label+'.stderr.log')).open('a'))
webbrowser.open('http://localhost:9154/')
