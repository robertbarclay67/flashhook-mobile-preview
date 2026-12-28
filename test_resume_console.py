import unittest,ctypes,sys,os
from unittest.mock import patch,Mock
from copy import deepcopy
import Resume322 as r
from pathlib import Path
pids=[100,110,121,131]
def fixtures():
    return [dict(id=pid,parent=(pids+[999])[i+1],session=1,base=i%2==0,venv=i%2==1,
                 start=123456789123456780-(0,5000,9990000000,9990008000)[i],server=i<2,
                 kids=[dict(id=pids[i-1],name='python.exe',osHost=False)] if i else [])
                 for i,pid in enumerate(pids)]
def add_host(rows):
    rows[3]['kids'].append(dict(id=150,name='conhost.exe',osHost=True))
    return rows
class TestChain(unittest.TestCase):
    def test_pairs(self):
        self.assertEqual(r.check_chain(fixtures()),(pids,[]))
        self.assertEqual(r.check_chain(add_host(fixtures())),(pids,[150]))
    def test_deny(self):
        for i in range(4):
            for key,val in [('id',0),('session',3),('server',i>=2),('base',i%2!=0),('venv',i%2==0),('start',1),('kids', [dict(id=123,name='conhost.exe',osHost=False)])]:
                rows=fixtures()
                rows[i][key]=val
                with self.subTest(i=i,key=key),self.assertRaises(RuntimeError):r.check_chain(rows)
            rows=fixtures()
            rows[i]['kids'].append(dict(id=196,name='other.exe',osHost=False))
            with self.assertRaisesRegex(r.Busy,'other.exe PID 196'):r.check_chain(rows)
        with self.assertRaises(RuntimeError):r.check_chain(add_host(add_host(fixtures())))
    def test_ownership(self):
        r.a=Mock()
        r.a.owner_ids.side_effect=[{100},{121},{100},{123}]
        rows=fixtures()
        ok=Mock(returncode=0,stdout=r.json.dumps(add_host(rows)).encode())
        with patch.object(r.sp,'run',return_value=ok),patch.object(r,'console') as sig:
            s=dict(package='sample',state='sample')
            prior=r.inventory(Path('.'),s)
            with self.assertRaisesRegex(RuntimeError,'Lock ownership'):r.stop(Path('.'),s,prior)
            sig.assert_not_called()
    def test_busy(self):
        r.a=Mock()
        with patch.object(r,'inventory',return_value=[1]),patch.object(r,'console') as sig:
            r.a.validate_host.side_effect=RuntimeError('busy')
            with self.assertRaisesRegex(RuntimeError,'busy'):r.stop(Path('.'),{},[1])
            sig.assert_not_called()
    def test_signal(self):
        rows=fixtures()
        def times(h,t,*_):
            ft=rows[pids.index(h.value)]['start']
            t._obj.dwHighDateTime=ft>>32
            t._obj.dwLowDateTime=ft&0xffffffff
            return 1
        for mode,extra,live,send in [('inspect',[],258,False),('send',[900],258,False),('send',[],0,False),('send',[],258,True)]:
            k=Mock()
            k.OpenProcess.side_effect=lambda access,inh,pid:pid
            k.GetProcessTimes.side_effect=times
            k.WaitForSingleObject.return_value=live
            def clients(buf,n):
                allp=pids+[os.getpid()]+extra
                buf[:len(allp)]=allp
                return len(allp)
            k.GetConsoleProcessList.side_effect=clients
            with patch.object(ctypes,'WinDLL',create=True,return_value=k), patch.object(sys,'argv',['-c',mode]+[str(x['id'])+':'+str(x['start']) for x in rows]),patch.object(r.time,'sleep'):
                try:exec(r.CONSOLE,{})
                except SystemExit as e:self.assertIn(e.code,(12,16))
                self.assertEqual(k.GenerateConsoleCtrlEvent.call_count,int(send))
if __name__=='__main__':unittest.main()
