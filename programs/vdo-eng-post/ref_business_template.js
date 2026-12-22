// Shared business template: composition follows the shot, never a sample's IDs.
const businessTemplatePrevious = window.renderShot;

function businessTemplateProp(shot, x, base, width) {
 const image = pictures.get(shot.prop);
 if (!image) return;
 const progress = businessEase(U / .7);
 const flatten = shot.focus === 'hands' && shot.pose === 'fold' ? 1 - .22 * progress : 1;
 const drift = shot.pose === 'give' ? 26 * (progress - 1) : Math.sin(T * 1.8) * 1.5;
 c.save();c.translate(x + drift, base);c.scale(1, flatten);
 c.drawImage(image, -width / 2, -width, width, width);c.restore();
}

function businessTemplateActors(shot, layout) {
 const solo = layout === 'person';
 const main = shot.left || shot.right || Object.keys(film.cast)[0];
 if (!main) return;
 if (solo) {
  businessPerson(main, 395, 1510, 2.05, 1, shot.left ? shot.pose : shot.otherPose,
                 shot.left ? shot.face : shot.otherFace, .4);
  return;
 }
 const wide = layout === 'wide';
 const size = wide ? 1.22 : 1.75, ground = wide ? 1160 : 1420;
 if (shot.left) businessPerson(shot.left, wide ? 135 : 158, ground, size, 1, shot.pose, shot.face, .4);
 if (shot.right) businessPerson(shot.right, wide ? 595 : 609, ground, size, -1, shot.otherPose, shot.otherFace, 1.2);
 if (!shot.left && !shot.right) businessPerson(main, 160, ground, size, 1, shot.pose, shot.face, .4);
}

function businessTemplateAmount(text) {
 if (!text) return text;
 const match = text.match(/\d[\d,]*(?:\.\d+)?/);
 if (!match) return text;
 const amount = Number(match[0].replace(/,/g, ''));
 if (!Number.isFinite(amount)) return text;
 const decimals = match[0].includes('.') ? match[0].split('.')[1].length : 0;
 const value = amount * businessEase(U / .8);
 return text.replace(match[0], value.toLocaleString('en-US', {maximumFractionDigits: decimals,
                                                          minimumFractionDigits: decimals}));
}

window.renderShot = (frame, index) => {
 if (film.directionPreset !== 'business') return businessTemplatePrevious(frame, index);
 const shot = film.shots[index];T = frame / 30;U = Math.max(0, T - shot.start);
 c.setTransform(1, 0, 0, 1, 0, 0);c.globalAlpha = 1;c.lineCap = c.lineJoin = 'round';
 c.fillStyle = '#7EC8E8';c.fillRect(0, 0, 720, 1280);
 const background = pictures.get(shot.place);
 if (background) c.drawImage(background, 0, 0, 720, 1280);
 const layout = shot.focus || (shot.close ? 'object' : 'people');
 const progress = businessEase(U / .8);
 const left = film.cast[shot.left] || film.cast[Object.keys(film.cast)[0]];
 const right = film.cast[shot.right];
 if (layout === 'money') {
  c.fillStyle = '#BC3385';c.fillRect(0, 0, 720, 1280);
  line(35, 1025, 685, 1025, '#79305F', 4);
  businessTemplateProp(shot, 360, 1250, 690);
 } else if (layout === 'phone') {
  businessTemplateProp(shot, 360, 1285, 650);
  businessReach(790, 1225, 515 + 5 * Math.sin(T * 2), 986, left?.color || '#2465C5', false, .1);
 } else if (layout === 'hands') {
  businessTable(1080);
  businessTemplateProp(shot, 360, 1375, 730);
  const folded = shot.pose === 'fold' ? 80 * progress : 0;
  businessReach(-70, 1140, 232 + 10 * progress, 1000 + folded + Math.sin(T * 2) * 5,
                left?.color || '#2465C5', false, .2);
  businessReach(790, 1160, 507 - 10 * progress, 1034 + folded - Math.sin(T * 2) * 5,
                right?.color || left?.color || '#2465C5', false, -.25);
 } else if (layout === 'object') {
  businessTable(1095);businessTemplateProp(shot, 360, 1330, 740);
 } else {
  businessTemplateActors(shot, layout);
  if (layout !== 'wide') businessTable(1135);
  businessTemplateProp(shot, layout === 'wide' ? 393 : 346,
                       layout === 'wide' ? 1250 : 1450, layout === 'wide' ? 520 : 610);
 }
 if (shot.headline) {
  const text = index === 0 ? businessTemplateAmount(shot.headline) : shot.headline;
  businessText(text, 360, index === 0 ? 167 : 173, index === 0 ? 76 : 42,
               index === 0 || layout === 'money' ? '#FFE079' : '#FFF6DD', 652);
 }
 businessCaption(shot.sub || shot.say);
 if (shot.fact || shot.source) {
  rect(24, 1174, 672, 87, '#193C65ED', null, 0, 7);
  if (shot.fact) businessText(shot.fact, 360, 1200, 25, '#FFF1D2', 640);
  if (shot.source) businessText(shot.source, 360, 1237, 19, '#E0E8EE', 640);
 }
 return c.canvas.toDataURL('image/jpeg', .95).split(',')[1];
};
