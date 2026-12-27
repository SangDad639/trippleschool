'use strict';
// หน้าต่าง "วิดีโอ 10 วิ" ใช้ร่วมสามโปรแกรม (ต้นฉบับ programs/shared/meta_clip10/ui.js)
// MetaClip10.open({ rowId, api: async (op, payload) => data, url: params => string })
(() => {
  const RUNNING = ['writing', 'imaging', 'clip', 'overlay', 'check'];
  const STEPS = [['clip', 'กำลังสร้างคลิป'], ['overlay', 'กำลังวางข้อความ'], ['check', 'กำลังตรวจไฟล์']];
  const count = (text, re) => (String(text).match(re) || []).length;
  const spoken = text => Math.round(count(text, /[฀-๿]/g) + count(text, /[A-Za-z]/g) +
    4 * count(text, /[0-9]/g) + 8 * count(text, /[%+]/g));

  function h(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (value === undefined || value === null || value === false) continue;
      if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
      else if (key === 'class') node.className = value;
      else if (key in node && typeof value !== 'string') node[key] = value;
      else node.setAttribute(key, value === true ? '' : value);
    }
    node.append(...children.flat().filter(c => c !== null && c !== undefined && c !== false));
    return node;
  }

  let dialog, host, data, job, form, timer, view = 'image', chain = Promise.resolve(), message = '', working = false;

  function open(options) {
    host = options;
    data = job = null;
    view = 'image';
    message = '';
    form = { templateId: '', productIndex: null, product: {}, channel: '', voice: 'female', verified: false };
    if (!dialog) {
      dialog = h('dialog', { class: 'c10', 'aria-labelledby': 'c10Title' });
      dialog.addEventListener('close', () => clearTimeout(timer));
      document.body.append(dialog);
    }
    dialog.replaceChildren(h('p', { class: 'c10-loading' }, 'กำลังโหลด…'));
    if (!dialog.open) dialog.showModal();
    load();
  }

  async function load() {
    try {
      data = await host.api('options', { rowId: host.rowId });
      const picked = data.templates.find(t => t.selected) || data.templates[0];
      form.templateId = picked ? picked.id : '';
      form.channel = data.row.defaultChannel;
      if (data.products.length) pickProduct(0);
      const last = data.jobs[0];
      if (last) return show(await host.api('job', { jobId: last.id }));
      render();
    } catch (error) {
      fail(error);
    }
  }

  function pickProduct(index) {
    const found = data.products.find(p => p.index === index);
    form.productIndex = found ? index : null;
    form.product = found ? { name: found.name, brand: found.brand, category: found.category, facts: found.facts } : {};
    form.verified = false;      // ติ๊กรับรองฉลากเป็นของสินค้าตัวก่อน
  }

  function fail(error) {
    message = error && error.message ? error.message : 'ทำไม่สำเร็จ';
    render();
  }

  function show(next) {
    const changedFinal = !job || job.id !== next.id || job.final.version !== next.final.version;
    job = next;
    form.templateId = job.template.templateId;
    if (job.final.has && job.final.current && changedFinal) view = 'video';
    render();
    clearTimeout(timer);
    if (job.busy && dialog.open) timer = setTimeout(poll, 1200);
  }

  async function poll() {
    if (!dialog.open || !job) return;
    try {
      const next = await host.api('job', { jobId: job.id });
      message = '';
      show(next);
    } catch (error) {
      message = 'ติดต่อโปรแกรมไม่ได้ ชั่วคราว · ' + error.message;
      timer = setTimeout(poll, 3000);
      render();
    }
  }

  // คำสั่งเรียงคิวกัน: แก้ข้อความเสร็จก่อนจึงกดสร้าง และกดซ้ำไม่เกิดงานซ้อน
  function send(op, payload) {
    chain = chain.then(async () => {
      try {
        const next = await host.api(op, { jobId: job && job.id, ...payload });
        message = '';
        if (next && next.id) show(next);
      } catch (error) {
        fail(error);
      }
    });
    return chain;
  }

  async function guard(work) {
    if (working) return;
    working = true;
    render();
    try {
      await work();
    } finally {
      working = false;
      render();
    }
  }

  const prepare = () => guard(async () => {
    const product = { ...form.product, verifiedBadge: form.verified ? (form.product.verifiedBadge || '') : '' };
    await (chain = chain.then(async () => {
      try {
        const made = await host.api('create', { rowId: host.rowId, templateId: form.templateId, product,
          productIndex: form.productIndex, channel: form.channel, voice: form.voice });
        job = null;
        message = '';
        show(made);
        show(await host.api('write', { jobId: made.id }));
      } catch (error) {
        fail(error);
      }
    }));
  });

  const manual = () => guard(async () => {
    const product = { ...form.product, verifiedBadge: form.verified ? (form.product.verifiedBadge || '') : '' };
    try {
      job = null;
      message = '';
      show(await host.api('create', { rowId: host.rowId, templateId: form.templateId, product,
        productIndex: form.productIndex, channel: form.channel, voice: form.voice }));
    } catch (error) {
      fail(error);
    }
  });

  function upload(op, file) {
    if (!file) return;
    if (file.size > 12 * 1024 * 1024) return fail(Error('ไฟล์ภาพใหญ่เกิน 12 MB'));
    const reader = new FileReader();
    reader.onload = () => { view = 'image'; send(op, { data: reader.result }); };
    reader.readAsDataURL(file);
  }

  // ---------------------------------------------------------------- วาดหน้าจอ
  const field = (label, control, hint) => h('label', { class: 'c10-field' }, h('span', {}, label), control,
    hint && h('small', {}, hint));
  const input = (value, onchange, props = {}) => h('input', { type: 'text', value, onchange: e => onchange(e.target.value), ...props });
  const select = (value, options, onchange, props = {}) => {
    const node = h('select', { onchange: e => onchange(e.target.value), ...props },
      options.map(([key, label]) => h('option', { value: key }, label)));
    node.value = value;
    return node;
  };
  const button = (label, onclick, cls = '', disabled = false) =>
    h('button', { type: 'button', class: cls, disabled, onclick }, label);

  function templateCards(locked) {
    if (!data.templates.length) {
      return h('p', { class: 'c10-note c10-warn' },
        'ยังไม่มีเทมเพลตจาก Template Center ที่รองรับวิดีโอ 10 วิ กดอัปเดตคลังเทมเพลต หรือให้ผู้ดูแลเผยแพร่เทมเพลตที่รองรับ');
    }
    return h('div', { class: 'c10-templates' }, data.templates.map(t => h('button', {
      type: 'button', class: 'c10-template' + (t.id === form.templateId ? ' on' : ''), disabled: locked,
      'aria-pressed': String(t.id === form.templateId), onclick: () => { form.templateId = t.id; render(); }
    }, t.preview ? h('img', { src: host.url({ kind: 'cover', template: t.id }), alt: '' }) : h('span', { class: 'c10-nocover' }, 'ไม่มีปก'),
      h('b', {}, t.name), h('small', {}, 'Meta AI · 9:16 · พูดไทย · ฉบับ ' + t.revision))));
  }

  function setupForm() {
    const p = form.product;
    const set = key => value => { p[key] = value; };
    return [
      h('h3', {}, 'ข้อมูลสินค้าจริง'),
      data.products.length ? field('สินค้าจากแถวงาน', select(String(form.productIndex ?? ''),
        [['', 'กรอกเอง'], ...data.products.map(x => [String(x.index), x.name.slice(0, 80)])],
        value => { pickProduct(value === '' ? null : Number(value)); render(); })) : null,
      field('ชื่อสินค้า *', input(p.name || '', set('name'), { maxlength: 200 })),
      h('div', { class: 'c10-two' },
        field('แบรนด์ (ไม่มีให้เว้น)', input(p.brand || '', set('brand'), { maxlength: 80 })),
        field('ประเภทสินค้า', input(p.category || '', set('category'), { maxlength: 80 }))),
      field('จุดเด่นจากหน้าสินค้า/ฉลาก', h('textarea', { rows: 3, maxlength: 1500, onchange: e => set('facts')(e.target.value) }, p.facts || ''),
        'เขียนเฉพาะที่ยืนยันได้ ข้อมูลที่ขัดกันจะไม่ถูกขึ้นเป็นตัวเลข'),
      field('ข้อความบนฉลากจริง (ถ้ามี)', input(p.labelText || '', set('labelText'), { maxlength: 600 })),
      h('div', { class: 'c10-two' },
        field('ป้ายวงกลม (จำนวน/จุดขาย)', input(p.verifiedBadge || '', set('verifiedBadge'), { maxlength: 12 })),
        h('label', { class: 'c10-check' }, h('input', { type: 'checkbox', checked: form.verified,
          onchange: e => { form.verified = e.target.checked; } }), h('span', {}, 'ตรวจกับฉลากจริงแล้ว จึงให้ขึ้นป้าย'))),
      h('div', { class: 'c10-two' },
        field('ช่องทางของคลิปนี้', select(form.channel,
          [...data.row.channels.map(c => [c.key, c.name]), ...(data.row.channels.some(c => c.key === 'none') ? [] : [['none', 'ยังไม่รู้ปลายทาง']])],
          value => { form.channel = value; }), data.row.note),
        field('ผู้พูด', select(form.voice, [['female', 'ผู้หญิง (ค่ะ)'], ['male', 'ผู้ชาย (ครับ)']], value => { form.voice = value; }))),
      h('div', { class: 'c10-actions' },
        button(working ? 'กำลังเตรียม…' : 'เตรียมตัวอย่าง (AI เขียนบท)', prepare, 'c10-primary', working || !form.templateId),
        button('เขียนบทเอง', manual, '', working || !form.templateId))
    ];
  }

  function counter(text) {
    const n = spoken(text);
    const r = data.rules;
    const [tone, label] = n < r.acceptMin ? ['bad', 'สั้นไป'] : n < r.min ? ['soso', 'สั้นเล็กน้อย'] :
      n <= r.max ? ['ok', 'พอดี'] : n <= r.acceptMax ? ['soso', 'ยาวเล็กน้อย'] : ['bad', 'ยาวไป'];
    return h('output', { class: 'c10-count c10-' + tone, id: 'c10Count' }, n + ' / ' + r.max + ' · ' + label);
  }

  function problemList(list, cls = 'c10-bad') {
    return list && list.length ? h('ul', { class: 'c10-problems ' + cls }, list.map(x => h('li', {}, x))) : null;
  }

  function editor() {
    const locked = job.busy || working;
    const g = job.graphics;
    const graphic = (key, label, max) => field(label, input(g[key] || '', value => send('edit', { graphics: { [key]: value } }),
      { maxlength: max, disabled: locked }), (job.problems.graphics[key] || []).join(' · '));
    return [
      h('h3', {}, 'บทพูด'),
      h('textarea', { id: 'c10Script', rows: 4, disabled: locked, 'aria-label': 'บทพูดภาษาไทย',
        oninput: e => document.getElementById('c10Count').replaceWith(counter(e.target.value)),
        onchange: e => send('edit', { script: e.target.value }) }, job.script),
      h('div', { class: 'c10-row' }, counter(job.script), h('small', {}, 'พูดจบภายในวินาทีที่ ' + data.rules.finishBy + ' แล้วโชว์สินค้าต่อเงียบ ๆ'),
        button('ให้ AI เขียนใหม่', () => send('write', {}), 'c10-small', locked)),
      problemList(job.problems.script),
      h('h3', {}, 'ข้อความบนคลิป'),
      h('div', { class: 'c10-two' }, graphic('headline', 'พาดหัวหลัก (≤16)', 16), graphic('subline', 'พาดหัวรอง', 32)),
      h('div', { class: 'c10-two' }, graphic('ribbon', 'ริบบิ้นจุดขาย (เว้นได้)', 24), graphic('cta', 'แถบชวน (เว้น = ไม่ขึ้น)', 30)),
      h('div', { class: 'c10-two' },
        field('ขนาดพาดหัว', select(g.size || 'normal', [['normal', 'ปกติ'], ['compact', 'เล็ก (หน้าอยู่สูง)']],
          value => send('edit', { graphics: { size: value } }), { disabled: locked })),
        field('ช่องทาง', select(job.channel, [...data.row.channels.map(c => [c.key, c.name]),
          ...(data.row.channels.some(c => c.key === 'none') ? [] : [['none', 'ยังไม่รู้ปลายทาง']])],
          value => send('edit', { channel: value }), { disabled: locked }))),
      g.badge ? h('p', { class: 'c10-note' }, 'ป้ายวงกลม: ' + g.badge + ' (ตรวจกับฉลากแล้ว)') : null,
      h('h3', {}, 'ภาพตั้งต้น 9:16'),
      h('div', { class: 'c10-row' },
        h('label', { class: 'c10-file' }, 'อัปโหลดภาพตั้งต้น', h('input', { type: 'file', accept: 'image/png,image/jpeg,image/webp',
          disabled: locked, onchange: e => upload('image', e.target.files[0]) })),
        h('label', { class: 'c10-file' }, job.photo.has ? 'เปลี่ยนรูปสินค้า' : 'อัปโหลดรูปสินค้า', h('input', { type: 'file',
          accept: 'image/png,image/jpeg,image/webp', disabled: locked, onchange: e => upload('photo', e.target.files[0]) })),
        button('ให้ Meta สร้างจากรูปสินค้า', () => { view = 'image'; send('makeImage', {}); }, 'c10-small', locked || !job.photo.has)),
      job.problems.image ? h('p', { class: 'c10-note c10-bad' }, job.problems.image) : null,
      job.busy && job.step === 'imaging' ? h('p', { class: 'c10-note' }, 'กำลังให้ Meta AI สร้างภาพตั้งต้น…') : null
    ];
  }

  function progress() {
    const at = STEPS.findIndex(([key]) => key === job.step);
    if (job.step === 'writing') return h('p', { class: 'c10-note', role: 'status' }, 'AI กำลังเขียนบทและพาดหัว…');
    if (at < 0) return null;
    return h('ol', { class: 'c10-steps', role: 'status' }, STEPS.map(([, label], i) =>
      h('li', { class: i < at ? 'done' : i === at ? 'now' : '' }, label)));
  }

  function actions() {
    const locked = job.busy || working;
    const parts = [progress()];
    if (job.error) parts.push(h('p', { class: 'c10-note c10-bad', role: 'alert' }, job.error));
    parts.push(problemList(job.warnings, 'c10-warn'));
    const row = h('div', { class: 'c10-actions' });
    if (job.open) {
      // มีคำขอค้าง: ดูผลของเดิมได้เสมอ ส่วนการส่งใหม่ต้องให้คนยืนยันก่อน
      row.append(button('ตรวจผลอีกครั้ง (ไม่ส่งใหม่)', () => send('start', {}), 'c10-primary', locked));
      if (job.state !== 'pending') {
        row.append(button('ฉันตรวจแชท Meta แล้ว ให้ส่งใหม่ได้', () => send('confirm', {}), '', locked));
      }
    } else if (!(job.final.has && job.final.current)) {
      const label = job.clip.current ? 'วางข้อความใหม่ (ใช้คลิปดิบเดิม)' : job.clip.has ? 'สร้างคลิปใหม่' : 'สร้างคลิป';
      row.append(button(label, () => send('start', {}), 'c10-primary', locked || !job.ready));
    }
    if (job.final.has) {
      row.append(h('a', { class: 'c10-download', download: '', href: host.url({ job: job.id, kind: 'final', download: 1, v: job.final.version }) },
        job.final.current ? 'ดาวน์โหลด MP4' : 'ดาวน์โหลด MP4 ฉบับก่อนแก้'));
    } else if (job.raw.has && !job.busy) {
      row.append(h('a', { class: 'c10-download', download: '', href: host.url({ job: job.id, kind: 'raw', download: 1 }) }, 'ดาวน์โหลดคลิปดิบ'));
    }
    row.append(button('เริ่มงานใหม่', () => { job = null; view = 'image'; message = ''; render(); }, '', working));
    if (job.clip.stale) {
      parts.push(h('p', { class: 'c10-note' }, 'บทพูด ผู้พูด หรือภาพเปลี่ยน ต้องสร้างคลิปใหม่'));
    } else if (job.final.has && !job.final.current) {
      parts.push(h('p', { class: 'c10-note' }, 'แก้เฉพาะข้อความ ใช้คลิปดิบเดิมได้ ไม่ต้องให้ Meta สร้างใหม่'));
    }
    parts.push(row);
    return parts;
  }

  function preview() {
    const frame = h('div', { class: 'c10-frame' });
    const tabs = h('div', { class: 'c10-tabs' });
    if (job && job.final.has) {
      tabs.append(button('ภาพ + ข้อความ', () => { view = 'image'; render(); }, view === 'image' ? 'on' : ''),
        button('คลิป MP4', () => { view = 'video'; render(); }, view === 'video' ? 'on' : ''));
    }
    if (job && job.final.has && view === 'video') {
      frame.append(h('video', { controls: true, playsInline: true, preload: 'auto',
        src: host.url({ job: job.id, kind: 'final', v: job.final.version }) }));
    } else if (job && job.image.has) {
      frame.append(h('img', { class: 'c10-base', alt: 'ภาพตั้งต้น', src: host.url({ job: job.id, kind: 'image', v: job.image.version }) }),
        h('img', { class: 'c10-over', alt: 'ตัวอย่างข้อความบนภาพ', src: host.url({ job: job.id, kind: 'overlay', v: job.overlayVersion }) }));
    } else if (job) {
      frame.append(h('p', {}, 'ยังไม่มีภาพตั้งต้น'),
        h('img', { class: 'c10-over', alt: 'ตัวอย่างตำแหน่งข้อความ', src: host.url({ job: job.id, kind: 'overlay', v: job.overlayVersion }) }));
    } else {
      frame.append(h('p', {}, 'ตัวอย่างจะขึ้นที่นี่'));
    }
    return h('div', { class: 'c10-preview' }, tabs, frame,
      h('small', {}, job ? job.template.name + ' · ฉบับ ' + job.template.revision + ' (ตรึงกับงานนี้)' : '10 วินาที · แนวตั้ง 9:16'));
  }

  function history() {
    if (!data.jobs.length && !job) return null;
    const list = job && !data.jobs.some(j => j.id === job.id)
      ? [{ id: job.id, name: job.product.name, createdAt: job.createdAt }, ...data.jobs] : data.jobs;
    return field('งานก่อนหน้าของแถวนี้', select(job ? job.id : '', [['', 'งานใหม่'], ...list.map(j =>
      [j.id, new Date(j.createdAt * 1000).toLocaleString('th-TH') + ' · ' + j.name.slice(0, 40)])],
      value => {
        if (!value) { job = null; view = 'image'; return render(); }
        job = null;
        view = 'image';
        send('job', { jobId: value });
      }));
  }

  function render() {
    if (!dialog || !dialog.open) return;
    const active = document.activeElement;
    const keep = active && active.id === 'c10Script' && job && active.value !== job.script
      ? { value: active.value, at: active.selectionStart } : null;
    const scroll = dialog.querySelector('.c10-panel')?.scrollTop || 0;
    const head = h('header', {}, h('div', {}, h('h2', { id: 'c10Title' }, 'วิดีโอ 10 วิ'),
      h('small', {}, (data && data.row.name ? data.row.name + ' · ' : '') + 'Meta AI · 9:16 · พูดไทย · ดูตัวอย่างและดาวน์โหลดเท่านั้น ไม่โพสต์')),
      button('ปิด', () => dialog.close(), 'c10-small'));
    if (!data) {
      dialog.replaceChildren(head, h('p', { class: 'c10-note c10-bad', role: 'alert' }, message || 'กำลังโหลด…'));
      return;
    }
    const panel = h('div', { class: 'c10-panel' },
      history(),
      h('h3', {}, 'เทมเพลต'), templateCards(!!job),
      data.tools ? null : h('p', { class: 'c10-note c10-bad' }, 'ไม่พบ FFmpeg ในเครื่องนี้ จึงยังสร้างคลิปไม่ได้'),
      job ? [...editor(), ...actions()] : setupForm(),
      message ? h('p', { class: 'c10-note c10-bad', role: 'alert' }, message) : null);
    dialog.replaceChildren(head, h('div', { class: 'c10-body' }, preview(), panel));
    panel.scrollTop = scroll;
    const script = keep && document.getElementById('c10Script');
    if (script) {
      script.value = keep.value;
      script.focus();
      script.setSelectionRange(keep.at, keep.at);
    }
  }

  window.MetaClip10 = { open, spoken, RUNNING };
})();
