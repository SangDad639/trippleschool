// probe-image-size ไม่มี type ในแพ็กเกจ — ประกาศเฉพาะส่วนที่ assets.ts ใช้
declare module 'probe-image-size' {
  interface ProbeResult {
    width: number;
    height: number;
    type: string;
    mime: string;
  }
  const probe: {
    sync(input: Buffer): ProbeResult | null;
  };
  export default probe;
}
