from fastapi import APIRouter, HTTPException, Depends
from fastapi.concurrency import run_in_threadpool
from datetime import datetime, timezone, timedelta
import secrets
import os

from app.db import db, DEMO_MODE
from app.models import UserCreate, UserLogin
from app.security import norm_email, hash_password, verify_password, create_access_token
from app.deps import get_current_user, require_role
from app.utils import new_id
from app.services.mailer import send_email
from app.features import EMAIL_ENABLED

router = APIRouter(prefix="/auth", tags=["auth"])

ALLOWED_ROLES = {"admin", "security", "supervisor"}


@router.post("/register")
async def register(user_data: UserCreate, current_user: dict = Depends(get_current_user)):
    # Sadece admin kullanıcı oluşturabilir (herkese açık kayıt, kendine admin rolü verilmesine izin veriyordu)
    await require_role(current_user, ["admin"])

    role = (user_data.role or "security").strip().lower()
    if role not in ALLOWED_ROLES:
        raise HTTPException(status_code=400, detail="Invalid role")

    email = norm_email(str(user_data.email))
    username = (user_data.username or email.split("@")[0]).strip().lower()

    existing_email = await db.users.find_one({"email": email})
    if existing_email:
        raise HTTPException(status_code=400, detail="Email already registered")

    existing_user = await db.users.find_one({"username": username})
    if existing_user:
        raise HTTPException(status_code=400, detail="Username already exists")

    user_doc = {
        "id": new_id("user"),
        "username": username,
        "email": email,
        "password": await run_in_threadpool(hash_password, user_data.password),
        "full_name": user_data.full_name.strip(),
        "role": role,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.users.insert_one(user_doc)
    return {"message": "User registered successfully"}


@router.post("/login")
async def login(credentials: UserLogin):
    # Support both username and email fields during transition
    identity = (credentials.username or credentials.email or "").strip().lower()

    if DEMO_MODE and (identity == "admin" or identity == "admin@gatekeeper.com") and credentials.password == "admin123":
        user = {
            "id": "demo_admin",
            "username": "admin",
            "email": "admin@gatekeeper.com",
            "full_name": "Demo Admin",
            "role": "admin",
        }
        token = create_access_token({"sub": user["id"], "role": user["role"]})
        return {
            "token": token,
            "user": user,
        }

    if not identity:
        raise HTTPException(status_code=422, detail="Username or email is required")

    # Try finding by identity (could be username or email)
    user = await db.users.find_one({"username": identity}, {"_id": 0})
    if not user:
        user = await db.users.find_one({"email": identity}, {"_id": 0})

    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    hashed = user.get("password") or ""
    
    if not isinstance(hashed, str) or not hashed.startswith("$2"):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    # bcrypt ~250 ms CPU; thread'de çalışsın ki o sırada diğer istekler beklemesin
    if not await run_in_threadpool(verify_password, credentials.password, hashed):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = create_access_token({"sub": user["id"], "role": user.get("role", "security")})
    return {
        "token": token,
        "user": {
            "id": user["id"],
            "username": user.get("username", user["email"]),
            "email": user["email"],
            "full_name": user["full_name"],
            "role": user["role"],
        },
    }


# ✅ BU ENDPOINT ŞART: frontend bunu çağırıyor
@router.get("/me")
async def me(current_user: dict = Depends(get_current_user)):
    return {
        "id": current_user["id"],
        "username": current_user.get("username", current_user["email"]),
        "email": current_user["email"],
        "full_name": current_user["full_name"],
        "role": current_user["role"],
    }


@router.post("/forgot-password")
async def forgot_password(data: dict):
    if not EMAIL_ENABLED:
        raise HTTPException(status_code=404, detail="Şifre sıfırlama e-postası kapalı. Şifrenizi yöneticinize sıfırlatın.")
    raw_email = data.get("email") if isinstance(data, dict) else None
    # Sadece düz metin: {"$ne": ...} gibi sorgu nesneleri veritabanına gitmesin
    email = norm_email(raw_email) if isinstance(raw_email, str) else ""
    if not email:
        raise HTTPException(status_code=400, detail="Email is required")
        
    user = await db.users.find_one({"email": email})
    if not user:
        # Don't reveal if user exists or not for security
        return {"message": "If an account exists with this email, a reset link has been sent."}
        
    token = secrets.token_urlsafe(32)
    expiry = datetime.now(timezone.utc) + timedelta(hours=1)
    
    await db.users.update_one(
        {"email": email},
        {"$set": {
            "reset_token": token,
            "reset_token_expiry": expiry.isoformat()
        }}
    )
    
    # Dynamic Frontend URL for Reset Link
    frontend_url = os.environ.get("FRONTEND_URL", "http://localhost:3000") 
    reset_link = f"{frontend_url}/reset-password?token={token}"
    
    subject = "Clear2Work Şifre Sıfırlama"
    
    mail_from_name = os.environ.get("MAIL_FROM_NAME", "Clear2Work")
    from_email = os.environ.get("MAIL_FROM", "no-reply@example.com")
    html = f"""
    <div style="font-family: sans-serif; max-width: 600px; margin: auto; border: 1px solid #eee; padding: 20px; border-radius: 10px;">
        <h2 style="color: #2563eb;">Şifre Sıfırlama Talebi</h2>
        <p>Merhaba,</p>
        <p>Hesabınız için bir şifre sıfırlama talebi aldık. Şifrenizi sıfırlamak için aşağıdaki butona tıklayın:</p>
        <div style="text-align: center; margin: 30px 0;">
            <a href="{reset_link}" style="background: #2563eb; color: white; padding: 12px 24px; text-decoration: none; border-radius: 5px; font-weight: bold;">Şifremi Sıfırla</a>
        </div>
        <p>Bu bağlantı 1 saat süreyle geçerlidir. Eğer bu talebi siz yapmadıysanız, bu e-postayı görmezden gelebilirsiniz.</p>
        <hr style="border: none; border-top: 1px solid #eee; margin: 20px 0;">
        <p style="font-size: 12px; color: #666;">{mail_from_name} Güvenlik Ekibi</p>
    </div>
    """
    
    try:
        send_email(subject, html, [email])
    except Exception as e:
        # Log error but don't fail the request to not leak user existence
        print(f"FAILED TO SEND EMAIL: {e}")
    
    return {"message": "If an account exists with this email, a reset link has been sent."}


@router.post("/reset-password")
async def reset_password(data: dict):
    if not EMAIL_ENABLED:
        raise HTTPException(status_code=404, detail="Şifre sıfırlama e-postası kapalı. Şifrenizi yöneticinize sıfırlatın.")
    token = data.get("token") if isinstance(data, dict) else None
    new_password = data.get("new_password") if isinstance(data, dict) else None

    # Sadece düz metin kabul edilir. Aksi halde {"$ne": null} gibi bir nesne gönderilerek
    # token bilinmeden başka birinin şifresi değiştirilebiliyordu.
    if not isinstance(token, str) or not isinstance(new_password, str) or not token or not new_password:
        raise HTTPException(status_code=400, detail="Token and new password are required")
    if len(token) < 20:
        raise HTTPException(status_code=400, detail="Invalid or expired token")
        
    user = await db.users.find_one({"reset_token": token})
    if not user:
        raise HTTPException(status_code=400, detail="Invalid or expired token")
        
    expiry_str = user.get("reset_token_expiry")
    if not expiry_str:
        raise HTTPException(status_code=400, detail="Invalid token state")
        
    expiry = datetime.fromisoformat(expiry_str)
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
        
    if datetime.now(timezone.utc) > expiry:
        raise HTTPException(status_code=400, detail="Token has expired")
        
    # Update password and clear token
    await db.users.update_one(
        {"id": user["id"]},
        {
            "$set": {"password": await run_in_threadpool(hash_password, new_password)},
            "$unset": {"reset_token": 1, "reset_token_expiry": 1}
        }
    )
    
    return {"message": "Password reset successfully"}


@router.post("/migrate-usernames")
async def migrate_usernames(current_user: dict = Depends(get_current_user)):
    await require_role(current_user, ["admin"])

    users = await db.users.find({"username": {"$exists": False}}).to_list(1000)
    updated = 0
    for u in users:
        email = u.get("email", "")
        if email:
            # Derived username from email prefix
            new_username = email.split("@")[0].lower()
            # check if exists
            exists = await db.users.find_one({"username": new_username})
            if exists:
                new_username = f"{new_username}_{u['id'][-4:]}"
                
            await db.users.update_one({"id": u["id"]}, {"$set": {"username": new_username}})
            updated += 1
            
    return {"status": "ok", "updated": updated}


@router.post("/normalize-emails")
async def normalize_emails(current_user: dict = Depends(get_current_user)):
    await require_role(current_user, ["admin"])

    users = await db.users.find({}, {"_id": 0, "id": 1, "email": 1}).to_list(10000)
    updated = 0
    for u in users:
        old = u.get("email", "")
        new = norm_email(old)
        if new and new != old:
            await db.users.update_one({"id": u["id"]}, {"$set": {"email": new}})
            updated += 1
    return {"status": "ok", "updated": updated}
