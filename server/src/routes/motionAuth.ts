import { Router, type Request, type Response, type NextFunction } from 'express';
import jwt from 'jsonwebtoken';
import { body } from 'express-validator';
import pool from '../db.js';
import { authenticate } from '../middleware/auth.js';
import { rateLimit } from '../middleware/rateLimit.js';
import { motionAuthHandlers, MOTION_APP_KEY, MOTION_PROGRAM, type DesktopProgram } from './motionAuthHandlers.js';

// Signature verification runs first through authenticate. MV Studio and website
// tokens cannot be substituted for this program's desktop session.
export function requireProgramToken(appKey: string, name: string) {
  return (req: Request, res: Response, next: NextFunction) => {
    const token = req.headers.authorization?.replace('Bearer ', '') ?? '';
    const claims = jwt.decode(token);
    if (!claims || typeof claims !== 'object' || claims.app !== appKey) {
      return res.status(401).json({error:`เข้าสู่ระบบ ${name} ใหม่อีกครั้ง`,code:'TOKEN_APP_MISMATCH'});
    }
    next();
  };
}
export const requireMotionToken = requireProgramToken(MOTION_APP_KEY, 'Auto Motion Post');

export const THAIMART_PROGRAM: DesktopProgram = {
  appKey: 'affiliate-link-post', productSlug: 'affiliate-link-post', logTag: 'thaimart-affiliate' };
/** Not on sale yet: anyone can sign in, only admins get edition 'full' (COMING_SOON_PROGRAMS). */
export const SHOPEE_PROGRAM: DesktopProgram = {
  appKey: 'shopee-affiliate-auto', productSlug: 'shopee-affiliate-auto', logTag: 'shopee-affiliate' };

/** The desktop sign-in API of one program: /login, /google, /me, /refresh, /logout. */
export function desktopProgramAuth(program: DesktopProgram, name: string) {
const requireToken = requireProgramToken(program.appKey, name);
const router = Router();
const handlers = motionAuthHandlers(pool, { program });
router.use((req, res, next) => {
  res.set('Cache-Control', 'no-store');
  const device = req.headers['x-device-id'];
  if (typeof device !== 'string' || !/^[a-f0-9]{64}$/.test(device)) {
    return res.status(400).json({ error: `เปิด ${name} รุ่นล่าสุดก่อนเข้าสู่ระบบ`, code: 'DEVICE_REQUIRED' });
  }
  if (req.method === 'POST' && /^\/(login|google)\/?$/i.test(req.path) && req.body?.device_id !== device) {
    return res.status(400).json({ error: 'ข้อมูลเครื่องไม่ตรงกัน', code: 'DEVICE_REQUIRED' });
  }
  next();
});
const limiter = rateLimit({
  windowMs: 15 * 60 * 1000, max: 20,
  keyBy: req => program.appKey + ':' + String(req.body?.email ?? '').trim().toLowerCase() + '|' + req.ip,
});
router.post('/login', limiter, [
  body('email').isEmail().normalizeEmail({ gmail_remove_dots: false }),
  body('password').isString().isLength({ min: 1, max: 512 }),
], handlers.login);
router.get('/me', authenticate, requireToken, handlers.me);
router.post('/google', rateLimit({windowMs:15*60*1000,max:60}), handlers.google);
router.post('/refresh', authenticate, requireToken, handlers.refresh);
router.post('/logout', authenticate, requireToken, handlers.logout);
return router;
}

export const thaimartAuth = desktopProgramAuth(THAIMART_PROGRAM, 'Thaimart Affiliate Auto');
export const shopeeAuth = desktopProgramAuth(SHOPEE_PROGRAM, 'Shopee Affiliate Auto');
export default desktopProgramAuth(MOTION_PROGRAM, 'Auto Motion Post');
