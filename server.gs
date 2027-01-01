// Apps Script у приватній таблиці. Аркуш "Водії": Логін | Пароль | Нік | Посада
// Аркуш "Рейси" створюється сам.
// true: нового водія має підтвердити адмін (замініть у таблиці «Очікує» на «Водій»)
const APPROVAL = true;
const PENDING = 'Очікує';
const ADMIN = 'Адмін';
const SS = () => SpreadsheetApp.getActiveSpreadsheet();
const reply = o => ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
const b64 = bytes => Utilities.base64EncodeWebSafe(bytes);
const hash = s => 'h:' + b64(Utilities.computeHmacSha256Signature(s, secret()));
const safe = v => String(v == null ? '' : v).slice(0, 200).replace(/^[=+\-@]/, "'$&");

function secret() {
  const p = PropertiesService.getScriptProperties();
  if (!p.getProperty('S')) p.setProperty('S', Utilities.getUuid() + Utilities.getUuid());
  return p.getProperty('S');
}

function doPost(e) {
  const d = JSON.parse(e.postData.contents);
  const lock = LockService.getScriptLock();
  lock.waitLock(15000);
  try {
    const sheet = SS().getSheetByName('Водії');
    const users = sheet.getDataRange().getValues().slice(1);
    const token = u => u[0] + '.' + hash(u[0] + '|' + u[1]);

    if (d.action === 'register') {
      const login = String(d.login || ''), nick = String(d.nick || '').trim(), pass = String(d.password || '');
      const fail = error => reply({ ok: false, error: error });
      if (!/^[A-Za-z][A-Za-z0-9_.-]{2,23}$/.test(login)) return fail('Логін: 3-24 латинські символи, перший літера');
      if (nick.length < 2 || nick.length > 30) return fail('Вкажіть нік від 2 до 30 символів');
      if (pass.length < 6) return fail('Пароль закороткий');
      if (users.some(u => String(u[0]).toLowerCase() === login.toLowerCase())) return fail('Такий логін уже зайнятий');
      if (users.filter(u => u[3] === PENDING).length >= 30) return fail('Забагато нових заявок, напишіть адміністрації');
      sheet.appendRow([login, hash(pass), safe(nick), APPROVAL ? PENDING : 'Водій']);
      return reply({ ok: true, message: APPROVAL ? 'Готово! Увійти можна після підтвердження адміністрацією.' : 'Готово! Тепер увійдіть.' });
    }

    if (d.action === 'login') {
      const cache = CacheService.getScriptCache();
      const tries = Number(cache.get(d.login) || 0);
      if (tries >= 5) return reply({ ok: false, error: 'Забагато спроб, зачекайте 10 хвилин' });
      const i = users.findIndex(u => String(u[0]) === d.login);
      const u = users[i];
      const stored = u ? String(u[1]) : '';
      const good = stored && (stored.startsWith('h:') ? stored === hash(d.password) : stored === d.password);
      if (!good) {
        cache.put(d.login, String(tries + 1), 600);
        return reply({ ok: false, error: 'Неправильний логін або пароль' });
      }
      if (u[3] === PENDING && users.some(x => x[3] === ADMIN)) return reply({ ok: false, error: 'Акаунт ще не підтверджений адміністрацією' });
      if (!stored.startsWith('h:')) {
        u[1] = hash(d.password);
        sheet.getRange(i + 2, 2).setValue(u[1]);
      }
      return reply({ ok: true, token: token(u), nick: u[2] || u[0] });
    }

    const me = users.find(u => (u[3] !== PENDING || !users.some(x => x[3] === ADMIN)) && token(u) === d.token);
    if (!me) return reply({ ok: false, error: 'Увійдіть знову' });
    if (d.action === 'admin_list' || d.action === 'admin_set') {
      // поки адміна немає, ним стає перший, хто увійшов у програму
      if (!users.some(u => u[3] === ADMIN)) {
        me[3] = ADMIN;
        sheet.getRange(users.indexOf(me) + 2, 4).setValue(ADMIN);
      }
      if (me[3] !== ADMIN) return reply({ ok: false, error: 'Лише для адміністратора' });
      if (d.action === 'admin_set') {
        const i = users.findIndex(u => String(u[0]) === d.login);
        if (i < 0 || users[i] === me) return reply({ ok: false, error: 'Цей акаунт змінити не можна' });
        if (d.op === 'delete') sheet.deleteRow(i + 2);
        else if (d.op === 'nick') {
          const nick = String(d.nick || '').trim();
          if (nick.length < 2 || nick.length > 30) return reply({ ok: false, error: 'Нік від 2 до 30 символів' });
          sheet.getRange(i + 2, 3).setValue(safe(nick));
        }
        else sheet.getRange(i + 2, 4).setValue(d.op === 'admin' ? ADMIN : 'Водій');
        return reply({ ok: true });
      }
      return reply({ ok: true, users: users.filter(u => u[0]).map(u => [String(u[0]), u[2], u[3]]) });
    }

    const props = PropertiesService.getScriptProperties();
    if (d.action === 'set_webhook') {
      if (me[3] !== ADMIN) return reply({ ok: false, error: 'Лише для адміністратора' });
      const url = String(d.url || '');
      if (url && !url.startsWith('https://discord.com/api/webhooks/')) return reply({ ok: false, error: 'Це не вебхук Discord' });
      props.setProperty('WEBHOOK', url);
      return reply({ ok: true });
    }

    // Гараж компанії: код вантажівки з тюнінгом
    if (['share', 'take', 'claim', 'codes'].indexOf(d.action) >= 0) {
      if (d.action === 'share' && me[3] !== ADMIN) return reply({ ok: false, error: 'Лише для адміністратора' });
      let garage = SS().getSheetByName('Гараж');
      if (!garage) {
        garage = SS().insertSheet('Гараж');
        garage.appendRow(['Код', 'Дата', 'Нік', 'Гра', 'Техніка', 'Дані']);
      }
      if (!garage.getRange(1, 7).getValue()) garage.getRange(1, 7).setValue('Використали');
      const codes = garage.getDataRange().getValues().slice(1);
      const used = r => String(r[6] || '').split(',').filter(String);
      if (d.action === 'codes') {
        const clean = s => String(s || '').replace('★ ', '').replace(/^\d+\. /, '');
        return reply({ ok: true, codes: codes.map(r => {
          const t = String(r[4]).split(' + ');
          return [r[0], Utilities.formatDate(new Date(r[1]), 'Europe/Kyiv', 'dd.MM.yyyy'), r[3],
            clean(t[0]), clean(t[1]) || '—', r[2], me[3] === ADMIN ? used(r).join(', ') : (used(r).indexOf(String(me[0])) >= 0 ? 'Вами ✅' : '')];
        }).reverse() });
      }
      if (d.action === 'take' || d.action === 'claim') {
        if (d.v !== 2) return reply({ ok: false, error: 'Оновіть трекер' });
        const i = codes.findIndex(r => r[0] === String(d.code).trim().toUpperCase());
        if (i < 0) return reply({ ok: false, error: 'Такого коду немає' });
        const list = used(codes[i]), login = String(me[0]);
        if (list.indexOf(login) >= 0) return reply({ ok: false, error: 'Ви вже використали цей код' });
        if (d.action === 'take') return reply({ ok: true, data: codes[i][5] });
        garage.getRange(i + 2, 7).setValue(list.concat(login).join(','));
        return reply({ ok: true });
      }
      const data = String(d.data || '');
      if (data.length > 49000 || !/^eN[A-Za-z0-9+\/=]+$/.test(data)) return reply({ ok: false, error: 'Неправильні дані' });
      const abc = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
      let code;
      do {
        code = 'HT-' + Array.from({ length: 6 }, () => abc[Math.floor(Math.random() * abc.length)]).join('');
      } while (codes.some(r => r[0] === code));
      garage.appendRow([code, new Date(), safe(me[2] || me[0]), safe(d.game), safe(d.title), data]);
      return reply({ ok: true, code: code });
    }

    let trips = SS().getSheetByName('Рейси');
    if (!trips) {
      trips = SS().insertSheet('Рейси');
      trips.appendRow(['ID', 'Дата', 'Логін', 'Гра', 'Звідки', 'Куди', 'Вантаж', 'Км', 'Дохід', 'Пошкодження', 'Статус', 'Режим']);
    }
    const rows = trips.getDataRange().getValues().slice(1);

    if (d.action === 'trip') {
      const t = d.trip, id = me[0] + ':' + t.id;
      if (!rows.some(r => r[0] === id)) {
        trips.appendRow([id, new Date(), me[0], t.game, t.source, t.destination, t.cargo,
          Number(t.km) || 0, Number(t.revenue) || 0, Number(t.damage) || 0, t.status, t.mode].map((v, i) => i === 1 || (i > 6 && i < 10) ? v : safe(v)));
      }
      return reply({ ok: true });
    }

    if (d.action === 'team') {
      const admin = me[3] === ADMIN;
      const km = u => rows.filter(r => r[2] === u[0] && r[10] === 'Доставлено').reduce((s, r) => s + Number(r[7]), 0);
      const team = users.filter(u => u[0] && u[3] !== PENDING).sort((a, b) => km(b) - km(a)).map(u => ({
        id: hash(String(u[0])), nick: u[2] || u[0], role: u[3], self: u === me, login: admin ? u[0] : ''
      }));
      return reply({ ok: true, admin: admin, team: team, pending: admin ? users.filter(u => u[3] === PENDING).map(u => ({ login: u[0], nick: u[2] })) : [] });
    }
    if (d.action === 'logbook') {
      const u = users.find(x => hash(String(x[0])) === d.id);
      const log = u ? rows.filter(r => r[2] === u[0]).slice(-50).reverse().map(r =>
        [Utilities.formatDate(new Date(r[1]), 'Europe/Kyiv', 'dd.MM.yyyy'), r[3], r[4], r[5], r[6], r[7], r[10]]) : [];
      return reply({ ok: true, log: log });
    }

    const list = users.filter(u => u[0] && u[3] !== PENDING).map(u => {
      const mine = rows.filter(r => r[2] === u[0] && r[10] === 'Доставлено');
      const count = m => mine.filter(r => r[11] === m).length;
      return [u[2] || u[0], u[3], mine.length, mine.reduce((s, r) => s + Number(r[7]), 0),
        count('Реальна'), count('Гонка'), count('WoT')];
    }).sort((a, b) => b[3] - a[3]);
    return reply({ ok: true, drivers: list, webhook: props.getProperty('WEBHOOK') || '' });
  } finally {
    lock.releaseLock();
  }
}

// Публічна статистика для сайту: без логінів і паролів
function doGet() {
  const users = SS().getSheetByName('Водії').getDataRange().getValues().slice(1);
  const sheet = SS().getSheetByName('Рейси');
  const all = sheet ? sheet.getDataRange().getValues().slice(1) : [];
  const names = {};
  users.filter(u => u[0] && u[3] !== PENDING).forEach(u => names[u[0]] = u[2] || 'Водій');
  const done = all.filter(r => r[10] === 'Доставлено');
  const sum = (rows, i) => Math.round(rows.reduce((s, r) => s + (Number(r[i]) || 0), 0));
  const stats = rows => ({
    trips: rows.length, km: sum(rows, 7),
    eur: sum(rows.filter(r => r[3] === 'ETS2'), 8), usd: sum(rows.filter(r => r[3] === 'ATS'), 8),
    real: rows.filter(r => r[11] === 'Реальна').length,
    race: rows.filter(r => r[11] === 'Гонка').length,
    wot: rows.filter(r => r[11] === 'WoT').length
  });
  const drivers = Object.keys(names)
    .map(login => Object.assign({ nick: names[login] }, stats(done.filter(r => r[2] === login))))
    .sort((a, b) => b.km - a.km);
  const last = all.slice(-20).reverse().map(r => ({
    date: Utilities.formatDate(new Date(r[1]), 'Europe/Kyiv', 'dd.MM.yyyy HH:mm'),
    nick: names[r[2]] || 'Водій', game: r[3], from: r[4], to: r[5], cargo: r[6],
    km: r[7], mode: r[11], status: r[10]
  }));
  return reply({ ok: true, total: stats(done), drivers: drivers, last: last });
}
