import assert from 'node:assert/strict';
import { test } from 'node:test';
import { parseCustomers } from '../src/csv-import.ts';

test('Azerbaijani CSV templates import using the existing customer types', () => {
  assert.deepEqual(parseCustomers('Ad,Növ,E-poçt,Telefon\nAylin,Şəxs,aylin@example.test,123\n'), [
    { name: 'Aylin', party_kind: 'person', email: 'aylin@example.test', phone: '123' },
  ]);
  assert.equal(parseCustomers('Ad,Növ\nKitab mağazası,TƏŞKİLAT\n')[0].party_kind, 'organization');
  assert.throws(() => parseCustomers('Ad,name\nAylin,Aylin\n'), /unique columns/);
});

test('CSV handles BOM, quotes, escaped quotes, CRLF and embedded newlines', () => {
  const rows = parseCustomers(
    '\uFEFFname,type,email,phone\r\n"Acme, ""North""",organization,a@example.test,123\r\n"Two\nLines",person,,\r\n',
  );
  assert.equal(rows[0].name, 'Acme, "North"');
  assert.equal(rows[1].name, 'Two\nLines');
  assert.equal(rows[1].party_kind, 'person');
});
test('CSV rejects malformed, duplicate, oversized and invalid rows before import', () => {
  for (const input of [
    'name\n"unclosed',
    'name,extra\nA,B',
    'name\nSame\nsame',
    'name,email\nA,invalid',
    'name,type\nA,unknown',
    'name\n' + 'A'.repeat(301),
    'name\n' + Array.from({ length: 201 }, (_, i) => `Row ${i}`).join('\n'),
  ])
    assert.throws(() => parseCustomers(input));
});
