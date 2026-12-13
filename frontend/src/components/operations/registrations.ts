import type { Registration, PickedCell } from "../../types";
import { codeText, dateText } from "../../state";

export function cellKey(cell: PickedCell) {
  return cell.day + ":" + cell.employee_id;
}

export function registrationCells(rows: Registration[]) {
  const hints: Record<string, string> = {};
  const overlay: Record<string, string | null> = {};
  const entries = new Map<string, Registration>();
  for (const row of rows) {
    const id = cellKey(row);
    entries.set(id, row);
    overlay[id] = row.code;
    hints[id] = [
      codeText(row.code),
      row.note,
      row.updated_by,
      dateText(row.updated_at),
    ]
      .filter(Boolean)
      .join(" · ");
  }
  return { hints, overlay, entries };
}
