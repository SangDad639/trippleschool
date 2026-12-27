"""วิดีโอ 10 วิ (Meta AI) — โมดูลกลางของ Thaimart, Shopee Affiliate Auto และ Shopee to Facebook Ads

ต้นฉบับอยู่ programs/shared/meta_clip10/ แก้ที่นี่ แล้วรัน programs/shared/vendor_meta_clip10.py
"""
from .center import CenterHost
from .host import Host
from .store import ClipError
from .studio import UPLOAD_BODY_MAX, ClipStudio

VERSION = "1.0.0"
__all__ = ["Host", "CenterHost", "ClipStudio", "ClipError", "UPLOAD_BODY_MAX", "VERSION"]
