// บัญชีรับเงินโอน (สลิปทุกแบบ: สมาชิก + คอร์ส + โปรแกรม) — แก้ที่เดียว
// ต้องตรงกับ PAYMENT_BANK_ACCOUNT ฝั่ง server ที่ใช้ตรวจสลิป (Thunder) ไม่งั้นสลิปไม่ผ่านอัตโนมัติ
export const PAYMENT_ACCOUNT = {
  accountNo: '231-3-08816-5',
  bankTh: 'ธนาคารกสิกรไทย',
  bankEn: 'Kasikorn Bank (KBank)',
  nameTh: 'บจก. ทริปเปิล สปาร์ค เทค',
  nameEn: 'Triple Spark Tech Co., Ltd.',
} as const;
