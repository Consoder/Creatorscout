"use client";
import { type TableColumn, Table as Base, type TableProps, proportional } from "@astryxdesign/core/Table";

export type { TableColumn };
/** Astryx table whose columns stay readable on a phone: below their minimum the table scrolls sideways. */
export function Table<T extends Record<string, unknown>>({ columns, ...rest }: TableProps<T>) {
  return <Base {...rest} columns={columns?.map((c) => ({ ...c, width: c.width ?? proportional(1, { minWidth: 104 }) }))} />;
}
export const wide = (n = 2, minWidth = 190) => proportional(n, { minWidth });
