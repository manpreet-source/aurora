export type ClassValue = string | false | null | undefined | ClassValue[];

/** Join truthy class names. Tailwind conflicts are resolved by authoring order, not merged. */
export function cn(...values: ClassValue[]): string {
  const out: string[] = [];
  for (const v of values) {
    if (!v) continue;
    if (Array.isArray(v)) {
      const inner = cn(...v);
      if (inner) out.push(inner);
    } else out.push(v);
  }
  return out.join(" ");
}
