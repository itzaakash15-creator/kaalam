'use strict';
/* Assistant panel: speak or type a question or a change. Changes are shown with Confirm / Cancel and
   run through the normal API with your own sign-in, so role limits still apply. */
(() => {
  const esc = K.esc;
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const st = { open: false, msgs: [], busy: false, speak: localStorage.getItem('k_speak') !== '0', rec: null, listening: false, claude: false };
  const SUGGEST = ['What needs attention?', 'How many Ball Bearing 6203 do we have?', 'Take out 5 Ball Bearing 6203', 'Who is not checked in?', 'Any late orders?'];

  const panel = () => {
    let el = document.getElementById('asst');
    if (!el) { el = document.createElement('aside'); el.id = 'asst'; el.className = 'asst'; el.setAttribute('aria-label', 'Assistant'); document.body.appendChild(el); }
    return el;
  };

  const msgHtml = (m, i) => {
    if (m.role === 'user') return `<div class="am user">${esc(m.text)}</div>`;
    const acts = (m.actions || []).map((a, j) => `<div class="aact ${a.state || ''}"><div>${esc(a.label)}${a.warn ? ` <span class="chip warn">${esc(a.warn)}</span>` : ''}</div>
      ${a.state === 'done' ? `<div class="small" style="color:var(--ok)">${esc(a.result || 'Done.')}</div>` : a.state === 'cancel' ? '<div class="small muted">Cancelled</div>'
        : a.state === 'error' ? `<div class="small sev-high">${esc(a.result)}</div>`
          : `<div class="btn-row"><button class="btn sm primary" data-act="asstConfirm" data-m="${i}" data-a="${j}">Confirm</button><button class="btn sm" data-act="asstCancel" data-m="${i}" data-a="${j}">Cancel</button></div>`}</div>`).join('');
    return `<div class="am bot">${esc(m.text)}${acts}${m.engine ? `<div class="tiny muted mt-s">${m.engine === 'claude' ? 'Answered by Claude' : 'Built-in'}</div>` : ''}</div>`;
  };

  const paint = () => {
    const el = panel();
    el.classList.toggle('open', st.open);
    if (!st.open) { el.innerHTML = ''; return; }
    el.innerHTML = `<div class="asst-head"><h2>Assistant</h2><span class="spacer"></span>
        <label class="check small"><input type="checkbox" data-change="asstSpeak" ${st.speak ? 'checked' : ''}> Speak replies</label>
        <button class="icon-btn" data-act="asstToggle" aria-label="Close assistant">&times;</button></div>
      <div class="asst-body" id="asstBody">${st.msgs.length ? st.msgs.map(msgHtml).join('') : `<div class="small muted">Ask about stock, orders, staff or customers, or tell me a change. I always ask before changing anything.</div>
        <div class="asst-sug">${SUGGEST.map((s) => `<button class="btn sm" data-act="asstSay" data-t="${esc(s)}">${esc(s)}</button>`).join('')}</div>`}
        ${st.busy ? '<div class="am bot muted">Thinking...</div>' : ''}</div>
      <form class="asst-foot" data-form="asst">
        <button type="button" class="btn ${st.listening ? 'rec' : ''}" data-act="asstMic" ${SR ? '' : 'disabled title="Voice input needs Chrome or Safari"'} aria-label="Speak">${st.listening ? 'Listening...' : 'Speak'}</button>
        <input id="asstIn" name="t" type="text" autocomplete="off" placeholder="Type or press Speak" aria-label="Message">
        <button class="btn primary" type="submit">Send</button></form>
      <div class="tiny muted asst-note">Prototype. Common commands work offline. ${st.claude ? 'Other questions go to the Claude API.' : 'Any other question can be answered once the Claude API is connected.'}</div>`;
    const b = document.getElementById('asstBody'); b.scrollTop = b.scrollHeight;
  };

  const talk = (text) => {
    if (!st.speak || !window.speechSynthesis) return;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text); u.lang = 'en-IN'; u.rate = 1.02; speechSynthesis.speak(u);
  };

  const send = async (text) => {
    text = (text || '').trim();
    if (!text || st.busy) return;
    const history = st.msgs.map((m) => ({ role: m.role === 'user' ? 'user' : 'assistant', text: m.text }));
    st.msgs.push({ role: 'user', text }); st.busy = true; paint();
    try {
      const r = await K.api('POST', '/api/assistant', { text, history, branch: K.state.branch });
      st.msgs.push({ role: 'bot', text: r.reply, actions: r.actions || [], engine: r.engine });
      talk(r.reply);
      if (r.go) K.go(r.go);
    } catch (e) { st.msgs.push({ role: 'bot', text: e.message }); }
    st.busy = false; paint();
    const inp = document.getElementById('asstIn'); if (inp) inp.focus();
  };

  K.actions.asstToggle = async () => {
    st.open = !st.open; paint();
    if (st.open) {
      document.getElementById('asstIn').focus();
      try { st.claude = (await K.api('GET', '/api/assistant')).claude; paint(); } catch (e) { /* ignore */ }
    } else if (window.speechSynthesis) speechSynthesis.cancel();
  };
  K.actions.asstSay = (el) => send(el.dataset.t);
  K.actions.asstSpeak = (el) => { st.speak = el.checked; localStorage.setItem('k_speak', el.checked ? '1' : '0'); if (!el.checked && window.speechSynthesis) speechSynthesis.cancel(); };
  K.forms.asst = async (fd) => { await send(fd.t); };

  K.actions.asstMic = () => {
    if (!SR) return;
    if (st.listening && st.rec) { st.rec.stop(); return; }
    const rec = new SR(); st.rec = rec;
    rec.lang = 'en-IN'; rec.interimResults = true; rec.maxAlternatives = 1;
    let finalText = '';
    rec.onresult = (e) => {
      let t = ''; for (const r of e.results) { t += r[0].transcript; if (r.isFinal) finalText = t; }
      const inp = document.getElementById('asstIn'); if (inp) inp.value = t;
    };
    rec.onerror = (e) => { st.listening = false; paint(); K.toast(e.error === 'not-allowed' ? 'Allow the microphone to use voice.' : 'Could not hear that. Try again or type.', 'warn'); };
    rec.onend = () => { st.listening = false; const t = finalText || (document.getElementById('asstIn') || {}).value; paint(); if (t) send(t); };
    if (window.speechSynthesis) speechSynthesis.cancel();
    st.listening = true; paint(); rec.start();
  };

  K.actions.asstConfirm = async (el) => {
    const a = st.msgs[Number(el.dataset.m)].actions[Number(el.dataset.a)];
    try {
      const r = await K.api(a.method, a.path, a.body);
      a.state = 'done';
      a.result = a.done && a.done.includes('%s') ? a.done.replace('%s', r && r.quantity != null ? K.qty(r.quantity, r.unit) : 'saved') : (a.done || 'Done.');
      talk('Done. ' + a.result);
      K.refresh();
    } catch (e) { a.state = 'error'; a.result = e.message; talk(e.message); }
    paint();
  };
  K.actions.asstCancel = (el) => { st.msgs[Number(el.dataset.m)].actions[Number(el.dataset.a)].state = 'cancel'; paint(); };
})();
