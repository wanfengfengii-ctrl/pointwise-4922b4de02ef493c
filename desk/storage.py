import sqlite3
from contextlib import contextmanager


def connect_database(database):
    db = sqlite3.connect(database, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


@contextmanager
def _transaction(database, write):
    db = connect_database(database)
    try:
        if write:
            db.execute('BEGIN IMMEDIATE')
        else:
            db.execute('PRAGMA query_only = ON')
            db.execute('BEGIN')
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def read_transaction(database):
    return _transaction(database, write=False)


def write_transaction(database):
    return _transaction(database, write=True)
