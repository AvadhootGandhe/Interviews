// iOS-style switch built on a real checkbox, so keyboard and screen readers just work.
type Props = { id: string; checked: boolean; onChange: (v: boolean) => void; label: string };

export default function Switch({ id, checked, onChange, label }: Props) {
  return (
    <span className="switch">
      <input
        id={id}
        type="checkbox"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span className="switch__track" aria-hidden="true">
        <span className="switch__thumb" />
      </span>
    </span>
  );
}
