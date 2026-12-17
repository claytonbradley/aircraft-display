const cards = document.getElementById('tracked-cards');
const status = document.getElementById('tracked-status');
const updated = document.getElementById('tracked-updated');

function addText(parent, tag, className, value) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.textContent = value == null || value === '' ? '—' : String(value);
  parent.append(node);
  return node;
}

function renderCard(aircraft) {
  const card = document.createElement('article');
  card.className = 'tracked-card';
  addText(card, 'div', 'tracked-tail', aircraft.registration);
  addText(card, 'div', 'tracked-model', aircraft.aircraft || 'Aircraft type unavailable');
  addText(card, 'div', 'tracked-state', aircraft.status);
  if (aircraft.status === 'Last reported' || aircraft.status === 'At airport') {
    if (aircraft.airport) {
      const airportCode = aircraft.airport.ident ? ` (${aircraft.airport.ident})` : '';
      addText(card, 'div', 'tracked-airport', `${aircraft.airport.name}${airportCode}`);
    } else {
      addText(card, 'div', 'tracked-coordinates', `${Number(aircraft.latitude).toFixed(3)}°, ${Number(aircraft.longitude).toFixed(3)}°`);
    }
    const reportedAt = aircraft.reported_at
      ? new Date(aircraft.reported_at * 1000).toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'})
      : 'Time unavailable';
    addText(card, 'div', 'tracked-reported-at', `Reported ${reportedAt}`);
    const details = [];
    if (typeof aircraft.altitude === 'number') details.push(`${Math.round(aircraft.altitude).toLocaleString()} ft`);
    if (aircraft.status !== 'At airport' && typeof aircraft.speed === 'number') {
      details.push(`${Math.round(aircraft.speed)} kt`);
    }
    const callsign = aircraft.callsign ? aircraft.callsign.trim() : '';
    if (callsign && callsign.toUpperCase() !== String(aircraft.registration || '').trim().toUpperCase()) {
      details.push(callsign);
    }
    addText(card, 'div', 'tracked-details', details.join(' · '));
    const map = document.createElement('a');
    map.href = `https://www.openstreetmap.org/?mlat=${encodeURIComponent(aircraft.latitude)}&mlon=${encodeURIComponent(aircraft.longitude)}#map=8/${encodeURIComponent(aircraft.latitude)}/${encodeURIComponent(aircraft.longitude)}`;
    map.target = '_blank';
    map.rel = 'noopener noreferrer';
    map.textContent = 'View on map ↗';
    card.append(map);
  }
  return card;
}

async function refreshTracked() {
  try {
    const response = await fetch('/api/tracked', {cache: 'no-store'});
    if (!response.ok) throw new Error('Service unavailable');
    const data = await response.json();
    const aircraft = data.aircraft || [];
    cards.replaceChildren(...aircraft.map(renderCard));
    status.textContent = `${aircraft.length} TAIL NUMBERS`;
    status.classList.remove('offline');
    updated.textContent = data.updated ? `Last position check ${new Date(data.updated * 1000).toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'})}` : 'Waiting for first position check';
    if (!aircraft.length) addText(cards, 'p', 'tracked-empty', 'Add tail numbers to tracked_tail_numbers in config.json to get started.');
  } catch (_) {
    status.textContent = 'SERVICE OFFLINE';
    status.classList.add('offline');
  }
}

refreshTracked();
setInterval(refreshTracked, 10000);
