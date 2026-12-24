import { NavLink, useLocation } from "react-router-dom";

const cx = (...a: (string | false | undefined)[]) => a.filter(Boolean).join(" ");

/** Pages that live together under one sidebar item, shown as tabs at the top of each. */
export const SECTIONS: { match: string[]; tabs: [string, string][] }[] = [
  { match: ["/uploads", "/schedule", "/channels"], tabs: [["/uploads", "Uploads"], ["/schedule", "Schedule"], ["/channels", "Channels"]] },
  { match: ["/analytics", "/performance", "/activity"], tabs: [["/analytics", "Analytics"], ["/performance", "What it learned"], ["/activity", "Activity"]] },
  { match: ["/settings", "/integrations", "/presets", "/references", "/billing"],
    tabs: [["/settings", "General"], ["/integrations", "Integrations"], ["/presets", "Templates"], ["/references", "Style library"]] },
];

export function SectionTabs() {
  const loc = useLocation();
  const sec = SECTIONS.find((x) => x.match.includes(loc.pathname));
  if (!sec) return null;
  return (
    <nav className="flex items-center gap-1 px-3 md:px-7 overflow-x-auto border-b border-line" aria-label="Section">
      {sec.tabs.map(([to, label]) => (
        <NavLink key={to} to={to} end
          className={({ isActive }) => cx("relative h-11 px-3 flex items-center whitespace-nowrap text-[14px] transition-colors",
            isActive ? "text-text font-medium after:absolute after:inset-x-3 after:bottom-0 after:h-[2px] after:rounded-full after:bg-cue" : "text-muted hover:text-text")}>
          {label}
        </NavLink>
      ))}
    </nav>
  );
}

