from datetime import datetime, timedelta, timezone
from psycopg.types.json import Jsonb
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
        db.execute("ALTER TABLE kalender_tasks ADD COLUMN IF NOT EXISTS remark TEXT NOT NULL DEFAULT ''")
        db.execute("""CREATE TABLE IF NOT EXISTS kalender_audit (
            id BIGSERIAL PRIMARY KEY, task_id BIGINT NOT NULL REFERENCES kalender_tasks(id),
            waktu TIMESTAMPTZ NOT NULL DEFAULT now(), pelapor TEXT NOT NULL,
            sebelum JSONB, sesudah JSONB NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS kalender_progress (
            token UUID PRIMARY KEY, task_id BIGINT NOT NULL REFERENCES kalender_tasks(id),
            hari DATE NOT NULL, waktu TIMESTAMPTZ NOT NULL DEFAULT now(),
            penulis TEXT NOT NULL, isi TEXT NOT NULL CHECK(length(trim(isi)) BETWEEN 1 AND 2000))""")
        db.execute("CREATE INDEX IF NOT EXISTS kalender_progress_hari ON kalender_progress(hari, task_id)")
    return True

def tasks():
    initialize()
    with connect() as db:
        return [dict(r) for r in db.execute("SELECT * FROM kalender_tasks ORDER BY tenggat, id")]

def history(task_id):
    with connect() as db:
        return db.execute("""SELECT waktu, pelapor, sebelum, sesudah FROM kalender_audit
            WHERE task_id=%s ORDER BY id DESC""", (task_id,)).fetchall()

def save(values, task_id, version, actor):
    if not actor.strip():
        raise ValueError("Pilih nama pengguna yang melakukan perubahan.")
    with connect() as db:
        before = None
        if task_id is None:
            new = db.execute("""INSERT INTO kalender_tasks
                (utama,sub,bidang,pic,mulai,tenggat,selesai,remark)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""", values).fetchone()
        else:
            before = db.execute("SELECT * FROM kalender_tasks WHERE id=%s FOR UPDATE",
                                (task_id,)).fetchone()
            if not before or before["versi"] != version:
                raise ValueError("Data telah berubah. Klik Muat ulang formulir dan periksa versi terbaru.")
            new = db.execute("""UPDATE kalender_tasks SET utama=%s,sub=%s,bidang=%s,pic=%s,
                mulai=%s,tenggat=%s,selesai=%s,remark=%s,versi=versi+1 WHERE id=%s RETURNING *""",
                (*values,task_id)).fetchone()
        if new["selesai"] and not new["remark"].strip() and not (before and before["selesai"]):
            raise ValueError("Isi catatan hasil pekerjaan sebelum closing.")
        db.execute("""INSERT INTO kalender_audit (task_id,pelapor,sebelum,sesudah)
            VALUES (%s,%s,%s,%s)""", (new["id"],actor,Jsonb(before) if before else None,Jsonb(new)))

def progress_cells(year):
    with connect() as db:
        rows = db.execute("""SELECT DISTINCT task_id, hari FROM kalender_progress
            WHERE hari BETWEEN %s AND %s""", (f"{year}-01-01", f"{year}-12-31"))
        return {(r["task_id"], r["hari"]) for r in rows}

def progress_entries(task_id, day):
    with connect() as db:
        return db.execute("""SELECT waktu, penulis, isi FROM kalender_progress
            WHERE task_id=%s AND hari=%s ORDER BY waktu, token""", (task_id, day)).fetchall()

def today_wib():
    return datetime.now(timezone(timedelta(hours=7))).date()

def add_progress(task_id, day, actor, body, token):
    if day > today_wib():
        raise ValueError("Tanggal progres melewati hari ini (WIB).")
    with connect() as db:
        db.execute("""INSERT INTO kalender_progress(token,task_id,hari,penulis,isi)
            VALUES (%s,%s,%s,%s,%s) ON CONFLICT(token) DO NOTHING""",
            (token, task_id, day, actor, body.strip()))
