import hashlib, pathlib, sqlite3, sys, threading
import pytest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'pipeline'))
import publication_safety as p

@pytest.fixture
def db():
    d=sqlite3.connect(':memory:');p.initialize(d);yield d;d.close()

def ready(db):
    p.reserve(db,'2026-01-01',1,b'fictional video')
    for before,after,kw in [('reserved','creating',{}),('creating','created',{'container':'123'}),('created','uploading',{}),('uploading','uploaded',{})]:
        p.transition(db,'2026-01-01',1,before,after,**kw)

def test_duplicate_slot_always_blocked(db):
    p.reserve(db,'2026-01-01',1,b'first')
    with pytest.raises(p.PublicationBlocked):p.reserve(db,'2026-01-01',1,b'second')
    assert db.execute('SELECT count(*) FROM slots').fetchone()[0]==1

def test_distinct_slots_permitted(db):
    p.reserve(db,'2026-01-01',1,b'a');p.reserve(db,'2026-01-01',2,b'b')
    assert db.execute('SELECT count(*) FROM slots').fetchone()[0]==2

def test_competing_reservations_across_connections(tmp_path):
    path=str(tmp_path/'slots.sqlite');d=sqlite3.connect(path);p.initialize(d);d.close()
    barrier=threading.Barrier(2);out=[]
    def claim():
        c=sqlite3.connect(path,timeout=10);barrier.wait()
        try:p.reserve(c,'2026-01-01',1,b'video');out.append('ok')
        except p.PublicationBlocked:out.append('blocked')
        finally:c.close()
    threads=[threading.Thread(target=claim) for _ in range(2)]
    for t in threads:t.start()
    for t in threads:t.join()
    assert sorted(out)==['blocked','ok']

def test_ambiguous_publish_never_auto_retries(db):
    ready(db);calls=[]
    def send(cid):calls.append(cid);raise TimeoutError()
    with pytest.raises(p.PublicationBlocked,match='ambiguous'):p.publish_once(db,'2026-01-01',1,b'fictional video',send=send,confirm=lambda *x:True)
    assert db.execute('SELECT state FROM slots').fetchone()[0]=='publishing'
    with pytest.raises(p.PublicationBlocked):p.publish_once(db,'2026-01-01',1,b'fictional video',send=send,confirm=lambda *x:True)
    assert calls==['123']

def test_published_requires_positive_confirmation(db):
    ready(db);p.publish_once(db,'2026-01-01',1,b'fictional video',send=lambda c:'999',confirm=lambda c,m:True)
    assert db.execute('SELECT state,media FROM slots').fetchone()==('published','999')

def test_unconfirmed_media_remains_observed_without_retry(db):
    ready(db)
    with pytest.raises(p.PublicationBlocked):p.publish_once(db,'2026-01-01',1,b'fictional video',send=lambda c:'999',confirm=lambda c,m:False)
    assert db.execute('SELECT state,media FROM slots').fetchone()==('observed','999')
    with pytest.raises(p.PublicationBlocked):p.publish_once(db,'2026-01-01',1,b'fictional video',send=lambda c:'999',confirm=lambda c,m:True)

def test_modified_video_blocks_before_send(db):
    ready(db);calls=[]
    with pytest.raises(p.PublicationBlocked):p.publish_once(db,'2026-01-01',1,b'changed',send=lambda c:calls.append(c),confirm=lambda *x:True)
    assert not calls

def test_no_reset_or_delete(db):
    ready(db)
    with pytest.raises(sqlite3.IntegrityError):db.execute("UPDATE slots SET state='reserved'")
    with pytest.raises(sqlite3.IntegrityError):db.execute('DELETE FROM slots')
