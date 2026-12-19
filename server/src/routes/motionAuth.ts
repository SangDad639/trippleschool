import { Router, type Request, type Response, type NextFunction } from 'express';
import jwt from 'jsonwebtoken';
import { body } from 'express-validator';
import pool from '../db.js';
import { authenticate } from '../middleware/auth.js';
import { rateLimit } from '../middleware/rateLimit.js';
import { motionAuthHandlers, MOTION_APP_KEY } from './motionAuthHandlers.js';

// Signature verification runs first through authenticate. MV Studio and website
// tokens cannot be substituted for this program's desktop session.
export function requireMotionToken(req: Request, res: Response, next: NextFunction) {
  const token = req.headers.authorization?.replace('Bearer ', '') ?? '';
  const claims = jwt.decode(token);
  if (!claims || typeof claims !== 'object' || claims.app !== MOTION_APP_KEY) {
    return res.status(401).json({error:'เข้าสู่ระบบ Auto Motion Post ใหม่อีกครั้ง',code:'TOKEN_APP_MISMATCH'});
  }
  next();
}

const router = Router();
const handlers = motionAuthHandlers(pool);
router.use((req, res, next) => {
  res.set('Cache-Control', 'no-store');
  const device = req.headers['x-device-id'];
  if (typeof device !== 'string' || !/^[a-f0-9]{64}$/.test(device)) {
    return res.status(400).json({ error: 'เปิด Auto Motion Post รุ่นล่าสุดก่อนเข้าสู่ระบบ', code: 'DEVICE_REQUIRED' });
  }
  if (req.method === 'POST' && /^\/(login|google)\/?$/i.test(req.path) && req.body?.device_id !== device) {
    return res.status(400).json({ error: 'ข้อมูลเครื่องไม่ตรงกัน', code: 'DEVICE_REQUIRED' });
  }
  next();
});
const limiter = rateLimit({
  windowMs: 15 * 60 * 1000, max: 20,
  keyBy: req => 'motion:' + String(req.body?.email ?? '').trim().toLowerCase() + '|' + req.ip,
});
router.post('/login', limiter, [
  body('email').isEmail().normalizeEmail({ gmail_remove_dots: false }),
  body('password').isString().isLength({ min: 1, max: 512 }),
], handlers.login);
router.get('/me', authenticate, requireMotionToken, handlers.me);
router.post('/google', rateLimit({windowMs:15*60*1000,max:60}), handlers.google);
router.post('/refresh', authenticate, requireMotionToken, handlers.refresh);
router.post('/logout', authenticate, requireMotionToken, handlers.logout);
export default router;
