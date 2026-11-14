import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';
import { decimal, lineErrors, lineTotal, scaled, total } from '../../money.ts';

test('quotation amounts retain sub-cent fractions and large values exactly', () => {
  const line = (quantity, unit_price) => ({
    product_code: 'Service',
    unit_of_measure: 'each',
    quantity,
    unit_price,
  });
  assert.equal(total([line('0.1', '0.2'), line('1', '0.1')]), '0.12');
  assert.equal(decimal(lineTotal(line('0.000001', '0.000001'))), '0.000000000001');
  assert.equal(
    total([line('99999999999999.999999', '99999999999999.999999')]),
    '9999999999999999999800000000.000000000001',
  );
  assert.equal(
    total(Array.from({ length: 200 }, () => line('0.000001', '0.000001'))),
    '0.0000000002',
  );
});
test('quotation validation rejects zero, overflow, rounding and invalid numbers before save', () => {
  for (const value of [
    '0',
    '-1',
    'NaN',
    'Infinity',
    '1.0000001',
    '100000000000000',
    '',
    '0.0000009',
  ])
    assert.throws(() => scaled(value));
  assert.equal(scaled(' 12.345678 '), 12345678n);
  assert.deepEqual(
    Object.keys(
      lineErrors({
        product_code: ' ',
        unit_of_measure: '',
        quantity: '0',
        unit_price: '1.1234567',
      }),
    ),
    ['product_code', 'unit_of_measure', 'quantity', 'unit_price'],
  );
});

const server = await createServer({
  root: fileURLToPath(new globalThis.URL('../../../', import.meta.url)),
  server: { middlewareMode: true, hmr: false, ws: false },
  appType: 'custom',
});
after(() => server.close());
const { SalesWorkspace } = await server.ssrLoadModule('/src/features/sales/index.tsx');
const render = (permissions, section = '', recordId, inventoryEnabled = false) =>
  renderToStaticMarkup(
    React.createElement(SalesWorkspace, {
      permissions,
      section,
      recordId,
      inventoryEnabled,
      navigate() {},
    }),
  );
const read = 'corebase.sales.quote.read',
  manage = 'corebase.sales.quote.manage',
  party = 'corebase.foundation.parties.read';
test('Sales create and deep-link access require each exact permission', () => {
  assert.ok(!render([read]).includes('New quotation</button>'));
  assert.ok(!render([read, manage]).includes('New quotation</button>'));
  assert.ok(render([read, manage, party]).includes('New quotation</button>'));
  assert.ok(!render([read, manage], 'new').includes('<form'));
  const form = render([read, manage, party], 'new');
  assert.ok(form.includes('Save quotation'));
  assert.ok(!form.includes('Add a person or organization'));
  assert.ok(
    render([read, manage, party, 'corebase.foundation.parties.manage'], 'new').includes(
      'Add a person or organization',
    ),
  );
  assert.ok(!render([], '11111111-1111-1111-1111-111111111111').includes('Loading quotation'));
});

test('order details require order read independently of quotation access', () => {
  const id = '11111111-1111-1111-1111-111111111111';
  assert.ok(render([read], 'order', id).includes('Your role does not include access to orders.'));
  assert.ok(render(['corebase.sales.order.read'], 'order', id).includes('Loading order'));
});

test('quotation item picker requires active Inventory and the catalog read grant', () => {
  const grants = [read, manage, party];
  const catalog = [...grants, 'corebase.inventory.catalog.read'];
  assert.ok(!render(grants, 'new', undefined, true).includes('Add Inventory item'));
  assert.ok(!render(catalog, 'new').includes('Add Inventory item'));
  assert.ok(render(catalog, 'new', undefined, true).includes('Add Inventory item'));
});
