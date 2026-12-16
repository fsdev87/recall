import type { ReactNode, SVGProps } from "react";

/** One stroke family for the whole app: 24px grid, 2px round strokes. */
function Icon({ children, className = "h-5 w-5", ...rest }: SVGProps<SVGSVGElement> & { children: ReactNode }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
      {...rest}
    >
      {children}
    </svg>
  );
}

type P = SVGProps<SVGSVGElement>;

export const MicIcon = (p: P) => (
  <Icon {...p}>
    <rect x="9" y="3" width="6" height="11" rx="3" />
    <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
  </Icon>
);
export const InboxIcon = (p: P) => (
  <Icon {...p}>
    <path d="M4 13 6.5 5h11L20 13v6H4z" />
    <path d="M4 13h5l1 2h4l1-2h5" />
  </Icon>
);
export const AskIcon = (p: P) => (
  <Icon {...p}>
    <path d="M4 5h16v11H11l-5 4v-4H4z" />
    <path d="M10 9a2 2 0 1 1 2.8 1.8c-.5.3-.8.6-.8 1.1M12 13.5v.01" />
  </Icon>
);
export const PeopleIcon = (p: P) => (
  <Icon {...p}>
    <circle cx="9" cy="8" r="3.5" />
    <path d="M3 20a6 6 0 0 1 12 0M16 5a3.5 3.5 0 0 1 0 6.5M18 14.5a6 6 0 0 1 3 5.5" />
  </Icon>
);
export const RouteIcon = (p: P) => (
  <Icon {...p}>
    <circle cx="6" cy="5" r="2" />
    <circle cx="6" cy="19" r="2" />
    <path d="M6 7v10M11 5h9M11 12h7M11 19h9" />
  </Icon>
);
export const CheckIcon = (p: P) => (
  <Icon {...p}>
    <path d="M5 4h14v16H5z" />
    <path d="m8.5 12 2.5 2.5 4.5-5" />
  </Icon>
);
export const WeekIcon = (p: P) => (
  <Icon {...p}>
    <path d="M4 6h16v14H4zM4 10h16M8 3v4M16 3v4M8 14h3M13 17h3" />
  </Icon>
);
export const BellIcon = (p: P) => (
  <Icon {...p}>
    <path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4" />
  </Icon>
);
export const ForkIcon = (p: P) => (
  <Icon {...p}>
    <path d="M12 21v-7M12 14 6 8V3M12 14l6-6V3" />
    <path d="m3.5 5.5 2.5-2.5 2.5 2.5M15.5 5.5 18 3l2.5 2.5" />
  </Icon>
);
export const GearIcon = (p: P) => (
  <Icon {...p}>
    <path d="M4 7h10M18 7h2M4 17h4M12 17h8" />
    <circle cx="16" cy="7" r="2" />
    <circle cx="10" cy="17" r="2" />
  </Icon>
);
export const MoreIcon = (p: P) => (
  <Icon {...p}>
    <path d="M5 12h.01M12 12h.01M19 12h.01" strokeWidth="3" />
  </Icon>
);
export const TypeIcon = (p: P) => (
  <Icon {...p}>
    <path d="M5 7V5h14v2M12 5v14M9 19h6" />
  </Icon>
);
export const ImageIcon = (p: P) => (
  <Icon {...p}>
    <path d="M4 5h16v14H4z" />
    <circle cx="9" cy="10" r="1.5" />
    <path d="m5 18 5-5 3 3 3-3 3 3" />
  </Icon>
);
export const Mark = (p: P) => (
  <Icon {...p}>
    <path d="M7 19V5h6a4 4 0 0 1 0 8H7M12 13l5 6" />
  </Icon>
);
