from datetime import date

# Lampiran SKB 1205/2026, 3/2026, 2/2026.
NASIONAL = {
    "01-01": "Tahun Baru", "01-05": "Isra Mikraj 1448 H",
    "02-06": "Imlek", "03-08": "Nyepi", "03-10": "Idul Fitri",
    "03-11": "Idul Fitri", "03-26": "Wafat Yesus Kristus", "03-28": "Paskah",
    "05-01": "Hari Buruh", "05-06": "Kenaikan Yesus Kristus",
    "05-17": "Idul Adha", "05-20": "Waisak", "06-01": "Hari Lahir Pancasila",
    "06-06": "Tahun Baru Islam", "08-15": "Maulid Nabi", "08-17": "Hari Kemerdekaan",
    "12-25": "Natal", "12-26": "Isra Mikraj 1449 H",
}
CUTI = {
    "02-05": "Imlek", "03-09": "Idul Fitri", "03-12": "Idul Fitri",
    "03-15": "Idul Fitri", "03-25": "Wafat Yesus Kristus", "05-18": "Idul Adha",
    "05-19": "Waisak", "12-24": "Natal",
}

def keterangan(day: date):
    notes = []
    if day.weekday() >= 5:
        notes.append(("Sabtu", "Minggu")[day.weekday() - 5])
    if day.year == 2027:
        key = day.strftime("%m-%d")
        if key in NASIONAL:
            notes.append("Libur nasional · " + NASIONAL[key])
        if key in CUTI:
            notes.append("Cuti bersama · " + CUTI[key])
    return " / ".join(notes)
