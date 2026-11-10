import { statusLabels, type WatchStatus } from "@/lib/watchlist-api";
import styles from "./watchlist.module.css";

export function StatusSelect({
  value,
  onChange,
  disabled,
}: {
  value: WatchStatus;
  onChange: (status: WatchStatus) => void;
  disabled?: boolean;
}) {
  return (
    <label className="my-4 grid gap-2 text-sm">
      Status for new titles
      <select
        className={styles.select}
        aria-label="Status for new titles"
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value as WatchStatus)}
      >
        {(Object.keys(statusLabels) as WatchStatus[]).map((status) => (
          <option key={status} value={status}>
            {statusLabels[status]}
          </option>
        ))}
      </select>
    </label>
  );
}
