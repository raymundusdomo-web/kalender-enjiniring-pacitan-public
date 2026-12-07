import psycopg
from psycopg.rows import dict_row
import streamlit as st

def connect():
    return psycopg.connect(st.secrets["DATABASE_URL"], row_factory=dict_row, connect_timeout=10)

@st.cache_resource
def initialize():
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(20270101)")
        db.execute("""CREATE TABLE IF NOT EXISTS kalender_tasks (
            id BIGSERIAL PRIMARY KEY, utama TEXT NOT NULL, sub TEXT NOT NULL,
            bidang TEXT NOT NULL, pic TEXT NOT NULL, mulai TEXT NOT NULL,
            tenggat TEXT NOT NULL CHECK(tenggat >= mulai), selesai INTEGER NOT NULL,
            versi INTEGER NOT NULL DEFAULT 1)""")
    return True

def tasks():
    initialize()
    with connect() as db:
        return [dict(r) for r in db.execute("SELECT * FROM kalender_tasks ORDER BY tenggat, id")]

def save(values, task_id=None, version=None):
    with connect() as db:
        if task_id is None:
            db.execute("INSERT INTO kalender_tasks (utama,sub,bidang,pic,mulai,tenggat,selesai) VALUES (%s,%s,%s,%s,%s,%s,%s)", values)
        else:
            changed = db.execute("""UPDATE kalender_tasks SET utama=%s,sub=%s,bidang=%s,pic=%s,mulai=%s,
                tenggat=%s,selesai=%s,versi=versi+1 WHERE id=%s AND versi=%s""", (*values, task_id, version))
            if changed.rowcount != 1:
                raise ValueError("Pekerjaan sudah diperbarui pengguna lain. Muat ulang formulir sebelum mengedit kembali.")
