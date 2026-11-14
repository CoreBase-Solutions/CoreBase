import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';
import { total, lineErrors, displayDecimal } from '../../money.ts';

test('purchase amounts use the shared exact-decimal primitive', () => {
  assert.equal(
    total([
      { product_code: 'Service', unit_of_measure: 'each', quantity: '0.1', unit_price: '0.2' },
      {
        product_code: 'Fraction',
        unit_of_measure: 'each',
        quantity: '0.000001',
        unit_price: '0.000001',
      },
    ]),
    '0.020000000001',
  );
  assert.ok(
    lineErrors({
      product_code: 'Service',
      unit_of_measure: 'each',
      quantity: '1',
      unit_price: '1.0000001',
    }).unit_price,
  );
});

test('decimal display removes padding without rounding large or fractional values', () => {
  assert.equal(displayDecimal('99999999999999.123456', 2, 'az'), '99999999999999,123456');
  assert.equal(displayDecimal('1.000000'), '1');
  assert.equal(displayDecimal('0.200000', 2), '0.20');
  assert.equal(displayDecimal('0.000001', 2), '0.000001');
  assert.equal(
    displayDecimal('9999999999999999999800000000.000000000001', 2),
    '9999999999999999999800000000.000000000001',
  );
  assert.equal(displayDecimal('-99999999999999.000001'), '-99999999999999.000001');
});

const server = await createServer({
  root: fileURLToPath(new globalThis.URL('../../../', import.meta.url)),
  server: { middlewareMode: true, hmr: false, ws: false },
  appType: 'custom',
});
after(() => server.close());
const { PurchaseWorkspace } = await server.ssrLoadModule('/src/features/purchase/index.tsx');
const render = (permissions, section = '', inventoryEnabled = false, recordId) =>
  renderToStaticMarkup(
    React.createElement(PurchaseWorkspace, {
      permissions,
      section,
      inventoryEnabled,
      recordId,
      navigate() {},
    }),
  );
const grants = [
  'corebase.purchase.order.read',
  'corebase.purchase.order.manage',
  'corebase.purchase.vendor.read',
  'corebase.tenancy.read',
];
test('purchase creation requires each exact permission and vendor management stays separate', () => {
  for (const missing of grants) {
    const remaining = grants.filter((permission) => permission !== missing);
    assert.ok(!render(remaining).includes('New purchase order</button>'));
    assert.ok(!render(remaining, 'new').includes('Save draft order'));
  }
  assert.ok(render(grants).includes('New purchase order</button>'));
  assert.ok(render(grants, 'new').includes('Save draft order'));
  assert.ok(!render(grants, 'new').includes('New supplier</button>'));
  assert.ok(
    render([...grants, 'corebase.purchase.vendor.manage'], 'new').includes('New supplier</button>'),
  );
  assert.ok(!render(['corebase.purchase.order.*'], 'new').includes('Save draft order'));
});
test('purchase read does not depend on supplier or company lookup permissions', () => {
  const id = '11111111-1111-1111-1111-111111111111';
  assert.ok(render(['corebase.purchase.order.read'], id).includes('Loading order'));
  assert.ok(!render(['corebase.purchase.vendor.read'], id).includes('Loading order'));
});

test('purchase item picker requires active Inventory and the catalog read grant', () => {
  const catalog = [...grants, 'corebase.inventory.catalog.read'];
  assert.ok(!render(grants, 'new', true).includes('Add Inventory item'));
  assert.ok(!render(catalog, 'new').includes('Add Inventory item'));
  assert.ok(render(catalog, 'new', true).includes('Add Inventory item'));
});

test('RFQ readers can open requests independently and creation requires supplier access', () => {
  const read = 'corebase.purchase.rfq.read';
  const manage = 'corebase.purchase.rfq.manage';
  const vendor = 'corebase.purchase.vendor.read';
  assert.ok(render([read]).includes('Loading requests'));
  assert.ok(!render([manage, vendor], 'RFQs').includes('Loading requests'));
  assert.ok(!render([read, manage], 'RFQs', false, 'new').includes('Save request'));
  assert.ok(render([read, manage, vendor], 'RFQs', false, 'new').includes('Save request'));
});
