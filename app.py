from uuid import UUID
from pathlib import Path
from tempfile import TemporaryDirectory
import streamlit.components.v1 as components
from db import today_wib, progress_cells, progress_entries, add_progress
import calendar
from hashlib import sha256
from datetime import date, datetime, timezone, timedelta
from html import escape
import psycopg
import streamlit as st
from kalender_kerja import keterangan
from db import tasks, save, history

st.set_page_config(page_title="Kalender Enjiniring", layout="wide")
BIDANG = ["SO", "MMRK", "CBM"]
try:
    PIC = list(st.secrets["PIC"])
    configured = bool(st.secrets["DATABASE_URL"]) and bool(PIC)
except (KeyError, FileNotFoundError):
    configured = False
if not configured:
    st.info("Kalender menunggu pengaturan DATABASE_URL dan PIC di Streamlit Secrets.")
    st.stop()
BULAN = "Januari Februari Maret April Mei Juni Juli Agustus September Oktober November Desember".split()
today = datetime.now(timezone(timedelta(hours=7))).date()

def group_key(name):
    return " ".join(name.split()).casefold()

def group_hue(name):
    key = group_key(name)
    fixed = {"ai 2027": 210, "mpi": 275}
    return fixed.get(key, int.from_bytes(sha256(key.encode()).digest()[:2], "big") % 360)

GRID_HTML = r"""<!DOCTYPE html><html lang="id"><meta charset="utf-8"><style>
*{box-sizing:border-box}body{font:14px system-ui,sans-serif;margin:0;color:#19232b;background:white}h4{margin:12px 0}
.grip{position:absolute;right:0;top:0;bottom:0;width:12px;cursor:col-resize;touch-action:none;border-right:3px double white}
.grip:focus-visible{outline:2px solid orange}body.dragging{user-select:none;cursor:col-resize}
.daycell button{padding:0;border:none;background:transparent;cursor:pointer;font:inherit}
.daily thead th:first-child{position:sticky;z-index:2}.daily tbody th:first-child{z-index:1}
[hidden]{display:none!important}
.group button{background:transparent;border:0;color:inherit;font:inherit;text-align:left;width:100%;cursor:pointer}
.group button::before{content:"▸ ";}.group button[aria-expanded="true"]::before{content:"▾ ";}
</style><main id="map"></main><script>
const map=document.getElementById("map");
const send=(type,data={})=>parent.postMessage({isStreamlitMessage:true,type,...data},"*");
let width=360, previous="", drag=null;
try {width=Number(localStorage.getItem("pacitan.column"))||360} catch {}
function resize(value){
  width=Math.min(800,Math.max(160,Math.round(value)));
  map.style.setProperty("--task-width",width+"px");
}
resize(width);
function saveWidth(){try{localStorage.setItem("pacitan.column",width)}catch{}}
map.addEventListener("pointerdown",e=>{
  const grip=e.target.closest(".grip"); if(!grip)return;
  e.preventDefault();grip.setPointerCapture(e.pointerId);
  drag={x:e.clientX,width,id:e.pointerId};document.body.classList.add("dragging");
});
map.addEventListener("pointermove",e=>{if(drag&&drag.id===e.pointerId)resize(drag.width+e.clientX-drag.x)});
function end(){if(drag){saveWidth();drag=null;document.body.classList.remove("dragging")}}
map.addEventListener("lostpointercapture",end);
map.addEventListener("keydown",e=>{
  if(e.target.matches(".grip")&&["ArrowLeft","ArrowRight"].includes(e.key)){
    e.preventDefault();resize(width+(e.key==="ArrowLeft"?-10:10));saveWidth();
  }
});
const openGroups = new Set();
function toggleRows(button, open) {
  button.setAttribute("aria-expanded", String(open));
  let row = button.closest("tr").nextElementSibling;
  while (row && !row.classList.contains("group")) {
    row.hidden = !open;
    row = row.nextElementSibling;
  }
}
map.addEventListener("click",e=>{
  const button = e.target.closest("button[data-group]");
  if (button) {
    const key = button.dataset.group;
    const open = !openGroups.has(key);
    if (open) openGroups.add(key); else openGroups.delete(key);
    toggleRows(button, open);
    return;
  }
  const cell=e.target.closest("button[data-day]");if(!cell)return;
  send("streamlit:setComponentValue",{dataType:"json",value:{id:cell.dataset.id,day:cell.dataset.day,nonce:crypto.randomUUID()}});
});
new ResizeObserver(()=>send("streamlit:setFrameHeight",{height:Math.ceil(map.getBoundingClientRect().height)+4})).observe(map);
window.addEventListener("message",e=>{
  if(e.source!==parent||e.data.type!=="streamlit:render")return;
  const html=e.data.args.markup;
  if(html!==previous){const offsets=Array.from(map.querySelectorAll(".daily"),el=>el.scrollLeft);
    map.innerHTML=html;
    for (const button of map.querySelectorAll("button[data-group]")) {
      if (openGroups.has(button.dataset.group)) toggleRows(button, true);
    } map.querySelectorAll(".daily").forEach((el,i)=>el.scrollLeft=offsets[i]||0);previous=html}
});
send("streamlit:componentReady",{apiVersion:1});
</script></html>
"""

@st.cache_resource
def component_assets(html):
    directory = TemporaryDirectory(prefix="pacitan-grid-")
    (Path(directory.name) / "index.html").write_text(html, encoding="utf-8")
    return directory

render_grid = components.declare_component("pacitan_grid_" + sha256(GRID_HTML.encode()).hexdigest()[:12], path=component_assets(GRID_HTML).name)

def group_dates(tasks):
    spans = {}
    for task in tasks:
        key = group_key(task["utama"])
        start, end = task["mulai"], task["tenggat"]
        first, last = spans.get(key, (start, end))
        spans[key] = (min(first, start), max(last, end))
    return spans


def month_table(year, month, rows, marked, marked_months, spans):
    cutoff = today_wib()
    dates = [date(year, month, d) for d in range(1, calendar.monthrange(year, month)[1] + 1)]
    parts = ['<div class="daily"><table><thead><tr><th>Pekerjaan utama / PIC<span class="grip" tabindex="0" role="separator" aria-orientation="vertical" aria-label="Atur lebar kolom" title="Tarik untuk mengatur lebar kolom"></span></th>']
    for day in dates:
        note = keterangan(day)
        kind = "holiday" if "Libur nasional" in note else "leave" if "Cuti bersama" in note else "weekend" if note else ""
        weekday = ("Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min")[day.weekday()]
        parts.append(f'<th class="{kind}" title="{day:%d/%m/%Y} {note}">{day.day}<br><small>{weekday}</small></th>')
    parts.append("</tr></thead><tbody>")
    group = None
    for r in rows:
        start, end = (date.fromisoformat(r[k]) for k in ("mulai", "tenggat"))
        if (end < dates[0] or start > dates[-1]) and (r["id"], month) not in marked_months:
            continue
        style = f'--h:{group_hue(r["utama"])}'
        if group_key(r["utama"]) != group:
            group = group_key(r["utama"])
            first, last = map(date.fromisoformat, spans[group])
            parts.append(
                f'<tr class="group" style="{style}"><th><button type="button" '
                f'data-group="{year}-{month}-{escape(group, quote=True)}" aria-expanded="false">'
                f'{escape(r["utama"])}<br><small>Terbit {first:%d/%m/%Y} · Target selesai {last:%d/%m/%Y}</small>'
                '</button></th>'
            )
            for day in dates:
                kind = "due" if day == last else "active" if first <= day <= last else ""
                symbol = "◆" if day == last else ""
                parts.append(f'<td class="{kind}">{symbol}</td>')
            parts.append("</tr>")
        parts.append(f'<tr hidden style="{style}"><th>{escape(r["sub"])}<br><small>{escape(r["bidang"])} · {escape(r["pic"])} · {label(r)} · {start:%d/%m/%Y} – {end:%d/%m/%Y}</small></th>')
        for day in dates:
            kind = "due" if day == end else "active" if start <= day < end else ""
            mark = "◆" if day == end else ""
            has_note = (r["id"], day) in marked
            flag = " with-note" if has_note else ""
            desc = "Lihat progres" if has_note else "Tambah progres"
            title = escape(f"{desc} · {r['sub']} · {day:%d/%m/%Y} {keterangan(day)}")
            if day <= cutoff or has_note:
                content = (f'<button type="button" data-id="{int(r["id"])}" data-day="{day.isoformat()}" '
                           f'aria-label="{title}" title="{title}">{mark}</button>')
            else:
                content = mark
            parts.append(f'<td class="daycell {kind}{flag}">{content}</td>')

        parts.append("</tr>")
    if group is None:
        parts.append(f'<tr><td colspan="{len(dates)+1}">Belum ada pekerjaan pada bulan ini untuk filter terpilih.</td></tr>')
    return "".join(parts) + "</tbody></table></div>"

def days(row):
    return (date.fromisoformat(row["tenggat"]) - datetime.now(timezone(timedelta(hours=7))).date()).days

def label(row):
    n = days(row)
    if row["selesai"]:
        return "Selesai"
    if n < 0:
        return f"Terlambat {abs(n)} hari"
    return "Hari ini" if n == 0 else f"H−{n}"

st.caption("PLN NUSANTARA POWER  /  UP PACITAN")
st.title("Kalender Enjiniring")
page = st.sidebar.radio("Menu", ["Kalender", "Tambah pekerjaan", "Ubah pekerjaan"])
if message := st.session_state.pop("message", None):
    st.success(message)
rows = tasks()
@st.dialog("Catatan progres")
def progress_dialog(task, day, event_id):
    task_id = task["id"]
    st.text(task["sub"])
    st.caption(f"{task['utama']} · {task['bidang']} · {task['pic']} · {day:%d/%m/%Y}")
    for entry in progress_entries(task_id, day):
        with st.container(border=True):
            stamp = entry["waktu"].astimezone(timezone(timedelta(hours=7)))
            st.caption(f'{entry["penulis"]} · {stamp:%d/%m/%Y %H:%M} WIB')
            st.text(entry["isi"])
    if day > today_wib():
        st.info("Catatan lama dapat dibaca. Penambahan progres tersedia mulai tanggal tersebut (WIB).")
        return
    token = event_id
    with st.form(f"note-{token}"):
        actor = st.selectbox("Nama pencatat", PIC, index=None)
        body = st.text_area("Progres pekerjaan pada tanggal ini", max_chars=2000)
        if st.form_submit_button("Simpan catatan", type="primary"):
            if not actor or not body.strip():
                st.error("Pilih pencatat dan isi catatan progres.")
            else:
                try:
                    add_progress(task_id, day, actor, body, token)
                except ValueError as exc:
                    st.error(str(exc))
                except psycopg.Error:
                    st.error("Catatan belum terkonfirmasi. Coba simpan kembali.")
                else:
                    st.session_state.message = "Catatan progres tersimpan."
                    st.rerun()


if page != "Kalender":
    row = {}
    if page == "Ubah pekerjaan":
        if not rows:
            st.info("Belum ada pekerjaan untuk diubah.")
            st.stop()
        lookup = {r["id"]: r for r in rows}
        selected = st.selectbox("Pilih pekerjaan", lookup.keys(), format_func=lambda i: f"#{i} · {lookup[i]['sub']} · {lookup[i]['pic']}")
        if st.button("Muat ulang formulir"):
            st.session_state.pop("snapshot", None)
        if st.session_state.get("snapshot", {}).get("id") != selected:
            st.session_state.snapshot = lookup[selected].copy()
        row = st.session_state.snapshot
    form_id = f'{page}-{row.get("id")}-{row.get("versi")}-{st.session_state.get("generation", 0)}'
    st.header(page)
    if row:
        with st.expander("Detail pencatatan", expanded=False):
            if st.checkbox("Tampilkan riwayat perubahan", key=f'audit-{row["id"]}'):
                entries = []
                for event in history(row["id"]):
                    fields = {"mulai":"Tanggal mulai", "tenggat":"Deadline", "utama":"Pekerjaan utama",
                              "sub":"Sub pekerjaan", "bidang":"Sub bidang", "pic":"PIC",
                              "selesai":"Status selesai", "remark":"Catatan closing"}
                    old, new = event["sebelum"], event["sesudah"]
                    for key, name in fields.items():
                        if old is None or old.get(key) != new.get(key):
                            entries.append({"Waktu WIB":event["waktu"].astimezone(timezone(timedelta(hours=7))).strftime("%d/%m/%Y %H:%M:%S"),
                                            "Nama yang diisi":event["pelapor"], "Kolom":name,
                                            "Sebelumnya":str(old.get(key,"")) if old else "—",
                                            "Sesudah":str(new.get(key,""))})
                if entries:
                    st.dataframe(entries, hide_index=True, use_container_width=True)
                else:
                    st.caption("Belum ada perubahan tercatat sejak fitur diaktifkan.")
    with st.form(form_id):
        a, b = st.columns(2)
        bidang = a.selectbox("PIC sub bidang", BIDANG, BIDANG.index(row.get("bidang", BIDANG[0])))
        pic = b.selectbox("PIC person", PIC, PIC.index(row.get("pic", PIC[0])))
        utama = st.text_input("Jenis pekerjaan utama", row.get("utama", ""), placeholder="Misalnya klausul maturity", max_chars=240)
        sub = st.text_input("Sub pekerjaan", row.get("sub", ""), placeholder="Misalnya verifikasi evidence klausul", max_chars=240)
        a, b = st.columns(2)
        mulai = a.date_input("Tanggal terbit / mulai", date.fromisoformat(row.get("mulai", (today if today.year == 2027 else date(2027, 1, 1)).isoformat())))
        due = b.date_input("Deadline", date.fromisoformat(row.get("tenggat", (today if today.year == 2027 else date(2027, 1, 1)).isoformat())))
        done = st.checkbox("Pekerjaan selesai", bool(row.get("selesai")))
        remark = st.text_area("Catatan closing", row.get("remark",""), max_chars=2000,
                              help="Isi hasil atau referensi penyelesaian saat menutup pekerjaan.")
        actor = st.selectbox("Nama pengguna yang menyimpan", PIC, index=None, placeholder="Pilih nama Anda")
        if st.form_submit_button("Simpan pekerjaan", type="primary"):
            if not utama.strip() or not sub.strip() or due < mulai:
                st.error("Isi kedua nama pekerjaan dan pilih deadline pada atau setelah tanggal mulai.")
            else:
                try:
                    save((utama.strip(), sub.strip(), bidang, pic, mulai.isoformat(), due.isoformat(), int(done), remark.strip()), row.get("id"), row.get("versi"), actor or "")
                except psycopg.Error:
                    st.error("Penyimpanan gagal. Periksa koneksi database dan coba kembali.")
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    st.session_state.pop("snapshot", None)
                    st.session_state.generation = st.session_state.get("generation", 0) + 1
                    st.session_state.message = "Pekerjaan tersimpan."
                    st.rerun()
    st.stop()

a, b = st.columns(2)
f = a.selectbox("Sub bidang", ["Semua", *BIDANG])
p = b.selectbox("PIC person", ["Semua", *PIC])

@st.fragment(run_every="30s")
def dashboard():
    all_tasks = tasks()
    items = [r for r in all_tasks if f in ("Semua", r["bidang"]) and p in ("Semua", r["pic"])]
    urgent = [r for r in items if not r["selesai"] and days(r) <= 7]
    a, b, c = st.columns(3)
    a.metric("Terlambat", sum(days(r) < 0 for r in urgent))
    b.metric("Jatuh tempo hari ini", sum(days(r) == 0 for r in urgent))
    c.metric("Dalam 7 hari ke depan", sum(days(r) > 0 for r in urgent))
    st.subheader("Perlu ditindaklanjuti")
    st.caption("Seluruh pekerjaan terbuka yang terlambat atau jatuh tempo sampai H−7, termasuk lintas bulan. Pembaruan setiap 30 detik.")
    if urgent:
        st.dataframe([{"Tenggat":r["tenggat"], "Prioritas":label(r), "Sub pekerjaan":r["sub"], "Pekerjaan utama":r["utama"], "Sub bidang":r["bidang"], "PIC":r["pic"], "Mulai":r["mulai"]} for r in urgent], hide_index=True, use_container_width=True)
    else:
        st.info("Tidak ada tenggat dekat atau terlewat untuk filter ini.")
    if urgent:
        week = datetime.now(timezone(timedelta(hours=7))).date().isocalendar()[:2]
        if st.session_state.get("reminder_week") != week:
            st.toast(f"Pengingat mingguan: {len(urgent)} pekerjaan perlu ditindaklanjuti.")
            st.session_state.reminder_week = week
        with st.expander("Salin ringkasan untuk grup WA"):
            lines = [f"Pengingat Enjiniring • {datetime.now(timezone(timedelta(hours=7))):%d/%m/%Y}"]
            for task in urgent:
                lines.append(f"• {task['sub']} — {task['pic']} ({task['bidang']}) | {task['tenggat']} | {label(task)}")
            st.code("\n".join(lines), language=None)
    year = st.number_input("Tahun perencanaan", 1900, 2200, 2027)
    if year != 2027:
        st.caption("Daftar libur nasional dan cuti bersama tersedia untuk 2027 saja.")
    view = st.radio("Tampilan", ["Peta tahunan", "Kalender deadline bulanan"], horizontal=True)
    if view == "Peta tahunan":
        marked = progress_cells(year)
        marked_ids = {i for i, d in marked}
        marked_months = {(i, d.month) for i, d in marked}
        yearly = sorted((r for r in items if r["id"] in marked_ids or r["mulai"] <= f"{year}-12-31" and r["tenggat"] >= f"{year}-01-01"),
                        key=lambda r: (group_key(r["utama"]), r["mulai"], r["sub"].casefold()))
        st.subheader(f"Peta pekerjaan enjiniring · {year}")
        st.caption("Warna batang mengikuti pekerjaan utama dan menunjukkan rentang pelaksanaan, ◆ menandai tanggal deadline. Pada kepala tabel, abu-abu menandai akhir pekan, merah libur nasional, dan kuning cuti bersama. Arahkan kursor ke tanggal untuk keterangannya.")
        st.caption("Klik nama pekerjaan utama untuk membuka atau menutup rincian. Klik sel hari ini atau sebelumnya untuk mencatat progres. Tarik batas kanan kepala kolom Sub pekerjaan / PIC untuk mengatur lebarnya. Bingkai tebal menandai sel yang memiliki catatan.")
        css = """<style>
        .daily{overflow-x:auto;margin-bottom:1rem}.daily table{width:max-content;border-collapse:separate;border-spacing:0}
        .daily th,.daily td{border:1px solid #d7e0e0;text-align:center;padding:3px;min-width:27px;font-size:13px}
        .daily th:first-child{position:sticky;left:0;background:white;text-align:left;color:#19232b}
        .daily tr>th:first-child{box-sizing:border-box;width:var(--task-width);min-width:var(--task-width);max-width:var(--task-width);overflow-wrap:anywhere}.daily thead th,.daily thead th:first-child{background:#15585b;color:white}
        .daily small{font-weight:normal}.daily .weekend{background:#e0e6eb;color:#334554}
        .daily .holiday{background:#ffd8d5;color:#7b2027}.daily .leave{background:#ffe9ac;color:#654700}
        .daily .group th{background:hsl(var(--h),58%,88%);color:#19232b;border-left:5px solid hsl(var(--h),58%,34%)}.daily .active{background:hsl(var(--h),60%,78%)}
        .daily .due{background:hsl(var(--h),60%,30%);color:white}
        .daily td.daycell{position:relative;padding:0}.daily td.daycell button{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:inherit;text-decoration:none}
        .daily td.with-note button{box-shadow:inset 0 0 0 3px #733500,inset 0 0 0 5px #ffe18c}
        .daily td.daycell button:focus-visible,.daily td.daycell button:hover{outline:2px dashed #263045;outline-offset:-5px}
        @media(max-width:650px){.daily th:first-child{position:static}}
        </style>"""
        spans = group_dates(all_tasks)
        parts = [css, "<div>"]
        for month, name in enumerate(BULAN, 1):
            parts.extend([f"<h4>{name} {year}</h4>", month_table(year, month, yearly, marked, marked_months, spans)])
        click = render_grid(markup="".join(parts) + "</div>", key="annual_grid", default=None)
        if click and click.get("nonce") != st.session_state.get("last_cell_event"):
            st.session_state.last_cell_event = click.get("nonce")
            try:
                event_id = str(UUID(click["nonce"]))
                selected_day = date.fromisoformat(click["day"])
                selected_task = next(r for r in yearly if r["id"] == int(click["id"]))
            except (ValueError, TypeError, KeyError, StopIteration):
                return
            if selected_day.year == year and (selected_day <= today_wib() or (selected_task["id"], selected_day) in marked):
                progress_dialog(selected_task, selected_day, event_id)
    else:
        month = st.selectbox("Bulan tenggat", range(1,13), (today.month-1 if year == today.year else 0), format_func=lambda m:BULAN[m-1])
        html = '<div class="scroll"><div class="grid">'
        for day in "Sen Sel Rab Kam Jum Sab Min".split():
            html += f'<strong>{day}</strong>'
        for week in calendar.Calendar().monthdayscalendar(year, month):
            for d in week:
                if not d:
                    html += '<div></div>'
                    continue
                day = date(year, month, d)
                note = keterangan(day)
                tint = "#ffe3e2" if "Libur nasional" in note else "#fff0c9" if "Cuti bersama" in note else "#eaf0f4" if note else "transparent"
                html += f'<section style="background:{tint}"><b>{"● " if day == today else ""}{d}</b><br><small>{escape(note)}</small>'
                for r in items:
                    if r["tenggat"] == day.isoformat():
                        color = "#536776" if r["selesai"] else "#a12835" if days(r)<0 else "#905300" if days(r)<=7 else "#006962"
                        html += f'<article style="border-color:{color}"><small style="background:hsl({group_hue(r["utama"])},58%,88%);color:#19232b;padding:1px 4px">{escape(r["utama"])}</small><br><b>{escape(r["sub"])}</b><br>{escape(r["bidang"])} · {escape(r["pic"])}<br><small>{label(r)}</small></article>'
                html += '</section>'
        st.html("""<style>.scroll{overflow-x:auto}.grid{min-width:700px;display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:3px}.grid strong{background:#095659;color:white;padding:6px}.grid section{border:1px solid #aababa66;border-radius:5px;padding:5px;min-height:75px}.grid article{border-left:3px solid;padding-left:5px;margin:6px 0;font-size:.84rem;overflow-wrap:anywhere}</style>""" + html + '</div></div>')

dashboard()
