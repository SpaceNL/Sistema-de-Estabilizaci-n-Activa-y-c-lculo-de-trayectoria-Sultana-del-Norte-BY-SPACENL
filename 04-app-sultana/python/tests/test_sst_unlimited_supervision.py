import io,math,subprocess,sys,threading
from types import SimpleNamespace
import pytest
from app.services import su2_runtime
from app.services.cfd import CfdRunFailure


@pytest.mark.parametrize('reason',['cancel','memory'])
def test_unlimited_deadline_still_terminates_owned_child_for_cancel_or_twelve_gib(reason,tmp_path,monkeypatch):
    import psutil
    original_popen=subprocess.Popen;original_process=psutil.Process;created=[]
    def popen(*args,**kwargs):
        process=original_popen(*args,**kwargs);created.append(process);return process
    monkeypatch.setattr(subprocess,'Popen',popen)
    if reason=='memory':
        def process(pid):
            if created and pid==created[0].pid:
                return SimpleNamespace(is_running=lambda:True,children=lambda **kw:[],
                    memory_info=lambda:SimpleNamespace(rss=13*2**30))
            return original_process(pid)
        monkeypatch.setattr(psutil,'Process',process)
    cancel=threading.Event();timer=threading.Timer(.3,cancel.set) if reason=='cancel' else None
    if timer:timer.start()
    try:
        with pytest.raises(CfdRunFailure,match='cancelado' if reason=='cancel' else 'memoria'):
            su2_runtime.supervise([sys.executable,'-c','import time; time.sleep(30)'],tmp_path,
                'unlimited laboratory regression',io.StringIO(),lambda line:None,cancel,math.inf,12)
    finally:
        if timer:timer.cancel();timer.join()
        if created and created[0].poll() is None:created[0].kill()
        if created:created[0].wait(timeout=5)
    assert created and created[0].returncode is not None
