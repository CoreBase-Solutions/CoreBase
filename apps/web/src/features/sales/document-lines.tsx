import { Localized, useLanguage } from '../../language';
import { TableScroll } from '../../table-scroll';
import { decimal, displayDecimal, lineTotal, total } from './money';
import type { SalesLine } from './money';

export function DocumentLines({ lines, currency }: { lines: SalesLine[]; currency: string }) {
  const { t, language } = useLanguage();
  return (
    <>
      <TableScroll label="Item details" className="sales-table-scroll document-table-scroll">
        <table className="sales-document-lines">
          <thead>
            <tr>
              <th>{t('Item')}</th>
              <th>
                <Localized text={'Unit'} />
              </th>
              <th>
                <Localized text={'Quantity'} />
              </th>
              <th>
                <Localized text={'Unit price'} />
              </th>
              <th>{t('Line total')}</th>
            </tr>
          </thead>
          <tbody>
            {lines.map((line, i) => (
              <tr key={i}>
                <td>{line.product_code}</td>
                <td>{line.unit_of_measure}</td>
                <td>{displayDecimal(line.quantity, 0, language)}</td>
                <td>{displayDecimal(line.unit_price, 2, language)}</td>
                <td>{displayDecimal(decimal(lineTotal(line)), 2, language)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableScroll>
      <p className="sales-total">
        {t('Total:')}{' '}
        <strong>
          {displayDecimal(total(lines), 2, language)} {currency}
        </strong>
      </p>
    </>
  );
}
