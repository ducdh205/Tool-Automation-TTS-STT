/** Two-way choice (VieNeu | Vbee, Wyoming | Vbee) styled like the CPU / GPU switch. */
export function ProviderSwitch<T extends string>({ label, value, options, disabled, title, onChange }: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  disabled?: boolean;
  title?: string;
  onChange: (value: T) => void;
}) {
  return (
    <div className="tb-switch" role="radiogroup" aria-label={label} title={title}>
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={o.value === value} className={o.value === value ? "on" : ""}
          disabled={disabled} onClick={() => { if (o.value !== value) onChange(o.value); }}>
          {o.label}
        </button>
      ))}
    </div>
  );
}
