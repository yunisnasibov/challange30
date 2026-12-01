"""Instance locking without opening the user's database or startup registry."""
import os
import hashlib
from pathlib import Path
import subprocess
import sys
import time

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication
from PySide6.QtNetwork import QLocalServer
import pytest

from challenge30.app import instance_lock


@pytest.fixture(scope='module')
def application():
    app=QApplication.instance() or QApplication([])
    yield app


def test_second_instance_cannot_claim_same_data_directory(application,tmp_path):
    first=instance_lock(tmp_path)
    assert first is not None
    try:
        assert first.staleLockTime()==0
        assert instance_lock(tmp_path) is None
    finally:
        first.unlock()
    restarted=instance_lock(tmp_path)
    assert restarted is not None
    restarted.unlock()


def test_distinct_data_directories_have_independent_instances(application,tmp_path):
    (tmp_path/'other').mkdir()
    first=instance_lock(tmp_path)
    second=instance_lock(tmp_path/'other')
    try:
        assert first is not None and second is not None
    finally:
        if first:first.unlock()
        if second:second.unlock()


def test_crashed_process_lock_is_recoverable(application,tmp_path):
    project=Path(__file__).resolve().parents[1]
    child='''
import os,sys
from PySide6.QtCore import QCoreApplication
from challenge30.app import instance_lock
app=QCoreApplication([])
lock=instance_lock(sys.argv[1])
os._exit(0 if lock is not None else 2)
'''
    subprocess.run([sys.executable,'-B','-c',child,str(tmp_path)],cwd=project,check=True,timeout=20)
    assert (tmp_path/'challenge30.lock').is_file()
    recovered=instance_lock(tmp_path)
    assert recovered is not None
    recovered.unlock()


def test_upgrade_respects_running_legacy_instance(application,tmp_path):
    """A pre-file-lock release must not have its IPC endpoint replaced."""
    name='Challenge30-'+hashlib.sha256(str(tmp_path.resolve()).lower().encode()).hexdigest()[:20]
    server=QLocalServer()
    assert server.listen(name)
    clients=[]
    received=[]
    def accept():
        client=server.nextPendingConnection()
        clients.append(client)
        client.readyRead.connect(lambda:received.append(bytes(client.readAll())))
        if client.bytesAvailable():received.append(bytes(client.readAll()))
    server.newConnection.connect(accept)
    try:
        child=subprocess.Popen([sys.executable,'-B','-m','challenge30','--data-dir',str(tmp_path),'--smoke-test'],
                               cwd=Path(__file__).resolve().parents[1],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            deadline=time.monotonic()+20
            while child.poll() is None and time.monotonic()<deadline:
                application.processEvents();time.sleep(.005)
            if child.poll() is None:child.kill()
            stdout,stderr=child.communicate(timeout=5)
            application.processEvents()
            assert child.returncode==0,stderr.decode(errors='replace')
        finally:
            if child.poll() is None:child.kill();child.wait(timeout=5)
        assert not (tmp_path/'challenge30.sqlite3').exists()
        assert b''.join(received)==b'open'
    finally:
        for client in clients:client.close()
        server.close()
    lock=instance_lock(tmp_path)
    assert lock is not None
    lock.unlock()
