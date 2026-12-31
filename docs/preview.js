// This silent, local timeline does not connect to the visitor's music player.
const $ = selector => document.querySelector(selector);
const player = $('#player');
const seek = $('.timeline input');
const toggle = $('#toggle');
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const lines = [
  'And as the evening settles in',
  'The city lights are drifting by',
  'We paint the sky in ultraviolet',
  'And let the morning find us here',
  'A paper moon above the wires',
  'The last train hums beneath our feet',
  'Your jacket glows along the seams',
  'The harbor wears a thousand stars',
  'We count them through the window',
  'A signal flickers on the hill',
  'We ride the blue line home again',
  'The rooftops turn to silhouettes'
];
const duration = 48;
const interval = duration / lines.length;
let position = Number(seek.value);
let previousLine = -1;
let playing = false;
let lastTick, frame;
function draw(seconds) {
  position = (seconds + duration) % duration;
  seek.value = position;
  seek.style.setProperty('--fill', position / duration * 100 + '%');
  $('#elapsed').textContent = '0:' + String(Math.floor(position)).padStart(2, '0');
  seek.setAttribute('aria-valuetext', Math.floor(position) + ' seconds of 48');
  const index = Math.floor(position / interval);
  if (index === previousLine) return;
  $('#before').textContent = lines.at(index - 1);
  $('#current').textContent = lines[index];
  $('#after').textContent = lines[(index + 1) % lines.length];
  if (previousLine >= 0 && !reduced.matches) {
    $('.verse').animate([{ opacity: .5, transform: 'translateY(6px)' }, { opacity: 1, transform: 'none' }],
      {duration: 320, easing: 'ease-out'});
  }
  previousLine = index;
}
function tick(now) {
  if (now - lastTick >= 50) {
    draw(position + (now - lastTick) / 1000);
    lastTick = now;
  }
  frame = requestAnimationFrame(tick);
}
function setPlaying(value) {
  playing = value;
  cancelAnimationFrame(frame);
  const label = (playing ? 'Pause' : 'Play') + ' silent preview';
  toggle.title = label;
  toggle.setAttribute('aria-label', label);
  $('#toggle use').setAttribute('href', playing ? '#pause' : '#play');
  if (playing && !document.hidden && !$('#viewer').open && playerVisible) {
    lastTick = performance.now();
    frame = requestAnimationFrame(tick);
  }
}
let playerVisible = true;
new IntersectionObserver(([entry]) => {
  playerVisible = entry.isIntersecting;
  setPlaying(playing);
}).observe(player);
document.addEventListener('visibilitychange', () => setPlaying(playing));
toggle.onclick = () => setPlaying(!playing);
seek.oninput = () => draw(Number(seek.value));
$('#prev').onclick = () => draw((previousLine - 1) * interval);
$('#next').onclick = () => draw((previousLine + 1) * interval);
draw(position);
setPlaying(!reduced.matches);
reduced.addEventListener('change', event => { if (event.matches) setPlaying(false); });

const tints = ['#d9c6ff', '#9afade', '#ffbea8', '#fff'];
let color = 0;
$('#style').onclick = () => {
  color = (color + 1) % tints.length;
  player.style.setProperty('--highlight', tints[color]);
};

// Move within the illustration. Keep the intro buttons and the navigation accessible.
let x = 0, y = 0, drag;
function place(dx, dy) {
  const bounds = $('.hero').getBoundingClientRect();
  const rect = player.getBoundingClientRect();
  const clamp = (n, low, high) => Math.max(low, Math.min(high, n));
  x += clamp(dx, bounds.left + 8 - rect.left, bounds.right - 8 - rect.right);
  y += clamp(dy, $('.actions').getBoundingClientRect().bottom + 6 - rect.top, bounds.bottom - 8 - rect.bottom);
  player.style.transform = 'translate(' + x + 'px,' + y + 'px)';
  $('.hint').style.visibility = Math.abs(y) > 10 || Math.abs(x) > 10 ? 'hidden' : '';
}
const reset = () => place(-x, -y);
$('#compact').onclick = event => {
  event.currentTarget.setAttribute('aria-pressed', player.classList.toggle('compact'));
  place(0, 0);
};
// The grip is for moving the preview, never for browser panning or flinging.
$('#move').addEventListener('touchstart', event => {
  if (event.touches.length === 1 && event.cancelable) event.preventDefault();
}, {passive: false});
player.onpointerdown = event => {
  if (event.button !== 0 || event.target.closest('button:not(#move),input')) return;
  if (event.pointerType === 'touch' && !event.target.closest('#move')) return;
  drag = {id: event.pointerId, x: event.clientX, y: event.clientY};
  player.setPointerCapture(event.pointerId);
  player.classList.add('moving');
};
player.onpointermove = event => {
  if (drag?.id !== event.pointerId) return;
  place(event.clientX - drag.x, event.clientY - drag.y);
  drag.x = event.clientX;
  drag.y = event.clientY;
};
player.onlostpointercapture = () => {
  drag = null;
  player.classList.remove('moving');
};
$('#move').onkeydown = event => {
  const arrows = {ArrowRight:[20,0], ArrowLeft:[-20,0], ArrowUp:[0,-20], ArrowDown:[0,20]};
  if (arrows[event.key]) {
    event.preventDefault();
    place(...arrows[event.key]);
  }
  if (['Enter', ' ', 'Home'].includes(event.key)) reset();
};
window.addEventListener('resize', reset);

// Hand-authored pronunciation examples, independent of the desktop app's online service.
const samples = [
  ['ja', '青い空に歌う', 'Aoi sora ni utau'],
  ['ko', '별빛 아래 노래해', 'Byeolbit arae noraehae'],
  ['hi', 'तारों के नीचे', 'Taaron ke neeche'],
  ['ar', 'تحت ضوء القمر', 'Tahta daw’ al-qamar'],
  ['ru', 'Под светом луны', 'Pod svetom luny'],
  ['zh', '在星空下', 'Zài xīngkōng xià']
];
function sample() {
  const [lang, text, latin] = samples[$('#language').selectedIndex];
  $('#script').lang = lang;
  $('#script').textContent = text;
  $('#reading').textContent = latin;
}
$('#language').onchange = sample;
$('#aa').onclick = event => {
  $('#reading').hidden = !$('#reading').hidden;
  event.currentTarget.setAttribute('aria-pressed', !$('#reading').hidden);
};
sample();

const shot = $('.shot img');
const choices = document.querySelectorAll('.choices button');
for (const button of choices) {
  button.onclick = () => {
    for (const item of choices) item.setAttribute('aria-pressed', item === button);
    shot.alt = button.dataset.alt;
    shot.src = './assets/' + button.dataset.image + '.webp';
  };
}
const viewer = $('#viewer');
const video = $('#viewer video');
const still = $('#viewer img');
function openViewer(movie) {
  video.hidden = !movie;
  still.hidden = movie;
  viewer.showModal();
  setPlaying(playing);
}
$('.shot').onclick = () => {
  still.src = shot.src;
  still.alt = shot.alt;
  openViewer(false);
};
$('#watch').onclick = event => {
  if (!viewer.showModal) return;
  event.preventDefault();
  openViewer(true);
  video.play().catch(() => { /* Native controls remain available for manual play. */ });
};
$('.close').onclick = () => viewer.close();
viewer.onclick = event => { if (event.target === viewer) viewer.close(); };
viewer.onclose = () => {
  video.pause();
  video.currentTime = 0;
  setPlaying(playing);
};
function revealSection() {
  if (['#privacy','#install'].includes(location.hash)) $(location.hash).open = true;
}
window.addEventListener('hashchange', revealSection);
revealSection();
