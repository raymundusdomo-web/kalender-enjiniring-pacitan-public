import json
import os
from datetime import datetime, timedelta
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

SQL = """
SELECT utama, sub, bidang, pic, tenggat::date
FROM kalender_tasks
WHERE selesai = 0 AND tenggat::date <= %s
ORDER BY tenggat::date, utama, id
"""
LINK = "https://enjiniring-pacitan.streamlit.app/"


def format_recap(rows, today):
    heading = f"*Rekap Enjiniring UP Pacitan · {today:%d/%m/%Y}*"
    lines = [heading]
    for index, (utama, sub, bidang, pic, deadline) in enumerate(rows):
        days = (deadline - today).days
        status = f"H−{days}" if days > 0 else "Hari ini"
        if days < 0:
            status = f"Terlambat {-days} hari"
        entry = f"• {utama} — {sub}\n  {bidang} · {pic} · {deadline:%d/%m/%Y} · {status}"
        if sum(map(len, lines)) + len(entry) + 2 * len(lines) > 3400:
            lines.append(f"{len(rows) - index} pekerjaan lainnya tersedia di kalender.")
            break
        lines.append(entry)
    return "\n\n".join([*lines, LINK])


def main():
    import psycopg

    today = datetime.now(ZoneInfo("Asia/Jakarta")).date()
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=15) as conn:
        rows = conn.execute(SQL, (today + timedelta(days=7),)).fetchall()
    print(f"Jumlah pekerjaan yang memenuhi kriteria: {len(rows)}")
    if not rows or os.environ.get("SEND", "false").lower() != "true":
        print("Selesai tanpa pengiriman.")
        return
    payload = urlencode({"target": os.environ["WA_GROUP_ID"], "message": format_recap(rows, today)})
    request = Request("https://api.fonnte.com/send", data=payload.encode(),
                      headers={"Authorization": os.environ["FONNTE_TOKEN"]})
    with urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result.get("status") is not True:
        raise RuntimeError("Fonnte menolak permintaan. Periksa token, grup, dan status perangkat.")
    print("Permintaan diterima Fonnte. Periksa penerimaan di grup.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        raise SystemExit(f"Gagal ({type(error).__name__}). Periksa koneksi Neon dan perangkat Fonnte. "
                         "Cek Message History sebelum mengulang pengiriman.") from None
