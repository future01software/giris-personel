"""Clear2Work acil durum Excel yedeği (.xlsm).

Sistem kapalıyken kapıdaki bilgisayarda tek başına çalışacak şekilde tasarlandı:

* Panel: özet kutucuklar, kişi kartı, firma tablosu + grafik, yaklaşan evraklar.
* Personel: tüm personel ve evraklar; "Giriş Yetkisi" sistemle aynı kurala göre
  her açılışta BUGÜNÜN tarihiyle yeniden hesaplanır.
* Kapı Defteri: sistem kapalıyken giriş/çıkış kaydı (makro ile tek tık veya elle).
* İçeridekiler (yedek anı), Nasıl Kullanılır.

Her formülün yedek anındaki değeri de dosyaya yazılır; böylece telefon, e-posta
önizlemesi gibi formül hesaplamayan görüntüleyicilerde de sütunlar dolu görünür.

Makrolar (GİRİŞ / ÇIKIŞ YAZ, KİŞİ ARA, YENİLE) assets/clear2work_vba.bin içindedir;
kaynak kodu assets/Clear2Work.bas. Makrolar kapalı olsa bile formüller ve panel çalışır.
"""

from __future__ import annotations

import io
import os
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Dict, List, Optional, Union

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name, xl_rowcol_to_cell

ASSETS_DIR = os.path.join(os.path.dirname(__file__), "assets")
VBA_PROJECT_PATH = os.path.join(ASSETS_DIR, "clear2work_vba.bin")
# vbaProject.bin Türkçe Excel'de üretildi; kod adları onunla aynı olmalı.
VBA_WORKBOOK_NAME = "BuÇalışmaKitabı"
VBA_FIRST_SHEET_NAME = "Sayfa1"

GIRIS = "GİRİŞ"
CIKIS = "ÇIKIŞ"
UYGUN = "Uygun"
KISITLI = "Kısıtlı"

PANEL = "Panel"
PERSONEL = "Personel"
DEFTER = "Kapı Defteri"
ICERIDE_SHEET = "İçeridekiler (yedek anı)"
YARDIM = "Nasıl Kullanılır"

FIRST_ROW = 4          # 0 tabanlı: 5. satır
DEFTER_ROWS = 3000
URGENT_LIMIT = 40

NAVY = "#0B2545"
BLUE = "#1D4ED8"
GREEN = "#15803D"
RED = "#B91C1C"
AMBER = "#B45309"
SLATE = "#475569"

DateValue = Union[date, str, None]


@dataclass
class DocType:
    id: str
    name: str
    mandatory: bool
    warning_days: int = 30


@dataclass
class Person:
    name: str
    company: str = ""
    phone: str = ""
    plate: str = ""
    start: DateValue = None          # date | geçersiz metin | None
    end: DateValue = None
    blocked: bool = False
    block_note: str = ""
    inside: bool = False             # yedek anında içeride mi
    docs: Dict[str, DateValue] = field(default_factory=dict)  # doc_type_id -> son geçerlilik


@dataclass
class InsideRow:
    name: str
    company: str
    gate: str
    when: Optional[datetime]


# ---------------------------------------------------------------------------
# Kural (formüllerle birebir aynı) — yedek anındaki değerleri hesaplamak için
# ---------------------------------------------------------------------------
def _days_left(value: DateValue, today: date) -> Optional[int]:
    return (value - today).days if isinstance(value, date) else None


def doc_status(value: DateValue, today: date, warning_days: int, mandatory: bool = True) -> str:
    if value is None or value == "":
        return "Eksik" if mandatory else "Yok"
    if not isinstance(value, date):
        return "Geçersiz Tarih"
    left = (value - today).days
    if left < 0:
        return "Süresi Doldu"
    if left <= warning_days:
        return "Yaklaşıyor"
    return "Geçerli"


def _unreadable(value: DateValue) -> bool:
    """Boş değil ama tarih de değil (metin olarak kalmış)."""
    return bool(value) and not isinstance(value, date)


def block_reasons(p: Person, doc_types: List[DocType], today: date) -> str:
    parts = []
    if p.blocked:
        parts.append("Yönetici engeli")
    if _unreadable(p.start) or _unreadable(p.end):
        parts.append("Görevlendirme tarihi okunamıyor")
    if isinstance(p.start, date) and p.start > today:
        parts.append("Görevlendirme başlamadı")
    if isinstance(p.end, date) and p.end < today:
        parts.append("Görevlendirme bitti")
    for dt in doc_types:
        if not dt.mandatory:
            continue
        v = p.docs.get(dt.id)
        if v is None or v == "":
            parts.append(f"{dt.name} eksik")
        elif not isinstance(v, date):
            parts.append(f"{dt.name} tarihi geçersiz")
        elif v < today:
            parts.append(f"{dt.name} süresi dolmuş")
    return "; ".join(parts)


def _serial(d: date) -> int:
    return (d - date(1899, 12, 30)).days


def _q(text: str) -> str:
    """Formül içindeki metin sabiti."""
    return '"' + str(text).replace('"', '""') + '"'


def _crit(text: str) -> str:
    """COUNTIF ölçütü: joker karakterleri etkisizleştir."""
    t = str(text).replace("~", "~~").replace("*", "~*").replace("?", "~?")
    return _q(t)


def _sheet_ref(name: str) -> str:
    return "'" + name.replace("'", "''") + "'"


# ---------------------------------------------------------------------------
def build_backup_workbook(
    persons: List[Person],
    doc_types: List[DocType],
    inside_rows: List[InsideRow],
    export_time: datetime,
    with_macros: bool = True,
    security: bool = False,
) -> bytes:
    """security=True: güvenlik görevlisi sürümü — yalnızca ad, firma, giriş yetkisi, izin son günü ve
    içeride bilgisi. Telefon, plaka, evrak adları/tarihleri, engel nedenleri ve yönetici notları yer almaz."""
    today = export_time.date()
    use_vba = with_macros and os.path.exists(VBA_PROJECT_PATH)

    out = io.BytesIO()
    wb = xlsxwriter.Workbook(out, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    wb.set_properties({"title": "Clear2Work Güvenlik Yedeği" if security else "Clear2Work Acil Durum Yedeği",
                       "company": "Clear2Work"})
    wb.set_calc_mode("auto")
    if use_vba:
        wb.add_vba_project(VBA_PROJECT_PATH)
        wb.set_vba_name(VBA_WORKBOOK_NAME)

    F = _Formats(wb)

    panel = wb.add_worksheet(PANEL)
    pers = wb.add_worksheet(PERSONEL)
    defter = wb.add_worksheet(DEFTER)
    inside_ws = wb.add_worksheet(ICERIDE_SHEET)
    help_ws = wb.add_worksheet(YARDIM)
    if use_vba:
        panel.set_vba_name(VBA_FIRST_SHEET_NAME)
    panel.activate()

    n = len(persons)
    last = FIRST_ROW + max(n, 1) - 1           # 0 tabanlı son veri satırı
    r1, rN = FIRST_ROW + 1, last + 1            # Excel satır numaraları

    def pcol(c: int) -> str:
        """Personel sayfasında bir sütunun mutlak veri aralığı."""
        L = xl_col_to_name(c)
        return f"{PERSONEL}!${L}${r1}:${L}${rN}"

    # ---------------- Personel ----------------
    defter_c = f"{_sheet_ref(DEFTER)}!$C${FIRST_ROW + 1}:$C${FIRST_ROW + DEFTER_ROWS}"
    defter_d = f"{_sheet_ref(DEFTER)}!$D${FIRST_ROW + 1}:$D${FIRST_ROW + DEFTER_ROWS}"
    rng = lambda c: f"{xl_col_to_name(c)}{r1}:{xl_col_to_name(c)}{rN}"  # noqa: E731
    if security:
        doc_cols = {}
        C_NAME, C_COMP, C_LIMIT, C_ACCESS, C_REASON, C_INSIDE, C_LAST = _personel_security(
            pers, F, persons, doc_types, today, export_time, defter_c, defter_d, last, rng)
    else:
        C_NAME, C_COMP, C_PHONE, C_PLATE, C_START, C_END, C_BLOCK = range(7)
        C_ACCESS, C_REASON, C_INSIDE, C_LAST, C_SNAP, C_NOTE = range(7, 13)
        C_DOC0 = 13
        doc_cols = {dt.id: C_DOC0 + 3 * i for i, dt in enumerate(doc_types)}
        last_col = C_DOC0 + 3 * len(doc_types) - 1 if doc_types else C_NOTE

        _title(pers, F, "Personel ve Evraklar",
               f"Yedek: {export_time:%d.%m.%Y %H:%M} · 'Giriş Yetkisi', 'Engel Nedeni' ve 'Kalan Gün' her açılışta bugünün "
               "tarihine göre yeniden hesaplanır. 'Yönetici Engeli'ni buradan Evet/Hayır yapabilirsiniz.", last_col)
        headers = ["Ad Soyad", "Firma", "Telefon", "Plaka", "Görev Başlangıç", "Görev Bitiş", "Yönetici Engeli",
                   "Giriş Yetkisi", "Engel Nedeni", "İçeride", "Son Hareket (defter)", "Yedek Anında İçeride",
                   "Yönetici Notu"]
        widths = [26, 22, 15, 12, 13, 13, 11, 12, 38, 9, 13, 12, 24]
        for dt in doc_types:
            tag = " *" if dt.mandatory else ""
            headers += [f"{dt.name}{tag}\nSon Geçerlilik", f"{dt.name}\nKalan Gün", f"{dt.name}\nDurum"]
            widths += [14, 9, 13]
        for c, (h, w) in enumerate(zip(headers, widths)):
            pers.write_string(3, c, h, F.header)
            pers.set_column(c, c, w)
        pers.set_row(3, 44)
        pers.freeze_panes(FIRST_ROW, 1)
        pers.autofilter(3, 0, last, last_col)


        for i, p in enumerate(persons):
            r = FIRST_ROW + i
            er = r + 1
            A = lambda c: f"${xl_col_to_name(c)}{er}"  # noqa: E731

            pers.write_string(r, C_NAME, p.name or "", F.cell_bold)
            pers.write_string(r, C_COMP, p.company or "", F.cell)
            pers.write_string(r, C_PHONE, p.phone or "", F.cell)
            pers.write_string(r, C_PLATE, p.plate or "", F.cell)
            _write_date(pers, r, C_START, p.start, F)
            _write_date(pers, r, C_END, p.end, F)
            pers.write_string(r, C_BLOCK, "Evet" if p.blocked else "Hayır", F.cell_center)

            # Engel nedeni — MID(…,3,…) baştaki "; " ayracını atar
            pieces = [
                f'IF({A(C_BLOCK)}="Evet","; Yönetici engeli","")',
                f'IF(OR(ISTEXT({A(C_START)}),ISTEXT({A(C_END)})),"; Görevlendirme tarihi okunamıyor","")',
                f'IF(AND(ISNUMBER({A(C_START)}),{A(C_START)}>TODAY()),"; Görevlendirme başlamadı","")',
                f'IF(AND(ISNUMBER({A(C_END)}),{A(C_END)}<TODAY()),"; Görevlendirme bitti","")',
            ]
            for dt in doc_types:
                if not dt.mandatory:
                    continue
                x = A(doc_cols[dt.id])
                pieces.append(
                    f'IF({x}="",{_q("; " + dt.name + " eksik")},IF(NOT(ISNUMBER({x})),'
                    f'{_q("; " + dt.name + " tarihi geçersiz")},IF({x}<TODAY(),{_q("; " + dt.name + " süresi dolmuş")},"")))'
                )
            reason = block_reasons(p, doc_types, today)
            pers.write_formula(r, C_REASON, f"=MID({'&'.join(pieces)},3,2000)", F.cell_wrap, reason)
            pers.write_formula(r, C_ACCESS, f'=IF({A(C_REASON)}="","{UYGUN}","{KISITLI}")', F.cell_center,
                               UYGUN if not reason else KISITLI)
            pers.write_formula(r, C_LAST, f'=IFERROR(LOOKUP(2,1/({defter_c}={A(C_NAME)}),{defter_d}),"")', F.cell_center, "")
            snap = "Evet" if p.inside else "Hayır"
            pers.write_formula(r, C_INSIDE, f'=IF({A(C_LAST)}="",{A(C_SNAP)},IF({A(C_LAST)}="{GIRIS}","Evet","Hayır"))',
                               F.cell_center, snap)
            pers.write_string(r, C_SNAP, snap, F.cell_center)
            pers.write_string(r, C_NOTE, p.block_note or "", F.cell_wrap)

            for dt in doc_types:
                c = doc_cols[dt.id]
                v = p.docs.get(dt.id)
                _write_date(pers, r, c, v, F)
                x, y = A(c), A(c + 1)
                left = _days_left(v, today)
                pers.write_formula(r, c + 1, f'=IF(ISNUMBER({x}),{x}-TODAY(),"")', F.cell_center,
                                   left if left is not None else "")
                pers.write_formula(
                    r, c + 2,
                    f'=IF({x}="","{"Eksik" if dt.mandatory else "Yok"}",IF(NOT(ISNUMBER({x})),"Geçersiz Tarih",'
                    f'IF({y}<0,"Süresi Doldu",IF({y}<={int(dt.warning_days)},"Yaklaşıyor","Geçerli"))))',
                    F.cell_center, doc_status(v, today, dt.warning_days, dt.mandatory))

        rng = lambda c: f"{xl_col_to_name(c)}{r1}:{xl_col_to_name(c)}{rN}"  # noqa: E731
        pers.data_validation(rng(C_BLOCK), {"validate": "list", "source": ["Evet", "Hayır"]})
        _status_cf(pers, rng(C_ACCESS), F)
        pers.conditional_format(rng(C_BLOCK), {"type": "cell", "criteria": "==", "value": '"Evet"', "format": F.cf_red})
        pers.conditional_format(rng(C_INSIDE), {"type": "cell", "criteria": "==", "value": '"Evet"', "format": F.cf_blue})
        for dt in doc_types:
            _doc_cf(pers, rng(doc_cols[dt.id] + 2), F)

    # ---------------- Kapı Defteri ----------------
    _title(defter, F, "Kapı Defteri — sistem kapalıyken giriş/çıkış kaydı",
           "Panel'deki GİRİŞ YAZ / ÇIKIŞ YAZ düğmeleri buraya tarih-saatli satır ekler. Makrolar kapalıysa elle "
           "yazın: Ad Soyad ve Hareket listeden seçilir, Firma ve Giriş Yetkisi kendiliğinden gelir.", 6)
    for c, (h, w) in enumerate(zip(["Tarih", "Saat", "Ad Soyad", "Hareket", "Firma", "Giriş Yetkisi", "Not"],
                                   [12, 8, 28, 10, 22, 13, 34])):
        defter.write_string(3, c, h, F.header)
        defter.set_column(c, c, w)
    defter.set_column(0, 0, 12, F.date)
    defter.set_column(1, 1, 8, F.time)
    defter.set_column(2, 2, 28, F.plain)
    defter.set_column(3, 3, 10, F.plain_center)
    defter.set_column(6, 6, 34, F.plain)
    defter.freeze_panes(FIRST_ROW, 0)
    names_rng = pcol(C_NAME)
    for k in range(DEFTER_ROWS):
        r = FIRST_ROW + k
        defter.write_formula(r, 4, f'=IF($C{r + 1}="","",IFERROR(INDEX({pcol(C_COMP)},MATCH($C{r + 1},{names_rng},0)),"Listede yok"))', F.small, "")
        defter.write_formula(r, 5, f'=IF($C{r + 1}="","",IFERROR(INDEX({pcol(C_ACCESS)},MATCH($C{r + 1},{names_rng},0)),"Listede yok"))', F.small_center, "")
    d_last = FIRST_ROW + DEFTER_ROWS - 1
    defter.autofilter(3, 0, d_last, 6)
    defter.data_validation(FIRST_ROW, 2, d_last, 2, {
        "validate": "list", "source": f"={names_rng}", "error_type": "information",
        "error_title": "Listede yok", "error_message": "Bu isim personel listesinde yok. Yine de yazılsın mı?"})
    defter.data_validation(FIRST_ROW, 3, d_last, 3, {"validate": "list", "source": [GIRIS, CIKIS]})
    defter.conditional_format(FIRST_ROW, 0, d_last, 6, {
        "type": "formula", "criteria": f'=AND($D{r1}="{GIRIS}",$F{r1}<>"",$F{r1}<>"{UYGUN}")', "format": F.cf_red})
    _status_cf(defter, f"F{r1}:F{d_last + 1}", F)

    # ---------------- İçeridekiler ----------------
    _title(inside_ws, F, "Yedek Alındığı Anda İçeride Olanlar",
           f"{export_time:%d.%m.%Y %H:%M} itibarıyla (tahliye / sayım listesi). Sonraki hareketler Kapı Defteri'nde.", 3)
    for c, (h, w) in enumerate(zip(["Ad Soyad", "Firma", "Kapı", "Giriş Zamanı"], [28, 24, 14, 18])):
        inside_ws.write_string(3, c, h, F.header)
        inside_ws.set_column(c, c, w)
    for i, row in enumerate(inside_rows):
        r = FIRST_ROW + i
        inside_ws.write_string(r, 0, row.name or "", F.cell_bold)
        inside_ws.write_string(r, 1, row.company or "", F.cell)
        inside_ws.write_string(r, 2, row.gate or "", F.cell)
        if row.when:
            inside_ws.write_datetime(r, 3, row.when, F.datetime)
    inside_ws.write_string(FIRST_ROW + len(inside_rows) + 1, 0, f"Toplam: {len(inside_rows)} kişi", F.bold)

    # ---------------- Yardım ----------------
    _help(help_ws, F, use_vba, security)

    # ---------------- Panel ----------------
    if security:
        _panel_security(panel, F, persons, doc_types, today, export_time, pcol,
                        (C_NAME, C_COMP, C_LIMIT, C_ACCESS, C_REASON, C_INSIDE, C_LAST), use_vba)
    else:
        _panel(wb, panel, F, persons, doc_types, doc_cols, today, export_time, pcol,
               (C_NAME, C_COMP, C_PHONE, C_PLATE, C_START, C_END, C_ACCESS, C_REASON, C_INSIDE, C_LAST),
               r1, rN, use_vba)

    # Makroların kullandığı adlar
    wb.define_name("PanelKisi", f"={PANEL}!$C$10")
    wb.define_name("PanelMesaj", f"={PANEL}!$B$12")
    wb.define_name("PersonelAd", f"={pcol(C_NAME)}")
    wb.define_name("PersonelYetki", f"={pcol(C_ACCESS)}")
    wb.define_name("PersonelNeden", f"={pcol(C_REASON)}")
    wb.define_name("PersonelIceride", f"={pcol(C_INSIDE)}")
    wb.define_name("DefterBaslik", f"={_sheet_ref(DEFTER)}!$A$4")

    wb.close()
    return out.getvalue()


# ---------------------------------------------------------------------------
def _panel(wb, ws, F, persons, doc_types, doc_cols, today, export_time, pcol, cols, r1, rN, use_vba):
    (C_NAME, C_COMP, C_PHONE, C_PLATE, C_START, C_END, C_ACCESS, C_REASON, C_INSIDE, C_LAST) = cols
    ws.hide_gridlines(2)
    ws.set_column("A:A", 2)
    ws.set_column("B:M", 12.5)
    ws.set_column("N:N", 2)
    ws.set_column("O:O", None, None, {"hidden": True})
    ws.set_zoom(110)

    ws.merge_range("B1:M1", "CLEAR2WORK  ·  ACİL DURUM PANELİ", F.banner)
    ws.set_row(0, 36)
    ws.merge_range("B2:I2", f"Yedek alındı: {export_time:%d.%m.%Y %H:%M}   ·   Sistem kapalıyken bu dosya tek başına çalışır.", F.sub)
    ws.write_string("K2", "Bugün:", F.sub_right)
    ws.merge_range("L2:M2", "", F.sub_date)
    ws.write_formula("L2", "=TODAY()", F.sub_date, _serial(today))
    age = f"TODAY()-DATE({export_time.year},{export_time.month},{export_time.day})"
    ws.merge_range("B3:M3", "", F.warn)
    ws.write_formula("B3", f'=IF({age}>=2,"⚠ Bu yedek "&{age}&" günlük. Sistem açılınca yeni yedek indirin.","")', F.warn, "")

    # KPI kutucukları
    n = len(persons)
    ok = sum(1 for p in persons if not block_reasons(p, doc_types, today))
    inside = sum(1 for p in persons if p.inside)
    soon = expired = 0
    for p in persons:
        for dt in doc_types:
            left = _days_left(p.docs.get(dt.id), today)
            if left is None:
                continue
            if left < 0:
                expired += 1
            elif left <= 30:
                soon += 1
    days_cols = [pcol(doc_cols[dt.id] + 1) for dt in doc_types]
    soon_f = "=" + ("+".join(f'COUNTIFS({c},">=0",{c},"<=30")' for c in days_cols) or "0")
    exp_f = "=" + ("+".join(f'COUNTIF({c},"<0")' for c in days_cols) or "0")
    tiles = [
        ("TOPLAM PERSONEL", f"=COUNTA({pcol(C_NAME)})", n, NAVY),
        ("GİRİŞ UYGUN", f'=COUNTIF({pcol(C_ACCESS)},"{UYGUN}")', ok, GREEN),
        ("KISITLI", f'=COUNTIF({pcol(C_ACCESS)},"{KISITLI}")', n - ok, RED),
        ("ŞU AN İÇERİDE", f'=COUNTIF({pcol(C_INSIDE)},"Evet")', inside, BLUE),
        ("30 GÜNDE BİTECEK EVRAK", soon_f, soon, AMBER),
        ("SÜRESİ DOLMUŞ EVRAK", exp_f, expired, "#7F1D1D"),
    ]
    for i, (label, formula, value, color) in enumerate(tiles):
        c0, c1 = 1 + 2 * i, 2 + 2 * i
        lf, vf = F.tile(color)
        ws.merge_range(3, c0, 3, c1, label, lf)
        ws.merge_range(4, c0, 5, c1, "", vf)
        ws.write_formula(4, c0, formula, vf, value)
    ws.set_row(3, 20)
    ws.set_row(4, 26)
    ws.set_row(5, 26)

    # Hızlı işlem
    ws.merge_range("B8:M8", "HIZLI İŞLEM  ·  KİŞİ ARA", F.section)
    ws.write_string("B10", "Kişi", F.label)
    ws.merge_range("C10:F10", "", F.input)
    ws.data_validation("C10", {"validate": "list", "source": f"={pcol(C_NAME)}", "error_type": "information"})
    ws.set_row(9, 24)
    ws.merge_range("C11:M11",
                   "Listeden seçin veya KİŞİ ARA ile arayın; sonra GİRİŞ YAZ / ÇIKIŞ YAZ. Düğmeler çalışmıyorsa makroları "
                   "etkinleştirin (Nasıl Kullanılır) ya da Kapı Defteri'ne elle yazın." if use_vba else
                   "Listeden kişi seçin. Giriş/çıkışı Kapı Defteri sayfasına yazın.", F.hint)
    ws.merge_range("B12:J12", "", F.message)
    ws.write_string("B12", "Hazır.", F.message)
    if use_vba:
        btn = {"width": 118, "height": 34}
        ws.insert_button("H10", {**btn, "macro": "GirisYaz", "caption": "GİRİŞ YAZ"})
        ws.insert_button("J10", {**btn, "macro": "CikisYaz", "caption": "ÇIKIŞ YAZ"})
        ws.insert_button("L10", {**btn, "macro": "KisiAra", "caption": "KİŞİ ARA"})
        ws.insert_button("L12", {"width": 118, "height": 22, "macro": "Yenile", "caption": "YENİLE"})

    # Seçili kişi kartı
    ws.write_formula("O10", f"=IFERROR(MATCH($C$10,{pcol(C_NAME)},0),0)", None, 0)
    ws.merge_range("B14:F14", "SEÇİLİ KİŞİ", F.section)
    ws.merge_range("H14:M14", "EVRAKLARI", F.section)

    def pick(col, fmt_date=False):
        rng = pcol(col)
        return f'=IF($O$10=0,"",IF(INDEX({rng},$O$10)="","",INDEX({rng},$O$10)))'

    card = [
        ("Giriş Yetkisi", pick(C_ACCESS), F.card_big, 28),
        ("Engel Nedeni", pick(C_REASON), F.card_wrap, 34),
        ("Firma", pick(C_COMP), F.card, None),
        ("Telefon", pick(C_PHONE), F.card, None),
        ("Plaka", pick(C_PLATE), F.card, None),
        ("Görev Başlangıç", pick(C_START), F.card_date, None),
        ("Görev Bitiş", pick(C_END), F.card_date, None),
        ("Şu An İçeride", pick(C_INSIDE), F.card, None),
        ("Son Hareket", pick(C_LAST), F.card, None),
    ]
    for i, (label, formula, fmt, height) in enumerate(card):
        r = 15 + i
        ws.write_string(r, 1, label, F.label)
        ws.merge_range(r, 2, r, 5, "", fmt)
        ws.write_formula(r, 2, formula, fmt, "")
        if height:
            ws.set_row(r, height)
    _status_cf(ws, "C16:F16", F)
    ws.conditional_format("C23:F23", {"type": "cell", "criteria": "==", "value": '"Evet"', "format": F.cf_blue})

    # Evrak tablosu
    ws.merge_range(14, 7, 14, 8, "Evrak", F.th)
    for c, h in zip(range(9, 13), ["Zorunlu", "Son Geçerlilik", "Kalan Gün", "Durum"]):
        ws.write_string(14, c, h, F.th)
    for i, dt in enumerate(doc_types):
        r = 15 + i
        c = doc_cols[dt.id]
        ws.merge_range(r, 7, r, 8, dt.name, F.td)
        ws.write_string(r, 9, "Evet" if dt.mandatory else "Hayır", F.td_center)
        ws.write_formula(r, 10, pick(c), F.td_date, "")
        ws.write_formula(r, 11, pick(c + 1), F.td_center, "")
        ws.write_formula(r, 12, f'=IF($O$10=0,"",INDEX({pcol(c + 2)},$O$10))', F.td_center, "")
    if doc_types:
        _doc_cf(ws, f"M16:M{15 + len(doc_types)}", F)
    else:
        ws.merge_range(15, 7, 15, 12, "Sistemde evrak türü tanımlı değil.", F.hint)

    # Firma tablosu + grafik
    top = max(15 + len(card), 16 + len(doc_types)) + 1
    ws.merge_range(top, 1, top, 12, "FİRMA BAZINDA DURUM", F.section)
    th = top + 1
    ws.merge_range(th, 1, th, 2, "Firma", F.th)
    for c, h in zip(range(3, 7), ["Personel", "Uygun", "Kısıtlı", "İçeride"]):
        ws.write_string(th, c, h, F.th)
    firms: Dict[str, List[Person]] = {}
    for p in persons:
        firms.setdefault(p.company or "", []).append(p)
    ordered = sorted(firms.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    comp_rng, acc_rng, ins_rng = pcol(C_COMP), pcol(C_ACCESS), pcol(C_INSIDE)
    for i, (firm, members) in enumerate(ordered):
        r = th + 1 + i
        crit = _crit(firm)
        ws.merge_range(r, 1, r, 2, firm or "(firma yok)", F.td)
        ok = sum(1 for m in members if not block_reasons(m, doc_types, today))
        ws.write_formula(r, 3, f"=COUNTIF({comp_rng},{crit})", F.td_center, len(members))
        ws.write_formula(r, 4, f'=COUNTIFS({comp_rng},{crit},{acc_rng},"{UYGUN}")', F.td_center, ok)
        ws.write_formula(r, 5, f'=COUNTIFS({comp_rng},{crit},{acc_rng},"{KISITLI}")', F.td_center, len(members) - ok)
        ws.write_formula(r, 6, f'=COUNTIFS({comp_rng},{crit},{ins_rng},"Evet")', F.td_center,
                         sum(1 for m in members if m.inside))
    firm_end = th + len(ordered)
    if ordered:
        shown = min(len(ordered), 12)
        chart = wb.add_chart({"type": "bar", "subtype": "stacked"})
        cats = [PANEL, th + 1, 1, th + shown, 1]
        chart.add_series({"name": "Uygun", "categories": cats, "values": [PANEL, th + 1, 4, th + shown, 4],
                          "fill": {"color": GREEN}, "gap": 60})
        chart.add_series({"name": "Kısıtlı", "categories": cats, "values": [PANEL, th + 1, 5, th + shown, 5],
                          "fill": {"color": RED}})
        chart.set_title({"name": "Firmalara göre giriş durumu", "name_font": {"size": 11, "bold": True}})
        chart.set_legend({"position": "bottom"})
        chart.set_y_axis({"reverse": True, "num_font": {"size": 9}})
        chart.set_x_axis({"major_unit": max(1, -(-len(ordered[0][1]) // 8)), "num_format": "0",
                          "major_gridlines": {"visible": True, "line": {"color": "#E2E8F0"}}})
        chart.set_chartarea({"border": {"none": True}})
        chart.set_size({"width": 560, "height": max(220, 26 * shown + 90)})
        ws.insert_chart(th, 7, chart, {"x_offset": 8, "y_offset": 0})
        chart_rows = (max(220, 26 * shown + 90)) // 20 + 1
        firm_end = max(firm_end, th + chart_rows)

    # Yaklaşan / süresi dolan evraklar
    urgent = []
    for p in persons:
        for dt in doc_types:
            v = p.docs.get(dt.id)
            left = _days_left(v, today)
            if left is not None and left <= max(dt.warning_days, 30):
                urgent.append((left, p.name, dt, v))
    urgent.sort(key=lambda t: (t[0], t[1]))
    u0 = firm_end + 2
    ws.merge_range(u0, 1, u0, 12, f"SÜRESİ DOLAN VE YAKLAŞAN EVRAKLAR  (yedek anında, en acil {URGENT_LIMIT})", F.section)
    uh = u0 + 1
    ws.merge_range(uh, 1, uh, 3, "Ad Soyad", F.th)
    ws.merge_range(uh, 4, uh, 6, "Evrak", F.th)
    for c, h in zip(range(7, 11), ["Zorunlu", "Son Geçerlilik", "Kalan Gün", "Durum"]):
        ws.write_string(uh, c, h, F.th)
    if not urgent:
        ws.merge_range(uh + 1, 1, uh + 1, 10, "Yaklaşan veya süresi dolmuş evrak yok.", F.hint)
    for i, (left, name, dt, v) in enumerate(urgent[:URGENT_LIMIT]):
        r = uh + 1 + i
        er = r + 1
        ws.merge_range(r, 1, r, 3, name, F.td)
        ws.merge_range(r, 4, r, 6, dt.name, F.td)
        ws.write_string(r, 7, "Evet" if dt.mandatory else "Hayır", F.td_center)
        ws.write_datetime(r, 8, datetime(v.year, v.month, v.day), F.td_date)
        ws.write_formula(r, 9, f"=I{er}-TODAY()", F.td_center, left)
        ws.write_formula(r, 10, f'=IF(J{er}<0,"Süresi Doldu",IF(J{er}<={int(dt.warning_days)},"Yaklaşıyor","Geçerli"))',
                         F.td_center, doc_status(v, today, dt.warning_days))
    if urgent:
        _doc_cf(ws, f"K{uh + 2}:K{uh + 1 + min(len(urgent), URGENT_LIMIT)}", F)

    ws.set_landscape()
    ws.fit_to_pages(1, 0)
    ws.set_paper(9)


# ---------------------------------------------------------------------------
# Güvenlik sürümü (veri en aza indirilmiş)
# ---------------------------------------------------------------------------
def security_view(p: Person, doc_types: List[DocType]):
    """(kalıcı engel, izin başlangıcı, izin son günü). Tam sürümdeki kuralla aynı sonucu verir:
    yönetici engeli, okunamayan görev tarihi veya eksik/okunamayan zorunlu evrak = kalıcı engel (sistem kapalıyken değişemez);
    izin son günü = görevlendirme bitişi ile zorunlu evrakların en erken son geçerlilik tarihi."""
    perm = bool(p.blocked) or _unreadable(p.start) or _unreadable(p.end)
    limits = [p.end] if isinstance(p.end, date) else []
    for dt in doc_types:
        if not dt.mandatory:
            continue
        v = p.docs.get(dt.id)
        if isinstance(v, date):
            limits.append(v)
        else:
            perm = True
    start = p.start if isinstance(p.start, date) else None
    return perm, start, (min(limits) if limits else None)


def security_reason(perm: bool, start, limit, today: date) -> str:
    parts = []
    if perm:
        parts.append("Giriş engelli (yöneticiye sorun)")
    if start and start > today:
        parts.append("İzni henüz başlamadı")
    if limit and limit < today:
        parts.append("İzin süresi doldu")
    return "; ".join(parts)


def _personel_security(ws, F, persons, doc_types, today, export_time, defter_c, defter_d, last, rng):
    C_NAME, C_COMP, C_START, C_LIMIT, C_PERM, C_ACCESS, C_REASON, C_INSIDE, C_LAST, C_SNAP = range(10)
    _title(ws, F, "Personel — giriş yetkisi listesi",
           f"Yedek: {export_time:%d.%m.%Y %H:%M} · 'Giriş Yetkisi' her açılışta bugünün tarihine göre yeniden hesaplanır. "
           "İçeride olanları görmek için 'İçeride' sütununu 'Evet' olarak süzün.", C_SNAP)
    headers = ["Ad Soyad", "Firma", "İzin Başlangıcı", "İzin Son Günü", "Engel", "Giriş Yetkisi", "Durum",
               "İçeride", "Son Hareket (defter)", "Yedek Anında İçeride"]
    widths = [28, 24, 13, 13, 9, 13, 32, 9, 13, 12]
    for c, (h, w) in enumerate(zip(headers, widths)):
        ws.write_string(3, c, h, F.header)
        ws.set_column(c, c, w)
    ws.set_row(3, 36)
    ws.freeze_panes(FIRST_ROW, 1)
    ws.autofilter(3, 0, last, C_SNAP)
    for i, p in enumerate(persons):
        r = FIRST_ROW + i
        er = r + 1
        A = lambda c: f"${xl_col_to_name(c)}{er}"  # noqa: E731
        perm, start, limit = security_view(p, doc_types)
        ws.write_string(r, C_NAME, p.name or "", F.cell_bold)
        ws.write_string(r, C_COMP, p.company or "", F.cell)
        _write_date(ws, r, C_START, start, F)
        _write_date(ws, r, C_LIMIT, limit, F)
        ws.write_string(r, C_PERM, "Evet" if perm else "Hayır", F.cell_center)
        reason = security_reason(perm, start, limit, today)
        ws.write_formula(
            r, C_REASON,
            f'=MID(IF({A(C_PERM)}="Evet","; Giriş engelli (yöneticiye sorun)","")'
            f'&IF(AND(ISNUMBER({A(C_START)}),{A(C_START)}>TODAY()),"; İzni henüz başlamadı","")'
            f'&IF(AND(ISNUMBER({A(C_LIMIT)}),{A(C_LIMIT)}<TODAY()),"; İzin süresi doldu",""),3,500)',
            F.cell_wrap, reason)
        ws.write_formula(r, C_ACCESS, f'=IF({A(C_REASON)}="","{UYGUN}","{KISITLI}")', F.cell_center,
                         UYGUN if not reason else KISITLI)
        ws.write_formula(r, C_LAST, f'=IFERROR(LOOKUP(2,1/({defter_c}={A(C_NAME)}),{defter_d}),"")', F.cell_center, "")
        snap = "Evet" if p.inside else "Hayır"
        ws.write_formula(r, C_INSIDE, f'=IF({A(C_LAST)}="",{A(C_SNAP)},IF({A(C_LAST)}="{GIRIS}","Evet","Hayır"))',
                         F.cell_center, snap)
        ws.write_string(r, C_SNAP, snap, F.cell_center)
    _status_cf(ws, rng(C_ACCESS), F)
    ws.conditional_format(rng(C_PERM), {"type": "cell", "criteria": "==", "value": '"Evet"', "format": F.cf_red})
    ws.conditional_format(rng(C_INSIDE), {"type": "cell", "criteria": "==", "value": '"Evet"', "format": F.cf_blue})
    return C_NAME, C_COMP, C_LIMIT, C_ACCESS, C_REASON, C_INSIDE, C_LAST


def _panel_security(ws, F, persons, doc_types, today, export_time, pcol, cols, use_vba):
    C_NAME, C_COMP, C_LIMIT, C_ACCESS, C_REASON, C_INSIDE, C_LAST = cols
    ws.hide_gridlines(2)
    ws.set_column("A:A", 2)
    ws.set_column("B:M", 12.5)
    ws.set_column("N:N", 2)
    ws.set_column("O:O", None, None, {"hidden": True})
    ws.set_zoom(110)
    ws.merge_range("B1:M1", "CLEAR2WORK  ·  GÜVENLİK PANELİ", F.banner)
    ws.set_row(0, 36)
    ws.merge_range("B2:I2", f"Yedek alındı: {export_time:%d.%m.%Y %H:%M}   ·   Sistem kapalıyken kapı kontrolü için.", F.sub)
    ws.write_string("K2", "Bugün:", F.sub_right)
    ws.merge_range("L2:M2", "", F.sub_date)
    ws.write_formula("L2", "=TODAY()", F.sub_date, _serial(today))
    age = f"TODAY()-DATE({export_time.year},{export_time.month},{export_time.day})"
    ws.merge_range("B3:M3", "", F.warn)
    ws.write_formula("B3", f'=IF({age}>=2,"⚠ Bu yedek "&{age}&" günlük. Yöneticiden yeni yedek isteyin.","")', F.warn, "")

    views = [security_view(p, doc_types) for p in persons]
    ok = sum(1 for (perm, st, lim) in views if not security_reason(perm, st, lim, today))
    inside = sum(1 for p in persons if p.inside)
    n = len(persons)
    tiles = [
        ("TOPLAM PERSONEL", f"=COUNTA({pcol(C_NAME)})", n, NAVY),
        ("GİRİŞ UYGUN", f'=COUNTIF({pcol(C_ACCESS)},"{UYGUN}")', ok, GREEN),
        ("GİRİŞ YOK", f'=COUNTIF({pcol(C_ACCESS)},"{KISITLI}")', n - ok, RED),
        ("ŞU AN İÇERİDE", f'=COUNTIF({pcol(C_INSIDE)},"Evet")', inside, BLUE),
    ]
    for i, (label, formula, value, color) in enumerate(tiles):
        c0, c1 = 1 + 3 * i, 3 + 3 * i
        lf, vf = F.tile(color)
        ws.merge_range(3, c0, 3, c1, label, lf)
        ws.merge_range(4, c0, 5, c1, "", vf)
        ws.write_formula(4, c0, formula, vf, value)
    ws.set_row(3, 20)
    ws.set_row(4, 26)
    ws.set_row(5, 26)

    ws.merge_range("B8:M8", "KAPI İŞLEMİ  ·  KİŞİ ARA", F.section)
    ws.write_string("B10", "Kişi", F.label)
    ws.merge_range("C10:F10", "", F.input)
    ws.data_validation("C10", {"validate": "list", "source": f"={pcol(C_NAME)}", "error_type": "information"})
    ws.set_row(9, 24)
    ws.merge_range("C11:M11",
                   "Listeden seçin veya KİŞİ ARA ile arayın; sonra GİRİŞ YAZ / ÇIKIŞ YAZ. Düğmeler çalışmıyorsa "
                   "Kapı Defteri'ne elle yazın." if use_vba else
                   "Listeden kişi seçin. Giriş/çıkışı Kapı Defteri sayfasına yazın.", F.hint)
    ws.merge_range("B12:J12", "", F.message)
    ws.write_string("B12", "Hazır.", F.message)
    if use_vba:
        btn = {"width": 118, "height": 34}
        ws.insert_button("H10", {**btn, "macro": "GirisYaz", "caption": "GİRİŞ YAZ"})
        ws.insert_button("J10", {**btn, "macro": "CikisYaz", "caption": "ÇIKIŞ YAZ"})
        ws.insert_button("L10", {**btn, "macro": "KisiAra", "caption": "KİŞİ ARA"})
        ws.insert_button("L12", {"width": 118, "height": 22, "macro": "Yenile", "caption": "YENİLE"})

    ws.write_formula("O10", f"=IFERROR(MATCH($C$10,{pcol(C_NAME)},0),0)", None, 0)
    ws.merge_range("B14:H14", "SEÇİLİ KİŞİ", F.section)

    def pick(col):
        rng = pcol(col)
        return f'=IF($O$10=0,"",IF(INDEX({rng},$O$10)="","",INDEX({rng},$O$10)))'

    card = [
        ("Giriş Yetkisi", pick(C_ACCESS), F.card_big, 30),
        ("Durum", pick(C_REASON), F.card_wrap, 26),
        ("Firma", pick(C_COMP), F.card, None),
        ("İzin Son Günü", pick(C_LIMIT), F.card_date, None),
        ("Şu An İçeride", pick(C_INSIDE), F.card, None),
        ("Son Hareket", pick(C_LAST), F.card, None),
    ]
    for i, (label, formula, fmt, height) in enumerate(card):
        r = 15 + i
        ws.write_string(r, 1, label, F.label)
        ws.merge_range(r, 2, r, 7, "", fmt)
        ws.write_formula(r, 2, formula, fmt, "")
        if height:
            ws.set_row(r, height)
    _status_cf(ws, "C16:H16", F)
    ws.conditional_format("C20:H20", {"type": "cell", "criteria": "==", "value": '"Evet"', "format": F.cf_blue})
    ws.merge_range("B23:M23", "İçeride olanların listesi: Personel sayfası › 'İçeride' sütunu › süzgeç › Evet. "
                              "Yedek anındaki liste: 'İçeridekiler (yedek anı)' sayfası.", F.hint)
    ws.set_landscape()
    ws.fit_to_pages(1, 0)
    ws.set_paper(9)


# ---------------------------------------------------------------------------
def _help(ws, F, use_vba, security=False):
    ws.hide_gridlines(2)
    ws.set_column("A:A", 2)
    ws.set_column("B:B", 120)
    lines = [
        ("Sistem kapalıyken bu dosya nasıl kullanılır?", "h"),
        ("1. Dosyayı her gün (veya önemli değişikliklerden sonra) sistemden indirip kapıdaki bilgisayarda saklayın.", ""),
        ("2. 'Panel' sayfası özet bilgileri gösterir; Excel her açıldığında BUGÜNÜN tarihine göre yeniden hesaplanır.", ""),
        ("   Giriş kuralı sistemle aynıdır: yönetici engeli, görevlendirme tarihleri ve zorunlu (*) evrakların son geçerlilik tarihi.", ""),
        ("3. Kişi seçin (Panel › Kişi kutusu) veya KİŞİ ARA'ya basın; kartta giriş yetkisi, engel nedeni ve evraklar görünür.", ""),
        ("4. GİRİŞ YAZ / ÇIKIŞ YAZ, Kapı Defteri'ne tarih-saatli satır ekler. Yetkisi olmayan kişi için uyarı verir; onaylarsanız", ""),
        ("   kayda 'yetkisiz giriş' notu düşülür. 'Şu An İçeride' sayısı defterdeki hareketlere göre güncellenir.", ""),
        ("5. Sistem tekrar açıldığında Kapı Defteri'ndeki kayıtları sisteme girin, ardından yeni yedek indirin.", ""),
        ("", ""),
        ("Makroları (düğmeleri) etkinleştirme", "h"),
        ("Windows: Dosyaya sağ tıklayın › Özellikler › alttaki 'Engellemeyi kaldır' kutusunu işaretleyin › Tamam. Dosyayı açınca", ""),
        ("   üstte çıkan sarı şeritte 'İçeriği Etkinleştir'e basın. (İnternetten indirilen makrolu dosyalar Windows'ta varsayılan olarak engellenir.)", ""),
        ("Mac: Dosyayı açarken çıkan soruda 'Makroları Etkinleştir'i seçin.", ""),
        ("Makrolar kapalı olsa bile Panel, formüller ve Kapı Defteri çalışır; giriş/çıkışı Kapı Defteri'ne elle yazabilirsiniz.", ""),
        ("Telefonda veya e-posta önizlemesinde düğmeler çalışmaz; değerler yedek anındaki haliyle görünür.", ""),
        ("", ""),
        ("KVKK", "h"),
        ("Bu dosya kişisel veri içerir. Yalnızca yetkili kişilerin erişebildiği bir bilgisayarda saklayın, e-posta veya mesajla", ""),
        ("   paylaşmayın. Yeni yedek indirdiğinizde eskisini silin.", ""),
    ]
    if security:
        lines = [
            ("Güvenlik yedeği nasıl kullanılır?", "h"),
            ("1. Sistem kapalıyken kişiyi Panel'de seçin veya KİŞİ ARA'ya basın. 'Giriş Yetkisi' Uygun ise girebilir.", ""),
            ("2. 'GİRİŞ YOK' çıkan kişiyi içeri almayın; 'Durum' satırı nedenini kısaca söyler. Ayrıntı için yöneticinize sorun.", ""),
            ("3. GİRİŞ YAZ / ÇIKIŞ YAZ, Kapı Defteri'ne tarih-saatli kayıt ekler. Düğmeler çalışmazsa Kapı Defteri'ne elle yazın.", ""),
            ("4. İçeride olanlar: Personel sayfasında 'İçeride' sütununu 'Evet' olarak süzün.", ""),
            ("5. Sistem açılınca Kapı Defteri'ni yöneticinize verin.", ""),
            ("", ""),
            ("Düğmeleri (makroları) etkinleştirme", "h"),
            ("Windows: Dosyaya sağ tıklayın › Özellikler › 'Engellemeyi kaldır' › Tamam; açınca 'İçeriği Etkinleştir'e basın.", ""),
            ("Mac: Açarken 'Makroları Etkinleştir'i seçin.", ""),
            ("", ""),
            ("KVKK", "h"),
            ("Bu dosya yalnızca kapı kontrolü için gereken bilgileri içerir. Başkasıyla paylaşmayın; yeni yedek gelince eskisini silin.", ""),
        ]
    if not use_vba:
        lines = [l for l in lines if "Makro" not in l[0] and "makro" not in l[0] and "Düğme" not in l[0]]
    for i, (text, kind) in enumerate(lines):
        ws.write_string(1 + i, 1, text, F.help_h if kind == "h" else F.help)


# ---------------------------------------------------------------------------
def _title(ws, F, title, subtitle, last_col):
    ws.hide_gridlines(2)
    ws.merge_range(0, 0, 0, max(last_col, 3), title, F.banner_left)
    ws.set_row(0, 30)
    ws.merge_range(1, 0, 1, max(last_col, 3), subtitle, F.sub_wrap)
    ws.set_row(1, 30)


def _write_date(ws, r, c, value, F):
    if isinstance(value, date):
        ws.write_datetime(r, c, datetime(value.year, value.month, value.day), F.date_cell)
    elif value:
        ws.write_string(r, c, str(value), F.cell_center)   # geçersiz tarih metin olarak kalır
    else:
        ws.write_blank(r, c, None, F.date_cell)


def _status_cf(ws, rng, F):
    ws.conditional_format(rng, {"type": "cell", "criteria": "==", "value": f'"{UYGUN}"', "format": F.cf_green})
    ws.conditional_format(rng, {"type": "cell", "criteria": "==", "value": f'"{KISITLI}"', "format": F.cf_red})


def _doc_cf(ws, rng, F):
    ref = rng.split(":")[0]
    ws.conditional_format(rng, {"type": "formula", "criteria": f'={ref}="Geçerli"', "format": F.cf_green})
    ws.conditional_format(rng, {"type": "formula", "criteria": f'={ref}="Yaklaşıyor"', "format": F.cf_amber})
    ws.conditional_format(rng, {"type": "formula",
                                "criteria": f'=OR({ref}="Süresi Doldu",{ref}="Eksik",{ref}="Geçersiz Tarih")',
                                "format": F.cf_red})


class _Formats:
    def __init__(self, wb):
        base = {"font_name": "Calibri", "font_size": 10, "valign": "vcenter"}
        add = lambda **kw: wb.add_format({**base, **kw})  # noqa: E731
        line = {"bottom": 1, "bottom_color": "#E2E8F0"}
        self._wb, self._base, self._tiles = wb, base, {}
        self.banner = add(bold=True, font_size=18, font_color="white", bg_color=NAVY, align="left", indent=1)
        self.banner_left = add(bold=True, font_size=14, font_color="white", bg_color=NAVY, indent=1)
        self.sub = add(italic=True, font_color=SLATE)
        self.sub_wrap = add(italic=True, font_color=SLATE, text_wrap=True, valign="top")
        self.sub_right = add(bold=True, font_color=SLATE, align="right")
        self.sub_date = add(bold=True, font_color=NAVY, num_format="dd.mm.yyyy", align="left")
        self.warn = add(bold=True, font_color=RED)
        self.section = add(bold=True, font_size=10, font_color=NAVY, bg_color="#E8EEF6", indent=1,
                           bottom=2, bottom_color=NAVY)
        self.header = add(bold=True, font_color="white", bg_color=NAVY, align="center", text_wrap=True,
                          border=1, border_color="#1E3A5F")
        self.th = add(bold=True, font_color=NAVY, bg_color="#F1F5F9", align="center", **line)
        self.td = add(indent=1, **line)
        self.td_center = add(align="center", **line)
        self.td_date = add(align="center", num_format="dd.mm.yyyy", **line)
        self.cell = add(**line)
        self.cell_bold = add(bold=True, **line)
        self.cell_center = add(align="center", **line)
        self.cell_wrap = add(text_wrap=True, font_size=9, **line)
        self.date_cell = add(align="center", num_format="dd.mm.yyyy", **line)
        self.date = add(num_format="dd.mm.yyyy", align="center")
        self.time = add(num_format="hh:mm", align="center")
        self.datetime = add(num_format="dd.mm.yyyy hh:mm", align="center", **line)
        self.small = add(font_size=9, font_color=SLATE)
        self.small_center = add(font_size=9, align="center")
        self.label = add(bold=True, font_color=SLATE, align="right", indent=1)
        self.input = add(bold=True, font_size=12, bg_color="#FEF9C3", border=2, border_color=AMBER, indent=1)
        self.hint = add(italic=True, font_size=9, font_color=SLATE, text_wrap=True)
        self.message = add(bold=True, font_color=BLUE, bg_color="#EFF6FF", indent=1)
        self.card = add(indent=1, **line)
        self.card_wrap = add(indent=1, text_wrap=True, font_size=9, font_color=RED, **line)
        self.card_big = add(bold=True, font_size=16, align="center", **line)
        self.card_date = add(indent=1, num_format="dd.mm.yyyy", align="left", **line)
        self.bold = add(bold=True)
        self.plain = add()
        self.plain_center = add(align="center")
        self.help = add(font_size=11)
        self.help_h = add(font_size=13, bold=True, font_color=NAVY)
        self.cf_green = wb.add_format({"bg_color": "#DCFCE7", "font_color": "#14532D", "bold": True})
        self.cf_red = wb.add_format({"bg_color": "#FEE2E2", "font_color": "#7F1D1D", "bold": True})
        self.cf_amber = wb.add_format({"bg_color": "#FEF3C7", "font_color": "#78350F", "bold": True})
        self.cf_blue = wb.add_format({"bg_color": "#DBEAFE", "font_color": "#1E3A8A", "bold": True})

    def tile(self, color):
        if color not in self._tiles:
            b = self._base
            self._tiles[color] = (
                self._wb.add_format({**b, "bold": True, "font_size": 9, "font_color": "white", "bg_color": color,
                                     "align": "center"}),
                self._wb.add_format({**b, "bold": True, "font_size": 26, "font_color": "white", "bg_color": color,
                                     "align": "center", "num_format": "0"}),
            )
        return self._tiles[color]
