"""Real Chromium trained-model upload test, against the running FastAPI bridge."""
import io
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import joblib
import pandas as pd
import pytest
from sklearn.linear_model import LogisticRegression
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
PORT = 8765

@pytest.fixture(scope='module')
def server():
    # Use the actual bridge process, not a mocked HTTP route.
    proc=subprocess.Popen([sys.executable,'model_bridge.py'],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    for _ in range(120):
        try:
            with socket.create_connection(('127.0.0.1',PORT),timeout=.2):
                break
        except OSError:
            if proc.poll() is not None:
                raise RuntimeError('Bridge exited: '+proc.stdout.read().decode()[-1200:])
            time.sleep(.1)
    else:
        proc.terminate()
        raise RuntimeError('Bridge did not start')
    yield
    proc.terminate()
    try:proc.wait(timeout=5)
    except subprocess.TimeoutExpired:proc.kill()

@pytest.fixture(scope='module')
def trained_files():
    x=pd.DataFrame({'a':[-3.,-2.,-1.,1.,2.,3.],'b':[0.,0.,0.,0.,0.,0.]})
    y=pd.Series([0,0,0,1,1,1])
    model=LogisticRegression().fit(x,y)
    buf=io.BytesIO();joblib.dump(model,buf)
    data=x.copy(); data['truth']=y;data['id']=['r'+str(i) for i in range(len(data))]
    return buf.getvalue(),data.to_csv(index=False).encode()

def test_live_chromium_upload_and_report(server,trained_files):
    with sync_playwright() as pw:
        opts={'headless':True}
        if os.getenv('CHROMIUM_EXECUTABLE'):
            opts['executable_path']=os.environ['CHROMIUM_EXECUTABLE']
            opts['args']=['--no-sandbox']
        browser=pw.chromium.launch(**opts)
        page=browser.new_page(accept_downloads=True,viewport={'width':1280,'height':900})
        js_errors=[];responses=[]
        page.on('pageerror',lambda e:js_errors.append(str(e)))
        page.on('response',lambda r:responses.append((r.url,r.status)))
        page.goto('http://127.0.0.1:8765',wait_until='domcontentloaded')
        page.locator('#modelFile').set_input_files({'name':'classifier.joblib','mimeType':'application/octet-stream','buffer':trained_files[0]})
        page.locator('#featureFile').set_input_files({'name':'features.csv','mimeType':'text/csv','buffer':trained_files[1]})
        page.locator('#modelTruth').fill('truth')
        page.locator('#modelId').fill('id')
        page.locator('#trustModel').check()
        page.locator('#runModel').click()
        expect(page.locator('#report')).to_be_visible(timeout=20000)
        expect(page.locator('#status')).to_contain_text('Meets target')
        with page.expect_download() as info:
            page.locator('#save').click()
        import json
        report=json.loads(Path(info.value.path()).read_text())
        assert report['overall']['total']==6
        assert report['overall']['correct']==6
        assert not js_errors,js_errors
        assert any(u.endswith('/api/predict') and status==200 for u,status in responses)
        # All model uploads stayed local.
        assert all(u.startswith('http://127.0.0.1:8765') for u,status in responses)
        page.set_viewport_size({'width':390,'height':844})
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        browser.close()