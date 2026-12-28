from fastapi import APIRouter, HTTPException, Depends, UploadFile, File
from fastapi.responses import StreamingResponse
import io
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from fastapi.concurrency import run_in_threadpool

from app.models import PersonnelCreate, BulkDeleteRequest
from app.excel_backup import build_backup_workbook, Person, DocType, InsideRow
from app.db import db, DEMO_MODE
from app.presence import PRESENCE, ensure_presence_ready
from app.deps import get_current_user, require_role
from app.utils import (
    new_id,
    compute_can_enter_map,
    prepare_turkish_search,
    parse_start_dt,
    parse_end_dt,
    latest_expiry_by_type,
    is_manually_blocked,
    is_unreadable_date,
    normalize_date_text,
)

router = APIRouter(prefix="/personnel", tags=["personnel"])
TR_TZ = ZoneInfo("Europe/Istanbul")


def _log_timestamp(log: dict) -> float:
    for key in ("timestamp_ts", "created_at_ts"):
        value = log.get(key)
        if isinstance(value, (int, float)):
            return float(value)
    for key in ("timestamp", "created_at"):
        value = log.get(key)
        if value:
            try:
                return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
            except (TypeError, ValueError):
                pass
    return 0.0


def _log_action(log: dict) -> str:
    value = str(log.get("action") or log.get("decision") or "").strip().upper()
    if value in ("IN", "APPROVED", "ALLOW", "ALLOWED", "ACCEPTED", "OK"):
        return "IN"
    if value in ("OUT", "REJECTED", "DENY", "DENIED", "NOT_OK", "NO"):
        return "OUT"
    return ""


async def _activity_summary(personnel_id: str) -> dict:
    query = {"$or": [{"personnel_id": personnel_id}, {"person_id": personnel_id}]}
    logs = await db.entry_logs.find(query, {"_id": 0}).to_list(5000)
    logs.sort(key=_log_timestamp)

    now_ts = datetime.now(timezone.utc).timestamp()
    today_start = datetime.now(TR_TZ).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    last_entry = None
    last_exit = None
    last_gate = None
    last_gate_ts = 0.0
    open_entry_ts = None
    today_total_sec = 0

    for log in logs:
        ts = _log_timestamp(log)
        action = _log_action(log)
        if not ts or not action:
            continue

        gate = log.get("gate") or log.get("security_unit")
        if gate and ts >= last_gate_ts:
            last_gate = gate
            last_gate_ts = ts

        if action == "IN":
            last_entry = ts
            open_entry_ts = ts
        elif action == "OUT":
            last_exit = ts
            if open_entry_ts is not None:
                overlap_start = max(open_entry_ts, today_start)
                overlap_end = min(ts, now_ts)
                if overlap_end > overlap_start:
                    today_total_sec += int(overlap_end - overlap_start)
            open_entry_ts = None

    if open_entry_ts is not None:
        overlap_start = max(open_entry_ts, today_start)
        if now_ts > overlap_start:
            today_total_sec += int(now_ts - overlap_start)

    def iso(ts):
        return datetime.fromtimestamp(ts, timezone.utc).isoformat() if ts else None

    return {
        "last_entry_at": iso(last_entry),
        "last_exit_at": iso(last_exit),
        "today_inside_seconds": today_total_sec,
        "last_gate": last_gate,
    }


@router.post("")
async def create_personnel(data: PersonnelCreate, current_user: dict = Depends(get_current_user)):
    await require_role(current_user, ["admin"])

    personnel_doc = {
        "id": new_id("personnel"),
        "full_name": data.full_name,
        "company": data.company,
        "phone": data.phone,
        "license_plate": data.license_plate,
        "photo_url": data.photo_url,
        "assignment_start": data.assignment_start,
        "assignment_end": data.assignment_end,
        "entry_blocked": data.entry_blocked,
        "entry_block_reason": data.entry_block_reason,
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.personnel.insert_one(personnel_doc)
    return {"message": "Personnel created", "id": personnel_doc["id"]}


@router.get("")
async def get_personnel(
    page: int = 1,
    limit: int = 50,
    search: str = None,
    status: str = None,   # "can" | "cannot" | "all"
    company: str = None,  # ✅ EKLENDI
    current_user: dict = Depends(get_current_user),
):
    if DEMO_MODE:
        mock_data = [
            {
                "id": f"demo_p_{i}",
                "full_name": name,
                "company": "Demolife İnşaat",
                "phone": "+90 555 111 22 33",
                "can_enter": True if i % 4 != 0 else False,
                "assignment_end": (datetime.now() + timedelta(days=30)).isoformat()
            }
            for i, name in enumerate(["Ahmet Yılmaz", "Mehmet Demir", "Ayşe Kaya", "Fatma Çelik", "Can Özkan"])
        ]
        return {
            "data": mock_data,
            "total": len(mock_data),
            "page": 1,
            "limit": 50,
            "pages": 1
        }

    status = (status or "").strip().lower()
    if status not in ["", "all", "can", "cannot"]:
        status = ""

    query = {}

    # ✅ Company filtresi (backend pagination doğru çalışsın diye)
    if company:
        company = company.strip()
        if company:
            query["company"] = company

    if search:
        # Search varsa, özel regex fonksiyonunu kullan (fonksiyon yukarıda tanımlandı kabul ediyoruz, 
        # aslında aynı dosyada ama search_personnel içinde tanımlamıştık, dışarı almamız lazım.
        # Düzeltme: helper'ı yukarıda global tanımladım, burada sadece çağırıyorum.
        regex_pattern = prepare_turkish_search(search)
        query["$or"] = [
            {"full_name": {"$regex": regex_pattern, "$options": "i"}},
            {"company": {"$regex": regex_pattern, "$options": "i"}},
        ]

    if status in ["", "all"]:
        skip = (page - 1) * limit
        total = await db.personnel.count_documents(query)
        
        # Projection to limit fields returned
        projection = {
            "_id": 0,
            "id": 1,
            "full_name": 1,
            "company": 1,
            "phone": 1,
            "license_plate": 1,
            "photo_url": 1,
            "assignment_start": 1,
            "assignment_end": 1,
            "entry_blocked": 1,
            "entry_block_reason": 1,
            "created_at": 1
        }
        
        personnel_list = await db.personnel.find(query, projection).sort("created_at", -1).skip(skip).limit(limit).to_list(limit)

        can_map = await compute_can_enter_map(personnel_list)
        for p in personnel_list:
            pid = p.get("id")
            p["can_enter"] = bool(can_map.get(pid, True))

        return {
            "data": personnel_list,
            "total": total,
            "page": page,
            "limit": limit,
            "pages": (total + limit - 1) // limit
        }

    # status=can/cannot
    all_candidates = await db.personnel.find(
        query,
        {"_id": 0, "id": 1, "assignment_start": 1, "assignment_end": 1, "entry_blocked": 1}
    ).sort("created_at", -1).to_list(200000)
    can_map = await compute_can_enter_map(all_candidates)

    want = True if status == "can" else False
    filtered_ids = [p["id"] for p in all_candidates if can_map.get(p["id"], True) == want]

    total = len(filtered_ids)
    pages = (total + limit - 1) // limit if total > 0 else 1

    start = (page - 1) * limit
    end = start + limit
    page_ids = filtered_ids[start:end]

    if not page_ids:
        return {"data": [], "total": total, "page": page, "limit": limit, "pages": pages}

    personnel_list = await db.personnel.find({"id": {"$in": page_ids}}, {"_id": 0, "tc_number": 0}).to_list(limit)

    order = {pid: i for i, pid in enumerate(page_ids)}
    personnel_list.sort(key=lambda x: order.get(x.get("id"), 10**9))

    for p in personnel_list:
        pid = p.get("id")
        p["can_enter"] = bool(can_map.get(pid, True))

    return {"data": personnel_list, "total": total, "page": page, "limit": limit, "pages": pages}


@router.get("/search")
async def search_personnel(
    q: str = None, 
    name: str = None, 
    surname: str = None, 
    current_user: dict = Depends(get_current_user)
):
    if DEMO_MODE:
        demo_personnel = [
            {"id": "demo_p_0", "full_name": "Ahmet Yılmaz", "company": "Demolife İnşaat", "phone": "+90 555 111 22 33", "overall_status": "green", "assignment_end": (datetime.now() + timedelta(days=60)).isoformat()},
            {"id": "demo_p_1", "full_name": "Mehmet Demir", "company": "Demolife İnşaat", "phone": "+90 555 222 33 44", "overall_status": "green", "assignment_end": (datetime.now() + timedelta(days=45)).isoformat()},
            {"id": "demo_p_2", "full_name": "Ayşe Kaya", "company": "Yıldız Liman", "phone": "+90 555 333 44 55", "overall_status": "yellow", "assignment_end": (datetime.now() + timedelta(days=10)).isoformat()},
            {"id": "demo_p_3", "full_name": "Fatma Çelik", "company": "Yıldız Liman", "phone": "+90 555 444 55 66", "overall_status": "red", "assignment_end": (datetime.now() - timedelta(days=5)).isoformat()},
            {"id": "demo_p_4", "full_name": "Can Özkan", "company": "Atlas Tersane", "phone": "+90 555 555 66 77", "overall_status": "green", "assignment_end": (datetime.now() + timedelta(days=90)).isoformat()},
        ]
        search_term = (q or name or surname or "").lower()
        if search_term:
            return [p for p in demo_personnel if search_term in p["full_name"].lower() or search_term in p["company"].lower()]
        return demo_personnel

    clauses = []

    # 1) Eski genel arama (q)
    if q:
        regex_q = prepare_turkish_search(q)
        clauses.append({
            "$or": [
                {"full_name": {"$regex": regex_q, "$options": "i"}},
                {"company": {"$regex": regex_q, "$options": "i"}},
                {"license_plate": {"$regex": regex_q, "$options": "i"}},
            ]
        })

    # 2) Gelişmiş arama alanları (name, surname)
    if name:
        regex_name = prepare_turkish_search(name)
        clauses.append({"full_name": {"$regex": regex_name, "$options": "i"}})
    
    if surname:
        regex_surname = prepare_turkish_search(surname)
        clauses.append({"full_name": {"$regex": regex_surname, "$options": "i"}})

    if not clauses:
        return []

    query = {"$and": clauses} if len(clauses) > 1 else clauses[0]
    
    results = await db.personnel.find(query, {"_id": 0, "tc_number": 0}).to_list(100)
    return results


@router.get("/companies")
async def get_personnel_companies(current_user: dict = Depends(get_current_user)):
    companies = await db.personnel.distinct("company")
    companies = [str(c).strip() for c in companies if c and str(c).strip()]
    companies.sort()
    return {"companies": companies}


@router.get("/export/excel")
async def export_personnel_excel(current_user: dict = Depends(get_current_user)):
    """Acil durum yedeği (yönetici): makrolu Excel — Panel, Personel ve evraklar, Kapı Defteri."""
    await require_role(current_user, ["admin"])
    return await _backup_response(security=False)


@router.get("/export/excel/guvenlik")
async def export_security_excel(current_user: dict = Depends(get_current_user)):
    """Güvenlik sürümü: yalnızca ad, firma, giriş yetkisi, izin son günü ve içeride bilgisi
    (telefon, plaka, evrak adları ve engel nedenleri yok — KVKK veri en aza indirme)."""
    await require_role(current_user, ["admin", "security"])
    return await _backup_response(security=True)


async def _backup_response(security: bool):
    personnel = await db.personnel.find({}, {"_id": 0, "tc_number": 0}).sort("full_name", 1).to_list(200000)
    document_types = await db.document_types.find({}, {"_id": 0}).sort("name_tr", 1).to_list(1000)
    documents = await db.personnel_documents.find({}, {"_id": 0}).to_list(500000)

    # Kişi + evrak türü başına en geç biten kayıt (sistemdeki kuralla aynı)
    latest = {}
    for document in documents:
        key = (document.get("personnel_id"), document.get("document_type_id"))
        if not all(key):
            continue
        current = latest.get(key)
        new_exp = parse_end_dt(document.get("expiry_date"))
        cur_exp = parse_end_dt(current.get("expiry_date")) if current else None
        if current is None or (new_exp is not None and (cur_exp is None or new_exp > cur_exp)):
            latest[key] = document

    inside_ids, inside_rows = set(), []
    if not DEMO_MODE:
        try:
            await ensure_presence_ready()
            rows = await db[PRESENCE].find({"status": "IN"}, {"_id": 0}).sort("person_full_name", 1).to_list(None)
        except Exception:
            rows = []
        for row in rows:
            inside_ids.add(row.get("person_id"))
            ts = row.get("last_ts")
            when = datetime.fromtimestamp(float(ts), TR_TZ).replace(tzinfo=None) if isinstance(ts, (int, float)) else None
            inside_rows.append(InsideRow(str(row.get("person_full_name") or ""), str(row.get("person_company") or ""),
                                         str(row.get("gate") or ""), when))

    doc_types = [
        DocType(
            id=str(item.get("id")),
            name=str(item.get("name_tr") or item.get("name_en") or "Evrak"),
            mandatory=bool(item.get("is_mandatory")),
            warning_days=int(item.get("warning_days") or 30),
        )
        for item in document_types
        if item.get("id")
    ]
    persons = []
    for p in personnel:
        pid = p.get("id")
        persons.append(Person(
            name=str(p.get("full_name") or ""),
            company=str(p.get("company") or ""),
            phone=str(p.get("phone") or ""),
            plate=str(p.get("license_plate") or ""),
            start=_calendar_day(p.get("assignment_start"), parse_start_dt),
            end=_calendar_day(p.get("assignment_end"), parse_end_dt),
            blocked=is_manually_blocked(p),
            block_note=str(p.get("entry_block_reason") or p.get("block_reason") or ""),
            inside=pid in inside_ids,
            docs={
                dt.id: _calendar_day((latest.get((pid, dt.id)) or {}).get("expiry_date"), parse_end_dt)
                for dt in doc_types
            },
        ))

    export_time = datetime.now(TR_TZ)
    content = await run_in_threadpool(
        lambda: build_backup_workbook(persons, doc_types, inside_rows, export_time, security=security)
    )
    prefix = "Clear2Work_Guvenlik" if security else "Clear2Work_Acil_Durum"
    filename = f"{prefix}_{export_time.strftime('%Y-%m-%d_%H%M')}.xlsm"
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.ms-excel.sheet.macroEnabled.12",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _calendar_day(value, parser):
    """Tarih → Türkiye takvim günü. Boşsa None; okunamıyorsa metin (Excel'de 'Geçersiz Tarih')."""
    if value in (None, ""):
        return None
    parsed = parser(value)
    if parsed is None:
        return str(value) if is_unreadable_date(value) else None  # "-", "nan" boş sayılır
    return parsed.astimezone(TR_TZ).date()


@router.get("/{personnel_id}")
async def get_personnel_detail(personnel_id: str, current_user: dict = Depends(get_current_user)):
    if DEMO_MODE:
        demo_map = {
            "demo_p_0": {"id": "demo_p_0", "full_name": "Ahmet Yılmaz", "company": "Demolife İnşaat", "phone": "+90 555 111 22 33", "assignment_end": (datetime.now() + timedelta(days=60)).isoformat()},
            "demo_p_1": {"id": "demo_p_1", "full_name": "Mehmet Demir", "company": "Demolife İnşaat", "phone": "+90 555 222 33 44", "assignment_end": (datetime.now() + timedelta(days=45)).isoformat()},
            "demo_p_2": {"id": "demo_p_2", "full_name": "Ayşe Kaya", "company": "Yıldız Liman", "phone": "+90 555 333 44 55", "assignment_end": (datetime.now() + timedelta(days=10)).isoformat()},
            "demo_p_3": {"id": "demo_p_3", "full_name": "Fatma Çelik", "company": "Yıldız Liman", "phone": "+90 555 444 55 66", "assignment_end": (datetime.now() - timedelta(days=5)).isoformat()},
            "demo_p_4": {"id": "demo_p_4", "full_name": "Can Özkan", "company": "Atlas Tersane", "phone": "+90 555 555 66 77", "assignment_end": (datetime.now() + timedelta(days=90)).isoformat()},
        }
        personnel = demo_map.get(personnel_id)
        if not personnel:
            raise HTTPException(status_code=404, detail="Personnel not found")

        now = datetime.now(timezone.utc)
        assignment_expired = False
        if personnel.get("assignment_end"):
            ae = datetime.fromisoformat(personnel["assignment_end"])
            if ae.tzinfo is None:
                ae = ae.replace(tzinfo=timezone.utc)
            if ae < now:
                assignment_expired = True

        demo_docs = [
            {
                "id": f"doc_{personnel_id}_1",
                "personnel_id": personnel_id,
                "document_type_id": "dt_1",
                "expiry_date": (now + timedelta(days=120)).isoformat(),
                "notes": "Demo belge",
                "document_type": {"id": "dt_1", "name_tr": "İş Güvenliği Eğitimi", "name_en": "Safety Training", "is_mandatory": True, "warning_days": 30},
                "status": "valid",
                "days_until_expiry": 120
            },
            {
                "id": f"doc_{personnel_id}_2",
                "personnel_id": personnel_id,
                "document_type_id": "dt_2",
                "expiry_date": (now + timedelta(days=200)).isoformat(),
                "notes": "Demo belge",
                "document_type": {"id": "dt_2", "name_tr": "Sağlık Raporu", "name_en": "Health Report", "is_mandatory": True, "warning_days": 30},
                "status": "valid",
                "days_until_expiry": 200
            },
        ]

        overall_status = "red" if assignment_expired else "green"
        status_reason = "assignment_expired" if assignment_expired else "all_valid"

        return {
            "personnel": personnel,
            "documents": demo_docs,
            "overall_status": overall_status,
            "status_reason": status_reason,
            "assignment_expired": assignment_expired,
            "assignment_not_started": False,
            "restriction_reasons": [{"code": "assignment_expired"}] if assignment_expired else [],
            "activity_summary": {
                "last_entry_at": None,
                "last_exit_at": None,
                "today_inside_seconds": 0,
                "last_gate": None,
            },
        }

    personnel = await db.personnel.find_one({"id": personnel_id}, {"_id": 0, "tc_number": 0})
    if not personnel:
        raise HTTPException(status_code=404, detail="Personnel not found")

    documents = await db.personnel_documents.find({"personnel_id": personnel_id}, {"_id": 0}).to_list(100)

    # Eski aktarımlardan kalan 05/03/2025 gibi tarihleri tarayıcı ay/gün sanıyor; tek biçimde gönder
    for field in ("assignment_start", "assignment_end"):
        personnel[field] = normalize_date_text(personnel.get(field))
    for doc in documents:
        doc["expiry_date"] = normalize_date_text(doc.get("expiry_date"))

    doc_types = await db.document_types.find({}, {"_id": 0}).to_list(100)
    doc_types_map = {dt["id"]: dt for dt in doc_types}

    now = datetime.now(timezone.utc)
    latest = latest_expiry_by_type(documents)
    enriched_docs = []
    for doc in documents:
        doc_type = doc_types_map.get(doc.get("document_type_id"))
        if doc_type:
            expiry = parse_end_dt(doc.get("expiry_date"))
            if expiry is None:
                # tarih okunamadı: sayfa çökmesin, evrak geçersiz sayılsın
                days_until_expiry = None
                status_ = "expired"
            else:
                days_until_expiry = (expiry - now).days
                if expiry < now:
                    status_ = "expired"
                elif days_until_expiry <= int(doc_type.get("warning_days") or 30):
                    status_ = "warning"
                else:
                    status_ = "valid"

            key = (doc.get("personnel_id"), doc.get("document_type_id"))
            enriched_docs.append({
                **doc,
                "document_type": doc_type,
                "status": status_,
                "days_until_expiry": days_until_expiry,
                # aynı türden daha yeni bir kayıt varsa bu kayıt artık dikkate alınmaz
                "superseded": latest.get(key) is not None and expiry != latest.get(key),
            })

    restriction_reasons = []
    if is_unreadable_date(personnel.get("assignment_start")) or is_unreadable_date(personnel.get("assignment_end")):
        restriction_reasons.append({"code": "assignment_date_invalid"})
    assignment_start = parse_start_dt(personnel.get("assignment_start"))
    assignment_not_started = bool(assignment_start and assignment_start > now)
    if assignment_not_started:
        restriction_reasons.append({"code": "assignment_not_started"})

    assignment_end = parse_end_dt(personnel.get("assignment_end"))
    assignment_expired = bool(assignment_end and assignment_end < now)
    if assignment_expired:
        restriction_reasons.append({"code": "assignment_expired"})

    if is_manually_blocked(personnel):
        restriction_reasons.append({
            "code": "admin_blocked",
            "detail": personnel.get("block_reason") or personnel.get("entry_block_reason") or ""
        })

    uploaded_type_ids = {d.get("document_type_id") for d in enriched_docs}
    missing_mandatory = [
        dt for dt in doc_types
        if dt.get("is_mandatory") and dt.get("id") not in uploaded_type_ids
    ]
    if missing_mandatory:
        restriction_reasons.append({
            "code": "mandatory_document_missing",
            "documents": [dt.get("name_tr") or dt.get("name_en") or "" for dt in missing_mandatory]
        })

    # Her zorunlu tür için sadece EN GÜNCEL kayda bakılır (eski, yenilenmiş kayıt engellemez)
    current_mandatory = [
        d for d in enriched_docs
        if d.get("document_type", {}).get("is_mandatory") and not d.get("superseded")
    ]
    expired_mandatory = []
    seen_types = set()
    for d in current_mandatory:
        if d.get("status") == "expired" and d.get("document_type_id") not in seen_types:
            seen_types.add(d.get("document_type_id"))
            expired_mandatory.append(d)
    if expired_mandatory:
        restriction_reasons.append({
            "code": "document_expired",
            "documents": [
                d.get("document_type", {}).get("name_tr")
                or d.get("document_type", {}).get("name_en")
                or ""
                for d in expired_mandatory
            ]
        })

    if restriction_reasons:
        overall_status = "red"
        status_reason = restriction_reasons[0]["code"]
    else:
        has_warning = any(d["status"] == "warning" for d in current_mandatory)

        if has_warning:
            overall_status = "yellow"
            status_reason = "warning_documents"
        else:
            overall_status = "green"
            status_reason = "all_valid"

    activity_summary = await _activity_summary(personnel_id)

    return {
        "personnel": personnel,
        "documents": enriched_docs,
        "overall_status": overall_status,
        "status_reason": status_reason,
        "assignment_expired": assignment_expired,
        "assignment_not_started": assignment_not_started,
        "restriction_reasons": restriction_reasons,
        "activity_summary": activity_summary,
    }


@router.put("/{personnel_id}")
async def update_personnel(personnel_id: str, data: PersonnelCreate, current_user: dict = Depends(get_current_user)):
    await require_role(current_user, ["admin"])

    update_data = data.dict(exclude_none=True)
    result = await db.personnel.update_one({"id": personnel_id}, {"$set": update_data})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Personnel not found")
    return {"message": "Personnel updated"}


@router.delete("/{personnel_id}")
async def delete_personnel(personnel_id: str, current_user: dict = Depends(get_current_user)):
    await require_role(current_user, ["admin"])

    result = await db.personnel.delete_one({"id": personnel_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Personnel not found")

    await db.personnel_documents.delete_many({"personnel_id": personnel_id})
    await db.entry_presence.delete_many({"person_id": personnel_id})
    return {"message": "Personnel deleted"}


@router.post("/bulk-import")
async def bulk_import_personnel(file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    await require_role(current_user, ["admin"])

    if not file.filename.endswith((".xlsx", ".xls", ".csv")):
        raise HTTPException(status_code=400, detail="File must be Excel or CSV format")

    # pandas ağır (~1-2 sn); sunucu açılışını yavaşlatmasın diye sadece burada yüklenir
    import pandas as pd

    try:
        contents = await file.read()
        if file.filename.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(contents), sep=None, engine="python")
        else:
            df = pd.read_excel(io.BytesIO(contents))

        df = df.dropna(how="all")

        # Clean BOM characters (ï»¿ or \ufeff) and strip whitespace from columns
        df.columns = [str(c).replace('\ufeff', '').replace('ï»¿', '').strip() for c in df.columns]

        # Map English template columns to Turkish if the template was downloaded in English
        column_mapping = {
            "Full Name": "Ad Soyad",
            "Company": "Şirket",
            "Assignment Start": "Görev Başlangıç",
            "Assignment End": "Görev Bitiş",
            "Phone": "Telefon",
            "License Plate": "Plaka",
            "Photo URL": "Fotoğraf URL"
        }
        df.rename(columns=column_mapping, inplace=True)

        doc_types = await db.document_types.find({}, {"_id": 0}).to_list(100)
        doc_type_map_tr = {dt["name_tr"]: dt["id"] for dt in doc_types}
        doc_type_map_en = {dt["name_en"]: dt["id"] for dt in doc_types}

        required_columns = ["Ad Soyad", "Şirket"]
        for col in required_columns:
            if col not in df.columns:
                raise HTTPException(status_code=400, detail=f"Missing required column: {col}")

        imported_count = 0
        skipped_count = 0
        errors = []

        def convert_date(value):
            """(tarih, okunamayan_metin) döndürür; boş hücre (None, None)."""
            if value is None or pd.isna(value):
                return None, None
            text = str(value).strip()
            # Excel'de boş tarih hücresi 00.01.1900 / 01.01.1900 olarak gelebiliyor
            parsed = parse_end_dt(text)
            if "1900" in text or (parsed is None and not is_unreadable_date(text)):
                return None, None
            if parsed is None or not 2000 <= parsed.year <= 2100:
                return None, text
            return parsed.astimezone(TR_TZ).date().isoformat(), None

        personnel_batch = []
        document_batch = []
        BATCH_SIZE = 100

        for index, row in df.iterrows():
            try:
                full_name = str(row.get("Ad Soyad", "")).strip()
                company = str(row.get("Şirket", "")).strip()

                if not full_name or not company or full_name == "nan" or company == "nan":
                    skipped_count += 1
                    continue

                assignment_start, bad_start = convert_date(row.get("Görev Başlangıç"))
                assignment_end, bad_end = convert_date(row.get("Görev Bitiş"))
                if bad_start or bad_end:
                    # Tarihsiz kaydetmek süresiz izin demek olurdu; satır düzeltilip yeniden yüklensin
                    col, bad = ("Görev Başlangıç", bad_start) if bad_start else ("Görev Bitiş", bad_end)
                    errors.append(f"Satır {index + 2}: {full_name} aktarılmadı, {col} okunamadı ({bad})")
                    skipped_count += 1
                    continue

                personnel_id = f"{new_id('personnel')}_{index}"
                personnel_doc = {
                    "id": personnel_id,
                    "full_name": full_name,
                    "company": company,
                    "phone": str(row.get("Telefon", "")).strip() if pd.notna(row.get("Telefon")) else None,
                    "license_plate": str(row.get("Plaka", "")).strip() if pd.notna(row.get("Plaka")) else None,
                    "photo_url": str(row.get("Fotoğraf URL", "")).strip() if pd.notna(row.get("Fotoğraf URL")) else None,
                    "assignment_start": assignment_start,
                    "assignment_end": assignment_end,
                    "created_at": datetime.now(timezone.utc).isoformat()
                }

                existing = await db.personnel.find_one({"full_name": full_name, "company": company})
                if existing:
                    errors.append(f"Satır {index + 2}: {full_name} zaten kayıtlı")
                    skipped_count += 1
                    continue

                personnel_batch.append(personnel_doc)

                for col in df.columns:
                    if col not in required_columns and col not in ["Ad Soyad", "TC Kimlik No", "ID Number", "Telefon", "Plaka", "Fotoğraf URL", "Görev Başlangıç", "Görev Bitiş"]:
                        doc_type_id = doc_type_map_tr.get(col) or doc_type_map_en.get(col)
                        if doc_type_id:
                            expiry_date, bad_expiry = convert_date(row.get(col))
                            if bad_expiry:
                                errors.append(f"Satır {index + 2}: {full_name}, {col} tarihi okunamadı ({bad_expiry}); evrak eklenmedi")
                            elif expiry_date:
                                document_batch.append({
                                    "id": f"{new_id('doc')}_{index}_{col}",
                                    "personnel_id": personnel_id,
                                    "document_type_id": doc_type_id,
                                    "expiry_date": expiry_date,
                                    "notes": "Excel'den aktarıldı",
                                    "created_at": datetime.now(timezone.utc).isoformat()
                                })

                imported_count += 1

                # Batch insert (her 100 kayıtta bir yaz)
                if len(personnel_batch) >= BATCH_SIZE:
                    await db.personnel.insert_many(personnel_batch)
                    personnel_batch = []
                if len(document_batch) >= BATCH_SIZE:
                    await db.personnel_documents.insert_many(document_batch)
                    document_batch = []

            except Exception as e:
                errors.append(f"Satır {index + 2}: {str(e)}")
                continue

        # Kalan batch'leri yaz
        if personnel_batch:
            await db.personnel.insert_many(personnel_batch)
        if document_batch:
            await db.personnel_documents.insert_many(document_batch)

        return {"message": "Import completed", "imported": imported_count, "skipped": skipped_count, "errors": errors}

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Import failed: {str(e)}")


@router.post("/bulk-delete")
async def bulk_delete_personnel(payload: BulkDeleteRequest, current_user: dict = Depends(get_current_user)):
    await require_role(current_user, ["admin"])

    if not payload.ids:
        return {"deleted_count": 0}

    personnel_result = await db.personnel.delete_many({"id": {"$in": payload.ids}})
    await db.personnel_documents.delete_many({"personnel_id": {"$in": payload.ids}})
    await db.entry_presence.delete_many({"person_id": {"$in": payload.ids}})
    return {"deleted_count": personnel_result.deleted_count}
