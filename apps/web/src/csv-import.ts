export type CustomerImportRow = {
  name: string;
  party_kind: 'person' | 'organization';
  email: string;
  phone: string;
};

export class CustomerCsvError extends Error {
  readonly reason: string;
  readonly line: number;
  constructor(reason: string, line: number) {
    super(`Row ${line}: ${reason}`);
    this.reason = reason;
    this.line = line;
  }
}

const headersByName: Readonly<Record<string, string>> = {
  ad: 'name',
  növ: 'type',
  'e-poçt': 'email',
  telefon: 'phone',
};
const typesByName: Readonly<Record<string, string>> = {
  şəxs: 'person',
  təşkilat: 'organization',
};

export function parseCustomers(input: string): CustomerImportRow[] {
  const source = input.replace(/^\uFEFF/, '');
  const table: string[][] = [];
  let row: string[] = [],
    cell = '',
    quoted = false,
    closed = false;
  const finishCell = () => {
    row.push(cell.trim());
    cell = '';
    closed = false;
  };
  const finishRow = () => {
    finishCell();
    if (row.some(Boolean)) table.push(row);
    row = [];
  };
  for (let i = 0; i < source.length; i++) {
    const ch = source[i];
    if (quoted) {
      if (ch === '"') {
        if (source[i + 1] === '"') {
          cell += '"';
          i++;
        } else {
          quoted = false;
          closed = true;
        }
      } else cell += ch;
      continue;
    }
    if (ch === ',') finishCell();
    else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && source[i + 1] === '\n') i++;
      finishRow();
    } else if (ch === '"' && !cell && !closed) quoted = true;
    else if (closed) {
      if (!/\s/.test(ch)) throw new Error('Unexpected text after a quoted CSV field.');
    } else if (ch === '"') throw new Error('Quotes must surround an entire CSV field.');
    else cell += ch;
  }
  if (quoted) throw new Error('A quoted CSV field is not closed.');
  if (cell || row.length || closed) finishRow();
  const headers = table.shift()?.map((value) => {
    const key = value.toLowerCase();
    return Object.hasOwn(headersByName, key) ? headersByName[key] : key;
  });
  if (!headers?.includes('name')) throw new Error('The CSV needs a name column.');
  if (
    new Set(headers).size !== headers.length ||
    headers.some((key) => !['name', 'type', 'email', 'phone'].includes(key))
  )
    throw new Error('Use unique columns named name, type, email and phone.');
  if (!table.length || table.length > 200)
    throw new Error('Include between 1 and 200 customer rows.');
  const seen = new Set<string>();
  return table.map((values, index) => {
    const fail = (message: string): never => {
      throw new CustomerCsvError(message, index + 2);
    };
    if (values.length !== headers.length) fail('The number of fields does not match the header.');
    const fields = Object.fromEntries(headers.map((key, i) => [key, values[i]]));
    const type = fields.type || 'organization';
    const localizedType = type.toLocaleLowerCase('az');
    const kind = Object.hasOwn(typesByName, localizedType) ? typesByName[localizedType] : type;
    if (kind !== 'person' && kind !== 'organization') fail('Type must be person or organization.');
    if (!fields.name || fields.name.length > 300) fail('Name must contain 1–300 characters.');
    const email = fields.email ?? '',
      phone = fields.phone ?? '';
    if (email.length > 320 || (email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)))
      fail('Check the email address.');
    if (phone.length > 320) fail('Phone must contain at most 320 characters.');
    const result: CustomerImportRow = {
      name: fields.name,
      party_kind: kind as CustomerImportRow['party_kind'],
      email,
      phone,
    };
    const signature = JSON.stringify(result).toLowerCase();
    if (seen.has(signature)) fail('This duplicates an earlier row.');
    seen.add(signature);
    return result;
  });
}
