"""Experimental local reservation state machine. No Meta or network calls.

This is an offline SQLite test fixture, not a durable hosted publisher. An
unresolved reservation is never released or retried automatically. Production
needs a separately authenticated atomic shared ledger and reconciliation.
"""
import datetime as dt
import hashlib
import re
import sqlite3

TRANSITIONS={('reserved','creating'),('creating','created'),('created','uploading'),
             ('uploading','uploaded'),('uploaded','publishing'),
             ('publishing','observed'),('observed','published')}

class PublicationBlocked(RuntimeError):pass


def initialize(db):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS slots (
       day TEXT NOT NULL, slot INTEGER NOT NULL CHECK(slot IN (1,2)),
       digest TEXT NOT NULL CHECK(length(digest)=64),
       state TEXT NOT NULL, container TEXT, media TEXT,
       PRIMARY KEY (day,slot));
    CREATE TRIGGER IF NOT EXISTS slots_no_delete BEFORE DELETE ON slots
       BEGIN SELECT RAISE(ABORT,'reservations cannot be deleted'); END;
    CREATE TRIGGER IF NOT EXISTS slots_identity_fixed BEFORE UPDATE ON slots
       WHEN OLD.day<>NEW.day OR OLD.slot<>NEW.slot OR OLD.digest<>NEW.digest
       BEGIN SELECT RAISE(ABORT,'reservation identity is immutable'); END;
    CREATE TRIGGER IF NOT EXISTS slots_forward_only BEFORE UPDATE ON slots
       WHEN NOT ((OLD.state='reserved' AND NEW.state='creating') OR
                 (OLD.state='creating' AND NEW.state='created') OR
                 (OLD.state='created' AND NEW.state='uploading') OR
                 (OLD.state='uploading' AND NEW.state='uploaded') OR
                 (OLD.state='uploaded' AND NEW.state='publishing') OR
                 (OLD.state='publishing' AND NEW.state='observed') OR
                 (OLD.state='observed' AND NEW.state='published'))
       BEGIN SELECT RAISE(ABORT,'invalid state transition'); END;
    ''')
    db.commit()


def reserve(db,day,slot,video):
    try:
        if not isinstance(day,str) or dt.date.fromisoformat(day).isoformat()!=day:raise ValueError()
    except (TypeError,ValueError):raise ValueError('Invalid day') from None
    if type(slot) is not int or slot not in (1,2):raise ValueError('Invalid slot')
    if not isinstance(video,bytes) or not video:raise ValueError('Video bytes required')
    digest=hashlib.sha256(video).hexdigest()
    try:
        db.execute('INSERT INTO slots(day,slot,digest,state) VALUES(?,?,?,?)',(day,slot,digest,'reserved'));db.commit()
    except sqlite3.IntegrityError:
        db.rollback();raise PublicationBlocked('Slot already reserved; reconcile, never automatically retry') from None
    return digest


def transition(db,day,slot,old,new,*,container=None,media=None):
    if (old,new) not in TRANSITIONS:raise ValueError('Invalid state transition')
    if new=='created':
        if not isinstance(container,str) or not re.fullmatch(r'\d{1,32}',container):raise ValueError('Container ID required')
    elif container is not None:raise ValueError('Unexpected container')
    if new=='observed':
        if not isinstance(media,str) or not re.fullmatch(r'\d{1,32}',media):raise ValueError('Observed media ID required')
    elif media is not None:raise ValueError('Unexpected media')
    cursor=db.execute('UPDATE slots SET state=?,container=COALESCE(?,container),media=COALESCE(?,media) WHERE day=? AND slot=? AND state=?',(new,container,media,day,slot,old))
    if cursor.rowcount!=1:
        db.rollback();raise PublicationBlocked('State unknown or changed; reconcile without retry')
    db.commit()


def publish_once(db,day,slot,video,*,send,confirm):
    """Single send after a committed publishing claim; no retry on any failure.

    Testing primitive ONLY; does not create or upload a container, audit sources,
    authenticate calls, reconcile Meta or establish rights. Callbacks in tests
    are synthetic. A crash after send is permanently ambiguous.
    """
    if not callable(send) or not callable(confirm):raise ValueError('Callbacks required')
    row=db.execute('SELECT digest,state,container FROM slots WHERE day=? AND slot=?',(day,slot)).fetchone()
    if not row or row[1]!='uploaded' or not isinstance(video,bytes) or hashlib.sha256(video).hexdigest()!=row[0] or not row[2]:
        raise PublicationBlocked('Upload identity or state not verified')
    transition(db,day,slot,'uploaded','publishing')
    try: media=send(row[2])
    except Exception:raise PublicationBlocked('Publish result ambiguous; do not retry') from None
    if not isinstance(media,str) or not re.fullmatch(r'\d{1,32}',media):raise PublicationBlocked('Publish result ambiguous; do not retry')
    transition(db,day,slot,'publishing','observed',media=media)
    try:confirmed=confirm(row[2],media)
    except Exception:raise PublicationBlocked('Publication not confirmed; reconcile') from None
    if confirmed is not True:raise PublicationBlocked('Publication not confirmed; reconcile')
    transition(db,day,slot,'observed','published')
    return {'published':True,'media_id':media}
