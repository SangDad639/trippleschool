"""คลัง Template กลางของ Triple School — ไลบรารีฝั่งโปรแกรมลูกค้า (docs/template-center/PLAN.md)

ต้นฉบับอยู่ที่ programs/shared/template_catalog/ · ตัวติดตั้งของแต่ละโปรแกรมคัดลอกโฟลเดอร์นี้ไปด้วย
(build ตรวจ checksum ให้ตรงต้นฉบับ) จึงไม่ต้องมี repo หรือโปรแกรมข้างเคียงตอนใช้งานจริง
"""
from .client import TemplateCatalog, SyncError, server_url, start_background
from .store import Store, account_key
from . import adapters, validate

VERSION = "1.1.0"

__all__ = ["TemplateCatalog", "SyncError", "server_url", "start_background", "Store", "account_key",
           "adapters", "validate", "VERSION"]
