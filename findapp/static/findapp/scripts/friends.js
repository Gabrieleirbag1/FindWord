//++++++++++++++++++++++++++++ BULLES ++++++++++++++++++++++++++++//
var bubbleCount = 30;
var bubbleField = document.getElementById("bubble-field");

//generate bubbles with randomly timed animation durations
for (let i = 0; i < bubbleCount; i++) {
  const randNum = Math.floor(Math.random() * 20) + 1;
  const animDur = 2 + (0.5 * randNum);
  const moveEl = document.createElement('div');
  moveEl.setAttribute('class', 'bubble-rise');
  moveEl.setAttribute('style', 'animation-duration: ' + animDur + 's;');

  const bubbleEl = document.createElement('div');
  bubbleEl.setAttribute('class', 'bubble');

  moveEl.appendChild(bubbleEl);
  bubbleField.appendChild(moveEl);
}

//++++++++++++++++++++++++++++ POISSONS ++++++++++++++++++++++++++++//
// Chaque poisson a sa propre "personnalité" tirée au hasard et choisit
// lui-même où nager, quand flâner et quand sprinter : aucun trajet n'est écrit à l'avance.
document.addEventListener('DOMContentLoaded', function() {
  const tank = document.getElementById('fish-tank');
  const fishEls = Array.from(document.querySelectorAll('.fish'));
  if (!tank || fishEls.length === 0) return;

  // Etendue visuelle d'un poisson autour de son point d'origine (cf. CSS des nageoires)
  const MARGIN_LEFT = 55, MARGIN_RIGHT = 120, MARGIN_TOP = 30, MARGIN_BOTTOM = 95;
  const MAX_TILT = 25; // degrés

  const rand = (min, max) => min + Math.random() * (max - min);
  const clamp = (v, min, max) => Math.min(max, Math.max(min, v));

  // Echelle des poissons, réglée en CSS (--fish-scale, plus petite sur mobile)
  function fishScale() {
    return parseFloat(getComputedStyle(tank).getPropertyValue('--fish-scale')) || 1;
  }

  function bounds() {
    const w = tank.clientWidth, h = tank.clientHeight, k = fishScale();
    return {
      minX: MARGIN_LEFT * k, maxX: Math.max(MARGIN_LEFT * k, w - MARGIN_RIGHT * k),
      minY: MARGIN_TOP * k, maxY: Math.max(MARGIN_TOP * k, h - MARGIN_BOTTOM * k),
    };
  }

  function createFish(el) {
    const b = bounds();
    const fish = {
      el,
      sprite: el.querySelector('.fish-sprite'),
      x: rand(b.minX, b.maxX),
      y: rand(b.minY, b.maxY),
      vx: 0,
      vy: 0,
      facing: Math.random() < 0.5 ? 1 : -1,
      tilt: 0,
      // Personnalité
      cruiseSpeed: rand(35, 110),          // px/s
      agility: rand(0.6, 2.2),             // vitesse de réaction des virages
      laziness: rand(0.15, 0.7),           // probabilité de flâner en arrivant
      boldness: rand(0.02, 0.12),          // fréquence des sprints soudains (par seconde)
      depth: Math.random(),                // profondeur préférée (0 = surface, 1 = fond)
      wobblePhase: rand(0, Math.PI * 2),
      wobbleSpeed: rand(1.2, 3),
      // Etat courant
      mode: 'swim',
      modeUntil: 0,
      speed: 0,
      target: null,
    };
    pickTarget(fish, 0);
    return fish;
  }

  function pickTarget(fish, now) {
    const b = bounds();
    // La profondeur cible tend vers la zone préférée du poisson, avec de l'aléatoire
    const preferredY = b.minY + fish.depth * (b.maxY - b.minY);
    const spreadY = (b.maxY - b.minY) * rand(0.15, 0.6);
    fish.target = {
      x: rand(b.minX, b.maxX),
      y: clamp(preferredY + rand(-spreadY, spreadY), b.minY, b.maxY),
    };
    fish.mode = 'swim';
    fish.speed = fish.cruiseSpeed * rand(0.6, 1.4);
    // Abandonne parfois sa destination en route pour une autre
    fish.modeUntil = now + rand(3, 14) * 1000;
  }

  function startIdle(fish, now) {
    fish.mode = 'idle';
    fish.modeUntil = now + rand(0.8, 5) * 1000;
  }

  function startDart(fish, now) {
    const b = bounds();
    const angle = rand(0, Math.PI * 2);
    const distance = rand(120, 320);
    fish.target = {
      x: clamp(fish.x + Math.cos(angle) * distance, b.minX, b.maxX),
      y: clamp(fish.y + Math.sin(angle) * distance * 0.5, b.minY, b.maxY),
    };
    fish.mode = 'dart';
    fish.speed = fish.cruiseSpeed * rand(2.5, 4);
    fish.modeUntil = now + rand(0.6, 1.4) * 1000;
  }

  function update(fish, dt, now) {
    // Décisions
    if (fish.mode !== 'dart' && Math.random() < fish.boldness * dt) {
      startDart(fish, now);
    } else if (now > fish.modeUntil) {
      if (fish.mode === 'idle' || fish.mode === 'dart') pickTarget(fish, now);
      else Math.random() < fish.laziness ? startIdle(fish, now) : pickTarget(fish, now);
    }

    // Vitesse souhaitée
    let desiredVx = 0, desiredVy = 0;
    if (fish.mode === 'idle') {
      // Flâne : petite dérive aléatoire
      desiredVx = Math.sin(now / 1000 * fish.wobbleSpeed + fish.wobblePhase) * 6;
      desiredVy = Math.cos(now / 1300 * fish.wobbleSpeed + fish.wobblePhase) * 4;
    } else {
      const dx = fish.target.x - fish.x;
      const dy = fish.target.y - fish.y;
      const dist = Math.hypot(dx, dy);
      if (dist < 15) {
        if (fish.mode === 'dart') pickTarget(fish, now);
        else Math.random() < fish.laziness ? startIdle(fish, now) : pickTarget(fish, now);
      } else {
        // Ralentit à l'approche de la cible
        const speed = fish.speed * Math.min(1, dist / 80);
        desiredVx = dx / dist * speed;
        desiredVy = dy / dist * speed;
      }
    }

    // Inertie : on se rapproche progressivement de la vitesse souhaitée
    const steer = Math.min(1, fish.agility * (fish.mode === 'dart' ? 3 : 1) * dt);
    fish.vx += (desiredVx - fish.vx) * steer;
    fish.vy += (desiredVy - fish.vy) * steer;

    // Ondulation verticale naturelle
    const bob = Math.sin(now / 1000 * fish.wobbleSpeed + fish.wobblePhase) * 8;

    const b = bounds();
    fish.x = clamp(fish.x + fish.vx * dt, b.minX, b.maxX);
    fish.y = clamp(fish.y + (fish.vy + bob) * dt, b.minY, b.maxY);

    // Orientation : le poisson regarde dans le sens où il nage
    if (Math.abs(fish.vx) > 8) fish.facing = fish.vx > 0 ? 1 : -1;
    const targetTilt = Math.abs(fish.vx) + Math.abs(fish.vy) > 5
      ? clamp(Math.atan2(fish.vy, Math.abs(fish.vx)) * 180 / Math.PI, -MAX_TILT, MAX_TILT)
      : 0;
    fish.tilt += (targetTilt - fish.tilt) * Math.min(1, 4 * dt);
  }

  function render(fish, k) {
    fish.el.style.transform = `translate(${fish.x}px, ${fish.y}px)`;
    if (fish.sprite) {
      fish.sprite.style.transform = `scale(${fish.facing * k}, ${k}) rotate(${fish.tilt}deg)`;
    }
  }

  const fishes = fishEls.map(createFish);
  fishes.forEach(fish => render(fish, fishScale()));

  let last = performance.now();
  function frame(now) {
    // Limite le pas de temps (onglet en arrière-plan, etc.)
    const dt = Math.min(0.1, (now - last) / 1000);
    last = now;
    const k = fishScale();
    fishes.forEach(fish => {
      update(fish, dt, now);
      render(fish, k);
    });
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
});
