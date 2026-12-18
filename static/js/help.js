'use strict';
/* Help: one line under each page title, a welcome box on first visit, and the "How to use" guide. */
(() => {
  const esc = K.esc;

  /* What each page is for, in one plain sentence. */
  const INTRO = {
    overview: 'Your whole business on one screen, updated live. Red and orange mean something needs action.',
    inventory: 'Every item you keep in stock. See how many are left, and record items coming in (+ In) or going out (− Out).',
    item: 'How many are left, every change so far, and what is likely to happen in the next 12 hours.',
    customers: 'Your customers and people who may buy. Add a note after every call or visit, and set when to call back.',
    customer: 'Every call and visit with this customer, and when to contact them next.',
    employees: 'Who came to work today. Staff check in and out here, and managers can fix a wrong time.',
    supply: 'Orders you placed with suppliers, and orders customers placed with you. Follow each one until it arrives.',
    reports: 'Totals and charts made automatically from your records. Pick the dates, then print or download.',
    settings: 'Your account, opening the app on a phone, users and what each role can do.',
  };
  K.pageIntro = (p) => {
    if (p[0] === 'overview' && K.welcomeOpen()) return '';
    if (p[0] === 'supply' && p[1]) return 'Where this order is now, and every update so far.';
    return INTRO[p[0]] || '';
  };

  /* Welcome box, shown on the Overview until "Got it" is pressed. */
  K.welcomeOpen = () => !localStorage.getItem('k_welcome_done');
  K.welcome = () => (K.welcomeOpen() ? `<section class="card welcome" aria-label="Welcome">
      <div><h2>Welcome. This is your control room.</h2>
        <p>It shows stock, staff, orders and customers of ${esc(K.state.data.business.name)} on one screen. Every change appears here within a second. All data is sample data.</p>
        <ol><li><strong>Red or orange</strong> means something needs action. Start with <strong>Needs attention</strong>.</li>
          <li><strong>Click</strong> any box or row to see its details.</li>
          <li><strong>Drag the time bar</strong> to look back or ahead. Press <strong>Now</strong> to come back.</li></ol></div>
      <div class="btn-row"><button class="btn primary" data-act="help">How to use</button><button class="btn" data-act="hideWelcome">Got it</button></div>
    </section>` : '');
  K.actions.hideWelcome = () => { localStorage.setItem('k_welcome_done', '1'); K.render(); };

  /* The guide. */
  K.actions.help = () => {
    const u = K.state.user, d = K.state.data;
    const sh = d.shifts || {};
    const hr = (h) => K.time(new Date(new Date().setHours(h, 0, 0, 0)));
    const shiftText = ['A', 'B'].filter((s) => sh[s]).map((s) => `Shift ${s}: ${hr(sh[s][0])} to ${hr(sh[s][1])}`).join('. ');
    const pages = [
      ['Overview', 'The control room. Start here. Shows problems to fix, what is coming up, and stock levels.', null],
      ['Inventory', 'Items in stock. Press + In when items arrive and − Out when they leave.', 'inventory'],
      ['Customers', 'Notes from calls and visits, and who to call back.', 'customers'],
      ['Employees', 'Check-in and check-out, today\'s attendance, and the end-of-shift count.', 'employees'],
      ['Supply Chain', 'Orders from suppliers and orders for customers, from Placed to Delivered.', 'supply_chain'],
      ['Reports', 'Totals and charts made automatically. Print or download.', 'mgr'],
      ['Settings', 'Users and roles, phone link, demo controls.', null],
      ['Quick update (phone)', 'A simple phone screen for staff: pick an item, record in or out, done.', null],
    ].filter(([, , m]) => !m || (m === 'mgr' ? K.isMgr() : K.mod(m)));
    const words = [
      ['Order more at', 'When stock falls to this number, it is time to buy more. Also called the reorder level.'],
      ['Running low', 'Stock is at or below the "order more at" number.'],
      ['Problem (alert)', 'Something that needs a person to act. It is raised once and closes by itself when fixed.'],
      ['Urgent / Soon / Info', 'How quickly to act: now, today, or just for information.'],
      ["I'll handle it", 'Tells everyone that you are taking care of this problem.'],
      ['Time bar', 'Drag left to see how things were earlier. Drag right to see what is likely in the next 12 hours.'],
      ['Estimate', 'A best guess from the last 14 days, booked orders and expected deliveries. Shown as a range, not a promise.'],
      ['PO · supplier order', 'An order we placed to buy from a supplier. Stock is added when it is marked Delivered.'],
      ['SO · customer order', 'An order a customer placed with us. Stock is taken out when it is Dispatched.'],
      ['Order stages', 'Placed, Processing, Dispatched, In Transit, Delivered.'],
      ['Supplier link', 'A private page the supplier opens on their phone to update their order. No login needed.'],
      ['Follow-up', 'A date and time to call or visit a customer again.'],
      ['Lead, Enquiry, Won, Lost', 'How close a customer is to buying: may be interested, asked for a price, bought, did not buy.'],
      ['Shift A / B', shiftText || 'Morning and evening shifts.'],
      ['End-of-shift count', 'Before a shift ends, staff count 3 items the app picks. This catches entries that were missed.'],
      ['Sample data', 'A made-up business for the demo. No name or number here is real.'],
    ];
    const tryThis = [
      'On the Overview, click the first item under <strong>Needs attention</strong> to see what is wrong and what to do.',
      'Open <strong>Inventory</strong>, press <strong>− Out</strong> on any item, enter a number and Save. The Overview changes by itself.',
      'On the Overview, press <strong>3 h ago</strong> on the time bar, then <strong>Now</strong> to come back.',
    ];
    K.modal('How to use Kaalam', `<div class="help">
      <p>Kaalam shows a small business's stock, customers, staff and orders in one place. When anyone records something, every open screen updates within a second.</p>
      <p class="small muted mt-s">You are signed in as ${esc(u.display_name)}. Some pages are only for managers.</p>
      <h3>Try this first</h3><ol>${tryThis.map((t) => `<li>${t}</li>`).join('')}</ol>
      <h3>The pages</h3><dl>${pages.map(([a, b]) => `<dt>${esc(a)}</dt><dd>${esc(b)}</dd>`).join('')}</dl>
      <h3>Colours</h3><dl>
        <dt>${K.chip('Urgent', 'bad')}</dt><dd>Act now.</dd>
        <dt>${K.chip('Soon', 'warn')}</dt><dd>Act today.</dd>
        <dt>${K.chip('OK', 'ok')}</dt><dd>Fine, nothing to do.</dd>
        <dt>${K.chip('Expected', 'info')}</dt><dd>Information, or something likely to happen.</dd></dl>
      <h3>Words you will see</h3><dl>${words.map(([a, b]) => `<dt>${esc(a)}</dt><dd>${esc(b)}</dd>`).join('')}</dl>
      <div class="form-actions"><button class="btn primary" data-act="closeModal">Close</button></div></div>`, { wide: true });
  };
})();
