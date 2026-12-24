"""Real Chromium integration checks for the portable file:// app.
Run: python tests/browser_test.py (set CHROMIUM_EXECUTABLE for system Chromium).
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import unittest
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]

class BrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw=sync_playwright().start()
        options={"headless":True}
        if os.environ.get("CHROMIUM_EXECUTABLE"):
            options["executable_path"]=os.environ["CHROMIUM_EXECUTABLE"]
            options["args"]=["--no-sandbox"]
        cls.browser=cls.pw.chromium.launch(**options)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.context=self.browser.new_context(accept_downloads=True,viewport={"width":1280,"height":900})
        self.page=self.context.new_page()
        self.errors=[]
        self.requests=[]
        self.page.on("pageerror",lambda error:self.errors.append(str(error)))
        self.page.on("request",lambda request:self.requests.append(request.url))
        self.page.goto((ROOT/'ShiftLab-Monitor.html').as_uri())

    def tearDown(self):
        self.assertEqual(self.errors,[])
        self.assertFalse(any(u.startswith(('http:','https:')) for u in self.requests),self.requests)
        self.context.close()

    def upload(self,text,name='fixture.csv'):
        self.page.locator('#file').set_input_files({"name":name,"mimeType":"text/csv","buffer":text.encode()})

    def download(self,selector):
        with self.page.expect_download() as info:
            self.page.locator(selector).click()
        download=info.value
        self.assertIsNone(download.failure())
        return json.loads(Path(download.path()).read_text())

    def test_demo_decision_and_target(self):
        p=self.page
        p.locator('#demo').click()
        expect(p.locator('#report')).to_be_visible()
        expect(p.locator('#range')).to_have_text('66.67% – 83.33%')
        expect(p.locator('#status')).to_contain_text('Unresolved')
        expect(p.locator('#decisionCards')).to_contain_text('More correct labels to meet')
        p.locator('#target').fill('60')
        p.locator('#target').press('Tab')
        expect(p.locator('#status')).to_contain_text('Meets target')
        p.locator('#target').fill('')
        p.locator('#target').press('Tab')
        expect(p.locator('#error')).to_contain_text('numeric accuracy target')
        expect(p.locator('#report')).to_be_hidden()
        p.locator('#target').fill('90')
        p.locator('#target').press('Tab')
        expect(p.locator('#status')).to_contain_text('Below target')
        p.locator('#clear').click()
        expect(p.locator('#report')).to_be_hidden()

    def test_upload_review_and_report_parity(self):
        p=self.page
        f=ROOT/'examples/delayed-early.csv'
        with p.expect_file_chooser() as chooser:
            p.locator('#file').click()
        chooser.value.set_files(str(f))
        expect(p.locator('#report')).to_be_visible()
        expect(p.locator('#status')).to_contain_text('96 pending')
        p.locator('#n').fill('9')
        p.locator('#seed').fill('42')
        a=self.download('#sample')
        b=self.download('#sample')
        self.assertEqual(a,b)
        report=self.download('#save')
        cli=subprocess.run(['node',str(ROOT/'cli.js'),str(f),'80','9','42'],capture_output=True,text=True)
        self.assertEqual(cli.returncode,3)
        cli_report=json.loads(cli.stdout)
        self.assertEqual(a['records'],cli_report.pop('review'))
        self.assertEqual(a['metadata'],cli_report.pop('reviewMetadata'))
        self.assertEqual(report,cli_report)
        self.assertEqual(report['datasetSha256'],hashlib.sha256(f.read_bytes()).hexdigest())
        p.locator('#seed').fill('4294967296')
        p.locator('#sample').click()
        expect(p.locator('#error')).to_contain_text('Seed must')
        p.locator('#file').set_input_files(str(ROOT/'examples/delayed-late.csv'))
        expect(p.locator('#status')).to_contain_text('Below target')
        expect(p.locator('#sample')).to_be_disabled()

    def test_mapping_multiline_injection_and_mobile_layout(self):
        p=self.page
        self.upload('key, pred, truth, team\r\n\r\n  "a,1" , "cat" , , "<img src=x onerror=alert(1)>"\r\n"next",dog,dog,red')
        expect(p.locator('#report')).to_be_hidden()
        expect(p.locator('#mappingWarning')).to_be_visible()
        p.locator('#truth').select_option('truth')
        p.locator('#pred').select_option('pred')
        p.locator('#uid').select_option('key')
        p.locator('#grp').select_option('team')
        p.locator('#confirmMapping').click()
        expect(p.locator('#report')).to_be_visible()
        expect(p.locator('#groups')).to_contain_text('<img src=x onerror=alert(1)>')
        self.assertEqual(p.locator('#groups img').count(),0)
        p.locator('#seed').fill('0')
        review=self.download('#sample')
        self.assertEqual(review['records'],[{'record':1,'sourceLine':3,'id':'a,1'}])
        p.set_viewport_size({"width":390,"height":844})
        self.assertTrue(p.evaluate('document.documentElement.scrollWidth <= innerWidth'))
        self.upload('id,id\n1,2')
        expect(p.locator('#report')).to_be_hidden()
        expect(p.locator('#controls')).to_be_hidden()
        expect(p.locator('#error')).to_contain_text('unique, nonempty column names')
        # A second valid but unrecognized mapping must explicitly be confirmed.
        self.upload('key,pred,truth\n1,cat,cat')
        expect(p.locator('#report')).to_be_hidden()
        p.locator('#pred').select_option('pred')
        p.locator('#truth').select_option('pred')
        p.locator('#confirmMapping').click()
        expect(p.locator('#error')).to_contain_text('different')

if __name__=='__main__':
    unittest.main(verbosity=2)