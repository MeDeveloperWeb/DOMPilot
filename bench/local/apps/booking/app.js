/* CareClinic - doctor appointment booking (client routes under /booking).
 * Fixed clock: today is Tue 1 Dec 2026 (Kit.TODAY). State: sessionStorage care_bookings, care_verified. */
(function () {
  'use strict';
  const { store, esc, toast, modal, iso, fromIso, longDate, shortDate, MONTHS, DAYS } = Kit;
  const TODAY = Kit.TODAY;
  const root = document.getElementById('root');

  const DOCTORS = [
    { slug: 'neha-kapoor', name: 'Dr. Neha Kapoor', dept: 'Dermatology', days: [1, 2, 3, 4, 5, 6], fee: 800, exp: 12, langs: 'English, Hindi' },
    { slug: 'pooja-malhotra', name: 'Dr. Pooja Malhotra', dept: 'Dermatology', days: [1, 3, 5], fee: 700, exp: 8, langs: 'English, Hindi, Punjabi' },
    { slug: 'suresh-menon', name: 'Dr. Suresh Menon', dept: 'Cardiology', days: [1, 2, 3, 4, 5], fee: 1200, exp: 22, langs: 'English, Malayalam, Hindi' },
    { slug: 'imran-qureshi', name: 'Dr. Imran Qureshi', dept: 'Cardiology', days: [2, 4, 6], fee: 1000, exp: 15, langs: 'English, Urdu, Hindi' },
    { slug: 'arjun-rao', name: 'Dr. Arjun Rao', dept: 'Orthopedics', days: [1, 3, 5], fee: 900, exp: 17, langs: 'English, Telugu, Hindi' },
    { slug: 'kavita-das', name: 'Dr. Kavita Das', dept: 'Pediatrics', days: [1, 2, 3, 4, 5, 6], fee: 600, exp: 10, langs: 'English, Bengali, Hindi' },
    { slug: 'rohan-bhatt', name: 'Dr. Rohan Bhatt', dept: 'General Medicine', days: [1, 2, 3, 4, 5, 6], fee: 500, exp: 6, langs: 'English, Gujarati, Hindi' },
    { slug: 'anita-joshi', name: 'Dr. Anita Joshi', dept: 'ENT', days: [2, 4, 6], fee: 750, exp: 14, langs: 'English, Marathi, Hindi' },
  ];
  const DOC = Object.fromEntries(DOCTORS.map((d) => [d.slug, d]));
  const DEPTS = [...new Set(DOCTORS.map((d) => d.dept))];
  const TIMES = ['09:00', '09:30', '10:00', '10:30', '11:00', '11:30', '12:00', '12:30', '14:00', '14:30', '15:00', '15:30', '16:00', '16:30', '17:00'];
  const label12 = (t) => { const [h, m] = t.split(':').map(Number); return ((h + 11) % 12 + 1) + ':' + String(m).padStart(2, '0') + (h < 12 ? ' AM' : ' PM'); };
  const ALWAYS_BOOKED = new Set(['rohan-bhatt|2026-12-22|09:00']);
  const ALWAYS_FREE = new Set(['neha-kapoor|2026-12-15|10:30', 'arjun-rao|2027-01-08|15:00', 'rohan-bhatt|2026-12-22|09:30',
    'neha-kapoor|2026-12-18|16:00', 'arjun-rao|2027-01-04|14:30', 'kavita-das|2026-12-21|11:30']);
  const MAX = new Date(2027, 1, 28);                      // bookable up to end of Feb 2027

  const SEED = [
    { ref: 'BK-2093', doctor: 'neha-kapoor', date: '2026-12-10', time: '11:00', patient: 'Prakash Kumar', phone: '9876501234', reason: 'Follow-up', status: 'Confirmed' },
    { ref: 'BK-2117', doctor: 'suresh-menon', date: '2026-12-11', time: '09:30', patient: 'Riya Singh', phone: '9123456780', reason: 'ECG review', status: 'Confirmed' },
    { ref: 'BK-2140', doctor: 'arjun-rao', date: '2026-12-14', time: '15:00', patient: 'Aman Verma', phone: '9988776655', reason: 'Knee pain', status: 'Confirmed' },
    { ref: 'BK-2155', doctor: 'kavita-das', date: '2026-12-16', time: '10:00', patient: 'Anaya Gupta', phone: '9090909090', reason: 'Vaccination', status: 'Confirmed' },
  ];
  const bookings = () => store.init('care_bookings', SEED);
  const setBookings = (b) => store.set('care_bookings', b);
  bookings();

  function hash(s) { let h = 0; for (const ch of s) h = (h * 31 + ch.charCodeAt(0)) >>> 0; return h; }
  function isBooked(doc, date, time, exceptRef) {
    const key = doc + '|' + date + '|' + time;
    if (ALWAYS_FREE.has(key)) return bookings().some((b) => b.ref !== exceptRef && b.status === 'Confirmed' && b.doctor === doc && b.date === date && b.time === time);
    if (ALWAYS_BOOKED.has(key)) return true;
    if (hash(key) % 4 === 0) return true;                 // other patients
    return bookings().some((b) => b.ref !== exceptRef && b.status === 'Confirmed' && b.doctor === doc && b.date === date && b.time === time);
  }
  const available = (doc, d) => d >= TODAY && d <= MAX && DOC[doc].days.includes(d.getDay());

  function shell(inner, title) {
    root.innerHTML = `
      <header class="top"><a class="logo" href="/booking/"><span class="cross" aria-hidden="true">+</span> CareClinic</a>
        <nav class="topnav"><a href="/booking/doctors">Find a doctor</a><a href="/booking/manage">Manage booking</a><a href="/booking/contact">Contact</a></nav>
        <span class="spacer"></span><span class="muted small">Helpline 1800-000-123</span></header>
      <main class="wrap" id="main">${inner}</main>
      <footer class="foot muted small">CareClinic bench fixture · today is ${longDate(TODAY)}</footer>`;
    document.title = (title ? title + ' · ' : '') + 'CareClinic';
    return document.getElementById('main');
  }

  // ---------- calendar popover ----------
  function datePicker(host, cfg) {
    // cfg: { doctor, value (iso|null), onPick(iso) }
    let view = cfg.value ? fromIso(cfg.value) : new Date(TODAY);
    view = new Date(view.getFullYear(), view.getMonth(), 1);
    host.innerHTML = `
      <div class="date-field"><input type="text" id="date-input" readonly placeholder="Select a date" value="${cfg.value ? esc(shortDate(fromIso(cfg.value))) : ''}" aria-label="Appointment date">
        <button type="button" class="icon-btn" id="cal-btn" aria-label="Open calendar">\u{1F4C5}</button></div>
      <div class="cal" id="cal" role="dialog" aria-label="Choose a date" hidden></div>`;
    const cal = host.querySelector('#cal');
    function paint() {
      const y = view.getFullYear(), m = view.getMonth();
      const first = new Date(y, m, 1);
      const daysIn = new Date(y, m + 1, 0).getDate();
      const canPrev = new Date(y, m, 1) > new Date(TODAY.getFullYear(), TODAY.getMonth(), 1);
      const canNext = new Date(y, m + 1, 1) <= MAX;
      let cells = '';
      for (let i = 0; i < first.getDay(); i++) cells += '<span class="day empty"></span>';
      for (let d = 1; d <= daysIn; d++) {
        const dt = new Date(y, m, d);
        const ok = available(cfg.doctor, dt);
        const sel = cfg.value === iso(dt);
        cells += `<button type="button" class="day${sel ? ' selected' : ''}${iso(dt) === iso(TODAY) ? ' today' : ''}" data-date="${iso(dt)}" aria-label="${DAYS[dt.getDay()]}, ${longDate(dt)}"${ok ? '' : ' disabled'}>${d}</button>`;
      }
      cal.innerHTML = `<div class="cal-head"><button type="button" class="icon-btn" aria-label="Previous month" data-nav="-1"${canPrev ? '' : ' disabled'}>‹</button>
          <span class="cal-title" id="cal-title">${MONTHS[m]} ${y}</span>
          <button type="button" class="icon-btn" aria-label="Next month" data-nav="1"${canNext ? '' : ' disabled'}>›</button></div>
        <div class="cal-grid">${['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'].map((w) => `<span class="dow">${w}</span>`).join('')}${cells}</div>
        <div class="muted small">Greyed-out days: doctor not available.</div>`;
    }
    const open = (on) => { cal.hidden = !on; if (on) paint(); };
    host.querySelector('#date-input').addEventListener('click', () => open(cal.hidden));
    host.querySelector('#cal-btn').addEventListener('click', () => open(cal.hidden));
    cal.addEventListener('click', (e) => {
      const nav = e.target.closest('[data-nav]');
      if (nav && !nav.disabled) { view = new Date(view.getFullYear(), view.getMonth() + Number(nav.dataset.nav), 1); paint(); return; }
      const day = e.target.closest('.day[data-date]');
      if (day && !day.disabled) {
        cfg.value = day.dataset.date;
        host.querySelector('#date-input').value = shortDate(fromIso(cfg.value));
        open(false);
        cfg.onPick(cfg.value);
      }
    });
    document.addEventListener('mousedown', (e) => { if (!host.contains(e.target)) cal.hidden = true; });
  }

  function slotPicker(host, doctor, date, value, exceptRef, onPick) {
    if (!date) { host.innerHTML = '<p class="muted">Pick a date to see available times.</p>'; return; }
    const group = (title, list) => `<div class="slot-group"><div class="muted small">${title}</div><div class="slots">${list.map((t) => {
      const booked = isBooked(doctor, date, t, exceptRef);
      return `<button type="button" class="slot${booked ? ' booked' : ''}${t === value ? ' selected' : ''}" data-time="${t}"${booked ? ' disabled title="Booked"' : ''} aria-pressed="${t === value}">${label12(t)}</button>`;
    }).join('')}</div></div>`;
    host.innerHTML = group('Morning', TIMES.filter((t) => t < '13:00')) + group('Afternoon', TIMES.filter((t) => t >= '13:00')) +
      '<p class="muted small">Struck-out times are already booked.</p>';
    host.onclick = (e) => {
      const b = e.target.closest('.slot');
      if (!b || b.disabled) return;
      host.querySelectorAll('.slot').forEach((x) => { x.classList.toggle('selected', x === b); x.setAttribute('aria-pressed', String(x === b)); });
      onPick(b.dataset.time);
    };
  }

  // ---------- views ----------
  function home() {
    shell(`
      <section class="hero card-box"><h1>Book a doctor’s appointment</h1><p class="muted">Choose a speciality or search for your doctor.</p>
        <div class="search-row"><div id="dept-dd"></div>
          <div class="ac"><input type="search" id="doctor-search" placeholder="Search doctor by name or speciality" aria-label="Search doctors" autocomplete="off">
            <div class="ac-list" id="ac-list" hidden></div></div>
          <button type="button" class="btn btn-primary" id="find-btn">Find doctors</button></div></section>
      <section><h2>Our specialities</h2><div class="dept-grid">${DEPTS.map((d) => `<a class="dept-card" href="/booking/doctors?dept=${encodeURIComponent(d)}">${esc(d)}</a>`).join('')}</div></section>
      <section class="card-box"><h3>Already booked?</h3><p>View, reschedule or cancel with your booking reference. <a href="/booking/manage">Manage booking</a></p></section>`);
    let dept = '';
    Kit.dropdown(document.getElementById('dept-dd'), {
      label: 'Speciality', name: 'dept', items: [{ value: '', label: 'All' }].concat(DEPTS.map((d) => ({ value: d, label: d }))), value: '',
      onChange: (v) => { dept = v; },
    });
    const input = document.getElementById('doctor-search');
    const list = document.getElementById('ac-list');
    input.addEventListener('input', Kit.debounce(() => {
      const q = input.value.trim().toLowerCase();
      if (!q) { list.hidden = true; return; }
      const hits = DOCTORS.filter((d) => (!dept || d.dept === dept) && (d.name.toLowerCase().includes(q) || d.dept.toLowerCase().includes(q)));
      list.innerHTML = hits.length ? hits.map((d) => `<button type="button" class="sugg" data-doc="${d.slug}">${esc(d.name)} · <span class="muted">${esc(d.dept)}</span></button>`).join('')
        : '<div class="muted ac-empty">No doctors found</div>';
      list.hidden = false;
    }, 150));
    list.addEventListener('click', (e) => {
      const b = e.target.closest('[data-doc]');
      if (b) r.go('/booking/book?doctor=' + b.dataset.doc);
    });
    document.getElementById('find-btn').addEventListener('click', () => r.go('/booking/doctors' + (dept ? '?dept=' + encodeURIComponent(dept) : '')));
  }

  function doctors(params, query) {
    const dept = DEPTS.includes(query.get('dept')) ? query.get('dept') : '';
    const list = DOCTORS.filter((d) => !dept || d.dept === dept);
    shell(`
      <h1>Find a doctor</h1>
      <div class="chips">${['', ...DEPTS].map((d) => `<button type="button" class="chip" data-dept="${esc(d)}" aria-pressed="${d === dept}">${d || 'All'}</button>`).join('')}</div>
      <div class="doc-list">${list.map((d) => `<div class="doc-card card-box"><div class="doc-avatar" aria-hidden="true">${esc(d.name.split(' ')[1][0])}</div>
          <div class="doc-info"><a class="doc-name" href="/booking/doctors/${d.slug}">${esc(d.name)}</a><div class="muted">${esc(d.dept)} · ${d.exp} years</div>
          <div class="small">Fee ${Kit.inr(d.fee)} · ${d.days.map((x) => DAYS[x].slice(0, 3)).join(', ')}</div></div>
          <button type="button" class="btn btn-primary" data-book="${d.slug}">Book appointment</button></div>`).join('')}</div>`, 'Find a doctor');
    document.querySelector('.chips').addEventListener('click', (e) => {
      const c = e.target.closest('[data-dept]');
      if (c) r.go('/booking/doctors' + (c.dataset.dept ? '?dept=' + encodeURIComponent(c.dataset.dept) : ''));
    });
    document.querySelector('.doc-list').addEventListener('click', (e) => {
      const b = e.target.closest('[data-book]');
      if (b) r.go('/booking/book?doctor=' + b.dataset.book);
    });
  }

  function doctorProfile(params) {
    const d = DOC[params.slug];
    if (!d) return notFound();
    shell(`
      <a href="/booking/doctors" class="back">← All doctors</a>
      <div class="card-box profile"><div class="doc-avatar big" aria-hidden="true">${esc(d.name.split(' ')[1][0])}</div>
        <div><h1>${esc(d.name)}</h1><div class="muted">${esc(d.dept)} · ${d.exp} years of experience</div>
        <dl class="kv"><dt>Consultation fee</dt><dd>${Kit.inr(d.fee)}</dd><dt>Available</dt><dd>${d.days.map((x) => DAYS[x]).join(', ')}</dd>
          <dt>Timings</dt><dd>9:00 AM – 12:30 PM, 2:00 PM – 5:00 PM</dd><dt>Languages</dt><dd>${esc(d.langs)}</dd></dl>
        <button type="button" class="btn btn-primary" id="book-this">Book appointment</button></div></div>`, d.name);
    document.getElementById('book-this').addEventListener('click', () => r.go('/booking/book?doctor=' + d.slug));
  }

  function book(params, query) {
    const d = DOC[query.get('doctor')];
    if (!d) {
      shell('<h1>Book an appointment</h1><p>Choose a doctor first.</p><a class="btn btn-primary" href="/booking/doctors">Find a doctor</a>', 'Book');
      return;
    }
    let date = null, time = null;
    shell(`
      <h1>Book an appointment</h1>
      <div class="card-box doc-summary"><div class="doc-avatar" aria-hidden="true">${esc(d.name.split(' ')[1][0])}</div><div><b>${esc(d.name)}</b><div class="muted">${esc(d.dept)} · Fee ${Kit.inr(d.fee)}</div></div>
        <span class="spacer"></span><a href="/booking/doctors">Change doctor</a></div>
      <div class="card-box"><h3>1. Pick a date</h3><div id="dp"></div></div>
      <div class="card-box"><h3>2. Pick a time</h3><div id="slots"></div></div>
      <form class="card-box" id="patient-form" novalidate><h3>3. Patient details</h3>
        <div class="grid2"><div class="field"><label for="p-name">Patient name</label><input type="text" id="p-name"></div>
        <div class="field"><label for="p-phone">Mobile number</label><input type="tel" id="p-phone" placeholder="10-digit mobile"></div></div>
        <div class="field"><label for="p-reason">Reason for visit (optional)</label><textarea id="p-reason"></textarea></div>
        <label class="check"><input type="checkbox" id="p-first"> This is my first visit to CareClinic</label>
        <div class="form-error" id="book-error" hidden></div>
        <button type="submit" class="btn btn-primary" id="confirm-booking">Confirm booking</button></form>`, 'Book ' + d.name);
    const slots = document.getElementById('slots');
    slotPicker(slots, d.slug, null, null, null, () => {});
    datePicker(document.getElementById('dp'), { doctor: d.slug, value: null, onPick: (v) => { date = v; time = null; slotPicker(slots, d.slug, date, null, null, (t) => { time = t; }); } });
    document.getElementById('patient-form').addEventListener('submit', (e) => {
      e.preventDefault();
      const name = document.getElementById('p-name').value.trim();
      const phone = document.getElementById('p-phone').value.replace(/\s+/g, '');
      const errs = [];
      if (!date) errs.push('Pick a date.');
      if (!time) errs.push('Pick a time slot.');
      if (!name) errs.push('Enter the patient’s name.');
      if (!/^[6-9]\d{9}$/.test(phone)) errs.push('Enter a valid 10-digit mobile number.');
      if (date && time && isBooked(d.slug, date, time)) errs.push('That time was just booked by someone else. Pick another time.');
      const box = document.getElementById('book-error');
      if (errs.length) { box.innerHTML = errs.map(esc).join('<br>'); box.hidden = false; return; }
      const all = bookings();
      const ref = 'BK-' + (3001 + all.filter((b) => b.ref >= 'BK-3').length);
      all.push({ ref, doctor: d.slug, date, time, patient: name, phone, reason: document.getElementById('p-reason').value.trim(),
        firstVisit: document.getElementById('p-first').checked, status: 'Confirmed' });
      setBookings(all);
      const v = store.get('care_verified', []);
      store.set('care_verified', v.concat([ref]));
      r.go('/booking/confirmation/' + ref, { replace: true });
    });
  }

  function confirmation(params) {
    const b = bookings().find((x) => x.ref === params.ref);
    if (!b) return notFound();
    const d = DOC[b.doctor];
    shell(`<div class="card-box done"><h1>Appointment confirmed</h1>
      <p>Booking reference <b>${esc(b.ref)}</b></p>
      <dl class="kv"><dt>Doctor</dt><dd>${esc(d.name)} (${esc(d.dept)})</dd><dt>Date</dt><dd>${DAYS[fromIso(b.date).getDay()]}, ${longDate(fromIso(b.date))}</dd>
        <dt>Time</dt><dd>${label12(b.time)}</dd><dt>Patient</dt><dd>${esc(b.patient)} · ${esc(b.phone)}</dd></dl>
      <p class="muted">Please arrive 10 minutes early. You can reschedule or cancel from Manage booking.</p>
      <a class="btn" href="/booking/">Back to home</a></div>`, 'Confirmed');
  }

  function manage() {
    shell(`<h1>Manage your booking</h1>
      <form class="card-box narrow" id="find-form" novalidate>
        <div class="field"><label for="m-ref">Booking reference</label><input type="text" id="m-ref" placeholder="e.g. BK-1234"></div>
        <div class="field"><label for="m-phone">Mobile number used for booking</label><input type="tel" id="m-phone"></div>
        <div class="form-error" id="find-error" hidden></div>
        <button type="submit" class="btn btn-primary">Find booking</button></form>`, 'Manage booking');
    document.getElementById('find-form').addEventListener('submit', (e) => {
      e.preventDefault();
      const ref = document.getElementById('m-ref').value.trim().toUpperCase();
      const phone = document.getElementById('m-phone').value.replace(/\s+/g, '');
      const b = bookings().find((x) => x.ref === ref && x.phone === phone);
      const box = document.getElementById('find-error');
      if (!b) { box.textContent = 'We couldn’t find a booking with those details.'; box.hidden = false; return; }
      store.set('care_verified', store.get('care_verified', []).concat([ref]));
      r.go('/booking/manage/' + ref);
    });
  }

  function manageOne(params) {
    const b = bookings().find((x) => x.ref === params.ref);
    if (!b || !store.get('care_verified', []).includes(params.ref)) { r.go('/booking/manage', { replace: true }); return; }
    const d = DOC[b.doctor];
    const cancelled = b.status === 'Cancelled';
    shell(`<a href="/booking/manage" class="back">← Find another booking</a>
      <div class="card-box"><div class="row"><h1>Booking ${esc(b.ref)}</h1><span class="badge ${cancelled ? 'badge-red' : 'badge-green'}">${esc(b.status)}</span></div>
        <dl class="kv"><dt>Doctor</dt><dd>${esc(d.name)} (${esc(d.dept)})</dd><dt>Date</dt><dd id="cur-date">${DAYS[fromIso(b.date).getDay()]}, ${longDate(fromIso(b.date))}</dd>
          <dt>Time</dt><dd id="cur-time">${label12(b.time)}</dd><dt>Patient</dt><dd>${esc(b.patient)}</dd></dl>
        ${cancelled ? `<p class="muted">This appointment has been cancelled${b.cancelReason ? ' (' + esc(b.cancelReason) + ')' : ''}.</p>`
          : '<div class="row"><button type="button" class="btn" id="reschedule-btn">Reschedule</button><button type="button" class="btn btn-danger" id="cancel-btn">Cancel appointment</button></div>'}
      </div><div id="resched"></div>`, 'Booking ' + b.ref);
    if (cancelled) return;
    document.getElementById('cancel-btn').addEventListener('click', () => {
      const reasons = ['Feeling better', 'Schedule conflict', 'Booked by mistake', 'Other'];
      const m = modal({
        title: 'Cancel this appointment?', role: 'alertdialog',
        body: `<p>${esc(d.name)} · ${longDate(fromIso(b.date))} at ${label12(b.time)}</p><fieldset class="reasons"><legend>Why are you cancelling?</legend>
          ${reasons.map((x, i) => `<label for="cr-${i}"><input type="radio" name="cancel-reason" id="cr-${i}" value="${x}"> ${x}</label>`).join('')}</fieldset>
          <div class="error-text" id="cr-err"></div>`,
        footer: '<button type="button" class="btn" data-m="keep">Keep appointment</button><button type="button" class="btn btn-danger" data-m="ok">Cancel appointment</button>',
      });
      m.el.querySelector('[data-m=keep]').addEventListener('click', () => m.close('keep'));
      m.el.querySelector('[data-m=ok]').addEventListener('click', () => {
        const pick = m.el.querySelector('input[name=cancel-reason]:checked');
        if (!pick) { m.el.querySelector('#cr-err').textContent = 'Choose a reason.'; return; }
        const all = bookings();
        const x = all.find((y) => y.ref === b.ref);
        x.status = 'Cancelled';
        x.cancelReason = pick.value;
        setBookings(all);
        m.close('ok');
        toast('Appointment ' + b.ref + ' cancelled');
        manageOne(params);
      });
    });
    document.getElementById('reschedule-btn').addEventListener('click', () => {
      const host = document.getElementById('resched');
      let date = null, time = null;
      host.innerHTML = `<div class="card-box"><h3>Choose a new date and time</h3><div id="dp2"></div><div id="slots2"></div>
        <div class="form-error" id="rs-error" hidden></div>
        <div class="row"><button type="button" class="btn btn-primary" id="rs-confirm">Confirm new time</button><button type="button" class="btn" id="rs-cancel">Never mind</button></div></div>`;
      const slots = document.getElementById('slots2');
      slotPicker(slots, d.slug, null, null, b.ref, () => {});
      datePicker(document.getElementById('dp2'), { doctor: d.slug, value: null, onPick: (v) => { date = v; time = null; slotPicker(slots, d.slug, date, null, b.ref, (t) => { time = t; }); } });
      document.getElementById('rs-cancel').addEventListener('click', () => { host.innerHTML = ''; });
      document.getElementById('rs-confirm').addEventListener('click', () => {
        const box = document.getElementById('rs-error');
        if (!date || !time) { box.textContent = 'Pick a new date and a time slot.'; box.hidden = false; return; }
        const all = bookings();
        const x = all.find((y) => y.ref === b.ref);
        x.date = date; x.time = time; x.rescheduled = true;
        setBookings(all);
        toast('Rescheduled to ' + longDate(fromIso(date)) + ', ' + label12(time), { kind: 'success' });
        manageOne(params);
      });
    });
  }

  function contact() {
    shell('<h1>Contact us</h1><div class="card-box"><p>CareClinic, 14 Hazratganj, Lucknow 226001</p><p>Helpline: 1800-000-123 (8 AM – 8 PM)</p></div>', 'Contact');
  }
  function notFound() { shell('<div class="empty"><h1>Page not found</h1><a href="/booking/">Go home</a></div>', 'Not found'); }

  const r = Kit.router('/booking', [
    ['/', home], ['/doctors', doctors], ['/doctors/:slug', doctorProfile], ['/book', book],
    ['/confirmation/:ref', confirmation], ['/manage', manage], ['/manage/:ref', manageOne], ['/contact', contact],
  ], notFound);
  r.resolve();
})();
