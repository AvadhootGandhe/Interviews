// The profile circle: initials on a soft accent tint, or a person icon when there are none.
// Decorative: the button around it carries the label.
import Icon from "./Icon";

type Props = { initials: string; size?: "sm" | "lg" };

export default function Avatar({ initials, size = "sm" }: Props) {
  return (
    <span className={`me-avatar me-avatar--${size}`} aria-hidden="true">
      {initials ? initials : <Icon name="person" size={size === "lg" ? 40 : 20} />}
    </span>
  );
}
