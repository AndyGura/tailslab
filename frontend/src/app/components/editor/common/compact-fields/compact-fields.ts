import { BlockData, BlockSchema } from '../../types';

// A field of a block as the compact fields show it: a number, an angle (degrees), an enum, a checkbox, a point (x / y /
// z side by side), checkboxes of the flags of a byte, a group of fields (a compound or the choice of a delegate), or a
// field they cannot show (an array, bytes, a string...), left to the block's own UI
export interface CompactField {
  kind: 'number' | 'angle' | 'enum' | 'checkbox' | 'point' | 'flags' | 'group' | 'other';
  key: string;
  label: string;
  description: string;
  // the path of its value in the data of the resource
  path: string[];
  schema: BlockSchema;
  readonly: boolean;
  // enum names
  options?: string[];
  // an angle's full turn when the data keeps the game's integer (`angle_full_turn`), else radians
  fullTurn?: number;
  // a point's axes, a group's or the flags' fields
  children?: CompactField[];
}

const POINT_AXES = ['x', 'y', 'z', 'w'];

function classes(schema: BlockSchema): string[] {
  return (schema?.block_class_mro || '').split('__');
}

function isNumber(schema: BlockSchema): boolean {
  const mro = classes(schema);
  return (
    (mro.includes('IntegerBlock') || mro.includes('DecimalBlock')) &&
    !mro.includes('EnumByteBlock') &&
    !schema.sub_byte_schema
  );
}

// "road_point_idx" -> "Road point idx"
export function fieldLabel(name: string): string {
  const words = name.replace(/_/g, ' ').trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

// Whether the generic block UIs hide a field (the "hide hidden fields" setting): unknown, constant or computed
export function isHiddenField(field: { is_unknown?: boolean; schema: BlockSchema }): boolean {
  return !!field.is_unknown || field.schema?.value_validator?.type === 'eq' || !!field.schema?.is_programmatic;
}

function field(
  name: string,
  schema: BlockSchema,
  description: string,
  path: string[],
  value: any,
  hide: boolean,
): CompactField {
  const base = { key: path.join('/'), label: fieldLabel(name), description, path, schema };
  const mro = classes(schema);
  const readonly = !!schema?.is_programmatic;
  if (mro.includes('AngleBlock') || mro.includes('IntegerAngleBlock')) {
    return { ...base, kind: 'angle', readonly, fullTurn: schema.angle_full_turn || undefined };
  }
  if (mro.includes('EnumByteBlock')) {
    const options = (schema.enum_names || []).map(([, n]: [number, string]) => n);
    return {
      ...base,
      kind: 'enum',
      readonly,
      options: value == null || options.includes(value) ? options : [...options, value],
    };
  }
  if (schema?.sub_byte_schema) {
    const children: CompactField[] = schema.sub_byte_schema.map((sub: any) => {
      const subBase = {
        key: [...path, sub.alias].join('/'),
        label: fieldLabel(sub.alias),
        description: sub.description || '',
        path: [...path, sub.alias],
        schema: {},
        readonly,
      };
      if (sub.type === 'boolean') {
        return { ...subBase, kind: 'checkbox' };
      }
      if (sub.type === 'enum') {
        return { ...subBase, kind: 'enum', options: sub.details };
      }
      // an unsigned integer of `size` bits: stored within its range (`to_raw` keeps its low bits only)
      return {
        ...subBase,
        kind: 'number',
        schema: { value_interval: 1, min_value: 0, max_value: 2 ** sub.size - 1 },
      };
    });
    // a byte of flags: its checkboxes side by side
    const flags = children.every(c => c.kind === 'checkbox');
    return { ...base, kind: flags ? 'flags' : 'group', readonly, children };
  }
  if (schema?.possible_resource_schemas) {
    // a delegate: the fields of the block it holds, {choice_index, data}
    const choice = schema.possible_resource_schemas[value?.choice_index];
    const choiceClass = classes(choice)[0];
    return {
      ...base,
      kind: 'group',
      label: choiceClass ? `${base.label} (${choiceClass})` : base.label,
      readonly,
      children: choice?.fields ? compactFields(choice, value?.data, [...path, 'data'], hide) : [],
    };
  }
  if (schema?.fields) {
    const fields: { name: string; schema: BlockSchema }[] = schema.fields;
    if (fields.length > 1 && fields.every(f => POINT_AXES.includes(f.name) && isNumber(f.schema))) {
      return {
        ...base,
        kind: 'point',
        readonly,
        children: fields.map(f => field(f.name, f.schema, '', [...path, f.name], value?.[f.name], hide)),
      };
    }
    return { ...base, kind: 'group', readonly, children: compactFields(schema, value, path, hide) };
  }
  if (isNumber(schema)) {
    return { ...base, kind: 'number', readonly };
  }
  return { ...base, kind: 'other', readonly };
}

// The fields of a compound block's schema (those with a GUI use), without the hidden ones when `hide`
export function compactFields(schema: BlockSchema, data: BlockData, path: string[], hide: boolean): CompactField[] {
  // the fields picking the block of a sibling delegate (`EnumLookupDelegateBlock.enum_field`): changed alone they
  // would leave its data in another block's layout, so they are shown, not edited
  const pickers = new Map<string, string>(
    (schema?.fields || [])
      .filter((f: { schema: BlockSchema }) => f.schema?.enum_field)
      .map((f: { name: string; schema: BlockSchema }) => [f.schema.enum_field, f.name]),
  );
  return (schema?.fields || [])
    .filter((f: { usage?: string }) => !f.usage || f.usage === 'everywhere' || f.usage.includes('ui'))
    .filter((f: { is_unknown?: boolean; schema: BlockSchema }) => !hide || !isHiddenField(f))
    .map((f: { name: string; schema: BlockSchema; description?: string }) => {
      const compact = field(f.name, f.schema, f.description || '', [...path, f.name], data?.[f.name], hide);
      const picked = pickers.get(f.name);
      return picked
        ? {
            ...compact,
            readonly: true,
            description: `${compact.description}${compact.description ? '. ' : ''}It picks the layout of ${fieldLabel(
              picked,
            ).toLowerCase()}: not changed here, that data would not follow`,
          }
        : compact;
    });
}

// The fields of a resource: a point (x / y / z) as one row of them, labelled `pointLabel`
export function compactResourceFields(
  schema: BlockSchema,
  data: BlockData,
  hide: boolean,
  pointLabel = 'Value',
): CompactField[] {
  const whole = field('', schema, '', [], data, hide);
  return whole.kind === 'point' ? [{ ...whole, key: '', label: pointLabel }] : compactFields(schema, data, [], hide);
}
