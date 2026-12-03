// The only building blocks a page may use. Raw colours and spacing are checked by tests/frontend/test_tokens.py.
export { Button, buttonClass, type ButtonKind } from "./Button";
export { Card, PageHeader, SidePanel, StatCard, EmptyState, LoadingSkeleton, GLASS } from "./Surfaces";
export { Modal } from "./Modal";
export { Tag, ScoreRing, ProgressBar, Table, Th, Td, RecordRow, DayCell, percent, type Tone } from "./Data";
export {
  Field,
  TextField,
  LongTextField,
  SelectField,
  Select,
  INPUT_CLASS,
  SaveContext,
  SAVE_DELAY_MS,
  useAutosave,
  type Track,
} from "./Fields";

export function when(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}
