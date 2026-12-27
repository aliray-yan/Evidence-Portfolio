"""Reopen the saved, local desktop usability exercise on this workstation."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import build_opener, ProxyHandler
import webbrowser
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / '.local' / 'hci-saved-review'
CASE = 'SA-26-9D154C8C'
PORT = 8032
BASE = f'http://localhost:{PORT}'
LINK = BASE + '/cases/' + CASE


def available():
    try:
        with build_opener(ProxyHandler({})).open(BASE + '/api/practice-check',timeout=2) as response:
            return json.load(response) == {'exercise': CASE}
    except (OSError, ValueError, URLError):
        return False


def install_reference(app):
    """A separately credited laboratory recording, available only in this saved exercise."""
    import hashlib
    from fastapi import Depends, HTTPException
    from fastapi.responses import Response
    from backend.security import user, require, REVIEWERS, case_access
    from backend.pipeline import run_ffmpeg
    manifest = json.loads((ROOT/'evaluation/visual-training/emaro-pilot-20261119.json').read_text())
    source = ROOT/'.local/datasets/exchange/emaro/pair2-trial1.m4v'
    expected = next(f['sha256'] for f in manifest['files'] if f['pair']==2 and f['trial']==1)
    if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest()!=expected:
        return
    # Remux only the verified video track. Keep its independent research clock.
    temporary = DATA/('reference-'+uuid4().hex+'.mp4')
    try:
        run_ffmpeg(['-i',str(source),'-map','0:v:0','-an','-c:v','copy','-movflags','+faststart',str(temporary)])
        media = temporary.read_bytes()
    finally:
        temporary.unlink(missing_ok=True)
    app.state.practice_reference_case = CASE
    @app.get('/api/practice-reference/{case_id}',include_in_schema=False)
    def reference(case_id:str, actor=Depends(user)):
        require(actor, REVIEWERS)
        with app.state.db.transaction() as con:
            row = case_access(con, actor, case_id)
            if case_id!=CASE or not row['test_recording']:
                raise HTTPException(404,'Staged reference unavailable.')
            app.state.db.audit(con,actor['id'],'practice.staged_reference_view',case_id,
                               {'publisher':'EmaroLab','pair':2,'trial':1,'source_sha256':expected})
        return Response(media,media_type='video/mp4',headers={'Cache-Control':'no-store'})
    app.router.routes.insert(0,app.router.routes.pop())


def serve():
    os.chdir(ROOT)
    sys.path.insert(0,str(ROOT))
    os.environ.update(SENTINEL_DATA_DIR=str(DATA), SENTINEL_DEMO='1', SENTINEL_WORKERS='1',
                      OPENROUTER_API_KEY='', SENTINEL_OPENROUTER_REAL_CASES='0', SENTINEL_NOTIFICATION_URL='',
                      HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
    from backend.main import app
    import uvicorn
    install_reference(app)
    # The SPA fallback is registered last. Keep this marker ahead of it so a
    # different server on the same port cannot be mistaken for this exercise.
    @app.get('/api/practice-check',include_in_schema=False)
    def practice_check():
        return {'exercise': CASE}
    app.router.routes.insert(0,app.router.routes.pop())
    uvicorn.run(app,host='127.0.0.1',port=PORT,access_log=False)


def open_practice(open_browser):
    if not (DATA/'sentinel.db').is_file() or not (DATA/'media.key').is_file():
        sys.exit('The staged exercise is missing on this workstation. See docs/DESKTOP_REVIEW_TEST.md.')
    if not available():
        with (DATA/'practice-server.log').open('a',encoding='utf-8') as log:
            child = subprocess.Popen([sys.executable,__file__,'--serve'],cwd=ROOT,stdin=subprocess.DEVNULL,
                                     stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        for _ in range(80):
            if available():
                break
            if child.poll() is not None:
                sys.exit('The practice server stopped. Check .local/hci-saved-review/practice-server.log.')
            time.sleep(.5)
        else:
            sys.exit('The practice server is still starting. Reopen the launcher in a moment.')
    print('Saved review exercise:',LINK)
    if open_browser:
        webbrowser.open(LINK)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serve',action='store_true')
    parser.add_argument('--no-browser',action='store_true')
    args = parser.parse_args()
    if args.serve:
        serve()
    else:
        open_practice(not args.no_browser)
