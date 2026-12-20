import json, tempfile, unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from training_data_sync import start_data_sync, write_days

class ExportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.day = {'date':'2026-12-20','sessions':[{'id':'a','time':'12:00:00','revision':1,'demo':False,'curve':[[0,10],[100,12],[200,None]],'analysis':{'invalid':False,'valid_max_kgf':35.2,'valid_hold_seconds':1.4}},{'id':'sim','revision':1,'demo':True,'curve':[[0,80]],'analysis':{'invalid':False,'valid_max_kgf':80,'valid_hold_seconds':2}}], 'workout_summaries':[{'id':'w','revision':1,'days':{'2026-12-20':{'aboveMs':2000,'observedMs':3000}}}]}
    def tearDown(self): self.tmp.cleanup()
    def read(self): return json.loads((self.folder/'2026-12-20.json').read_text(encoding='utf-8'))
    def test_write_merge_and_corruption(self):
        write_days(self.folder,[self.day]); data=self.read()
        self.assertEqual(data['daily_summary']['valid_max_kgf'],35.2)
        self.assertEqual(data['daily_summary']['target_reached_seconds'],2)
        self.assertEqual(next(x for x in data['sessions'] if x['id']=='a')['curve'][-1],[200,None])
        later={'date':self.day['date'],'sessions':[{'id':'a','revision':2,'curve':[[0,42]],'analysis':{'invalid':False,'valid_max_kgf':42,'valid_hold_seconds':1.5}}], 'workout_summaries':[]}
        write_days(self.folder,[later]);self.assertEqual(len(self.read()['sessions']),2);self.assertEqual(self.read()['daily_summary']['valid_max_kgf'],42)
        write_days(self.folder,[self.day]);self.assertEqual(self.read()['daily_summary']['valid_max_kgf'],42)
        p=self.folder/'2026-12-20.json';p.write_text('not json',encoding='utf-8')
        with self.assertRaises(ValueError):write_days(self.folder,[self.day])
        self.assertEqual(p.read_text(encoding='utf-8'),'not json')
    def test_invalid_date_and_duplicate(self):
        with self.assertRaises(ValueError):write_days(self.folder,[dict(self.day,date='../outside')])
        with self.assertRaises(ValueError):write_days(self.folder,[self.day,self.day])
        self.assertFalse((self.folder/'2026-12-20.json').exists())
    def test_completion_state_versions_and_json(self):
        done = dict(self.day, completion={"completed": True, "updated_at_ms": 100})
        write_days(self.folder, [done])
        self.assertTrue(self.read()['completion']['completed'])
        self.assertTrue(json.loads((self.folder/'完成状态.json').read_text(encoding='utf-8'))['2026-12-20']['completed'])
        undone = dict(self.day, completion={"completed": False, "updated_at_ms": 200})
        write_days(self.folder, [undone])
        self.assertFalse(self.read()['completion']['completed'])
        write_days(self.folder, [done])
        self.assertFalse(self.read()['completion']['completed'], 'older synchronization must not restore a removed check')
        server, config = start_data_sync(self.folder)
        try: self.assertFalse(config['completion']['2026-12-20']['completed'])
        finally: server.shutdown();server.server_close()
    def test_loopback_auth_and_write(self):
        server,config=start_data_sync(self.folder)
        try:
            self.assertTrue((self.folder/'数据格式说明.md').exists())
            payload=json.dumps({'days':[self.day]}).encode()
            def call(token,origin='null'):
                return urlopen(Request(config['url'],data=payload,headers={'Origin':origin,'Content-Type':'application/json','X-CA-Token':token}),timeout=5)
            with self.assertRaises(HTTPError) as bad:call('wrong')
            self.assertEqual(bad.exception.code,403)
            with self.assertRaises(HTTPError) as bad:call(config['token'],'https://example.com')
            self.assertEqual(bad.exception.code,403)
            with call(config['token']) as ok:self.assertEqual(json.load(ok)['days'],1)
            self.assertEqual(self.read()['daily_summary']['valid_max_kgf'],35.2)
        finally:server.shutdown();server.server_close()

if __name__=='__main__':unittest.main()
