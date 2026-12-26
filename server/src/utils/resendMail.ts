import axios from 'axios';

export interface Mail {
  deliveryKey?: string;
  to: string;
  subject: string;
  html: string;
  attachments?: { filename: string; content: string }[]; // base64
}

/** ส่งอีเมลผ่าน Resend · env: RESEND_API_KEY · FEEDBACK_EMAIL_FROM */
export async function sendViaResend(mail: Mail): Promise<void> {
  const key = process.env.RESEND_API_KEY;
  if (!key) throw new Error('RESEND_API_KEY not set');
  await axios.post(
    'https://api.resend.com/emails',
    { from: process.env.FEEDBACK_EMAIL_FROM || 'MV Studio <onboarding@resend.dev>', to: [mail.to], subject: mail.subject, html: mail.html, attachments: mail.attachments },
    { headers: { Authorization: `Bearer ${key}`, ...(mail.deliveryKey ? { 'Idempotency-Key': mail.deliveryKey } : {}) }, timeout: 12000 },
  );
}
