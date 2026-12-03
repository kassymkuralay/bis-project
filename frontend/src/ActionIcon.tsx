import type { ReactNode } from "react";

type ActionIconName = "open" | "back" | "forward" | "check";

export default function ActionIcon({ name }: { name: ActionIconName }) {
  const paths: Record<ActionIconName, ReactNode> = {
    open: <><path d="M6 14 14 6" /><path d="M7 6h7v7" /></>,
    back: <><path d="M15 10H5" /><path d="m9 14-4-4 4-4" /></>,
    forward: <><path d="M5 10h10" /><path d="m11 6 4 4-4 4" /></>,
    check: <path d="m4 10.5 4 4L16 6" />,
  };
  return (
    <svg className="action-icon" aria-hidden="true" focusable="false" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round">
      {paths[name]}
    </svg>
  );
}
